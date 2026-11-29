"""
Rolling-origin evaluation: what the model does in deployment.

    python -m pipeline.experiments.rolling_eval

Each fold trains on everything before its origin, calibrates on the 60 days
immediately before it, and scores the 45 days after. Aggregated by pooling
every test prediction, so folds contribute in proportion to the games they
actually contain.

The single chronological split is kept alongside this - it measures staleness,
which matters - but it is not the number that decides whether a model works.
See [[Eval-Protocol]].
"""

import argparse
import logging
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from pipeline.corpus import (
    hero_change_ordinals, load_games, rolling_origin_splits, side_baseline,
)
from pipeline.rating import composition as comp
from pipeline.rating import evaluate as ev
from pipeline.rating.baselines import SideOnlyBaseline, SoloRatingBaseline
from pipeline.rating.calibrate import TemperatureCalibrator
from pipeline.rating.engine import RatingConfig, RatingEngine

logger = logging.getLogger(__name__)


def _ratings_of(engine: RatingEngine, rows: pd.DataFrame) -> np.ndarray:
    return np.array([
        engine.rating(b, r, bb, rb)
        for b, r, bb, rb in zip(
            rows["blue_picks"], rows["red_picks"], rows["blue_bans"], rows["red_bans"]
        )
    ])


def rolling_scores(
    label: str,
    folds,
    changes: Optional[Dict[str, List[int]]] = None,
    config: Optional[RatingConfig] = None,
    model_factory=None,
    attributes: Optional[Dict] = None,
    return_predictions: bool = False,
):
    """
    Pool predictions across folds and score once.

    Pooling rather than averaging per-fold log losses: a 122-game fold and a
    1,907-game fold should not carry equal weight.

    `attributes` turns on the composition term, fitted per fold on that fold's
    validation rows exactly as pipeline/train_rating.py fits it. Passing it is
    what makes this measure the model that actually ships rather than one
    without a term the served engine carries.
    """
    probabilities, truth = [], []

    for train, val, test in folds:
        if model_factory is not None:
            model = model_factory().fit(train)
            predicted = model.predict_proba(test)
        else:
            engine = RatingEngine(config)
            engine.changes_ = changes
            engine.fit(train)
            if attributes:
                engine.attributes_ = attributes
                # train + val, matching pipeline/train_rating.py - twelve
                # features overfit a validation fold badly enough to cost
                # -0.0095 nats. See the note there.
                rows = pd.concat([train, val])
                engine.composition_weights_ = comp.fit_weights(
                    _ratings_of(engine, rows),
                    np.array([
                        comp.difference(b, r, attributes)
                        for b, r in zip(rows["blue_picks"], rows["red_picks"])
                    ]),
                    ev.labels(rows),
                )
                engine.composition_baseline_ = comp.baseline_features(
                    list(rows["blue_picks"]) + list(rows["red_picks"]), attributes
                )
                engine.cross_weights_ = comp.fit_weights(
                    _ratings_of(engine, rows),
                    np.array([
                        comp.cross_features(b, r, attributes)
                        for b, r in zip(rows["blue_picks"], rows["red_picks"])
                    ]),
                    ev.labels(rows),
                )
            calibrator = TemperatureCalibrator().fit(
                _ratings_of(engine, val), ev.labels(val)
            )
            predicted = calibrator.transform(_ratings_of(engine, test))

        probabilities.append(predicted)
        truth.append(ev.labels(test))

    y = np.concatenate(truth)
    p = np.concatenate(probabilities)
    scored = ev.evaluate(label, y, p, 0.5)
    scored["n"] = len(y)
    return (scored, p, y) if return_predictions else scored


def main() -> pd.DataFrame:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--max-tier", type=int, default=3)
    ap.add_argument("--folds", type=int, default=6)
    ap.add_argument("--horizon-days", type=float, default=45.0)
    args = ap.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")

    frame = load_games(require_side=True, max_tier=args.max_tier or None)
    folds = rolling_origin_splits(
        frame, n_folds=args.folds, horizon_days=args.horizon_days
    )
    changes = hero_change_ordinals()

    print("=" * 78)
    print("ROLLING-ORIGIN EVALUATION")
    print("=" * 78)
    for train, val, test in folds:
        print(f"  train {len(train):>6} -> {str(train['date'].max())[:10]} | "
              f"val {len(val):>5} | test {len(test):>5} "
              f"[{str(test['date'].min())[:10]} .. {str(test['date'].max())[:10]}]")

    rows = [
        rolling_scores("side_only", folds, model_factory=SideOnlyBaseline),
        rolling_scores("solo_rating", folds, model_factory=SoloRatingBaseline),
    ]

    def patch_config(hero_patches: Optional[float]) -> RatingConfig:
        return RatingConfig(
            hero_prior=400.0, duo_prior=1500.0, matchup_prior=1500.0, ban_prior=200.0,
            recency_half_life_days=None, recency_half_life_patches=40.0,
            change_decay=0.7,
            hero_recency_half_life_days=0,
            hero_recency_half_life_patches=hero_patches,
            hero_change_decay=1.0,
        )

    candidates = [
        ("p3_calendar", RatingConfig(
            hero_prior=300.0, duo_prior=12000.0, matchup_prior=12000.0,
            ban_prior=2000.0, recency_half_life_days=180.0)),
        ("hero_all_history", patch_config(None)),
    ]
    for hero_patches in (2, 4, 8, 20):
        candidates.append((f"hero_patches={hero_patches}", patch_config(float(hero_patches))))

    for label, config in candidates:
        print(f"  scoring {label} ...", flush=True)
        rows.append(rolling_scores(
            label, folds, changes=(None if label == "p3_calendar" else changes),
            config=config,
        ))

    table = pd.DataFrame(rows)
    print("\n" + "=" * 78)
    print("POOLED OVER ALL FOLDS (lower log loss better)")
    print("=" * 78)
    print(table.to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    return table


if __name__ == "__main__":
    main()
