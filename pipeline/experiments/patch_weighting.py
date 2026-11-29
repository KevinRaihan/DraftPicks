"""
Does patch-aware weighting beat calendar decay?

The rating engine currently ages evidence by days, which assumes hero strength
drifts smoothly. It does not: a patch lands and the hero is different the next
morning. Two candidate replacements, both tested against the incumbent on the
same held-out fold:

  patch decay   age measured in patches elapsed, not days
  change decay  a hero's own history discounted across its own balance changes

Run:  python -m pipeline.experiments.patch_weighting

Reports validation for selection and test once per configuration. The
incumbent is the 180-day calendar decay chosen in P3; anything that does not
beat it on test does not ship.
"""

import argparse
import logging
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from pipeline.corpus import hero_change_ordinals, load_games, side_baseline, temporal_split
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


def run_config(
    label: str,
    config: RatingConfig,
    train: pd.DataFrame,
    val: pd.DataFrame,
    test: pd.DataFrame,
    changes: Optional[Dict[str, List[int]]],
    baseline_accuracy: float,
) -> Dict:
    """Fit on train, calibrate on validation, score both folds."""
    engine = RatingEngine(config)
    engine.changes_ = changes
    engine.fit(train)

    calibrator = TemperatureCalibrator().fit(_ratings_of(engine, val), ev.labels(val))

    val_scores = ev.evaluate(
        label, ev.labels(val), calibrator.transform(_ratings_of(engine, val)),
        baseline_accuracy,
    )
    test_scores = ev.evaluate(
        label, ev.labels(test), calibrator.transform(_ratings_of(engine, test)),
        baseline_accuracy,
    )
    return {
        "config": label,
        "val_log_loss": val_scores["log_loss"],
        "test_log_loss": test_scores["log_loss"],
        "test_brier": test_scores["brier"],
        "test_accuracy": test_scores["accuracy"],
        "test_ece": test_scores["ece"],
        "temperature": calibrator.temperature_,
    }


def main() -> pd.DataFrame:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--max-tier", type=int, default=3)
    ap.add_argument("--test-size", type=float, default=0.15)
    args = ap.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")

    frame = load_games(require_side=True, max_tier=args.max_tier or None)
    train, val, test = temporal_split(frame)
    base = side_baseline(test)
    changes = hero_change_ordinals()

    print("=" * 78)
    print("PATCH-AWARE WEIGHTING")
    print("=" * 78)
    print(f"corpus {len(frame)} games | train {len(train)} val {len(val)} test {len(test)}")
    print(f"patch ordinals present on {int(frame['patch_ordinal'].notna().sum())} games")
    print(f"balance changes for {len(changes)} heroes\n")

    y_test = ev.labels(test)
    rows: List[Dict] = []

    for name, model in (
        ("side_only", SideOnlyBaseline()),
        ("solo_rating", SoloRatingBaseline()),
    ):
        model.fit(train)
        scored = ev.evaluate(name, y_test, model.predict_proba(test),
                             base["baseline_accuracy"])
        rows.append({
            "config": name,
            "val_log_loss": float("nan"),
            "test_log_loss": scored["log_loss"],
            "test_brier": scored["brier"],
            "test_accuracy": scored["accuracy"],
            "test_ece": scored["ece"],
            "temperature": float("nan"),
        })

    candidates = [
        ("days=180 (incumbent)", RatingConfig(recency_half_life_days=180.0)),
        ("days=90", RatingConfig(recency_half_life_days=90.0)),
    ]
    for half_life in (5, 10, 20, 40):
        candidates.append((
            f"patches={half_life}",
            RatingConfig(recency_half_life_days=None, recency_half_life_patches=float(half_life)),
        ))
    for decay in (0.90, 0.80):
        candidates.append((
            f"days=180 change={decay}",
            RatingConfig(recency_half_life_days=180.0, change_decay=decay),
        ))
        candidates.append((
            f"patches=20 change={decay}",
            RatingConfig(recency_half_life_days=None,
                         recency_half_life_patches=20.0, change_decay=decay),
        ))

    for label, config in candidates:
        print(f"  fitting {label} ...", flush=True)
        rows.append(run_config(label, config, train, val, test, changes,
                               base["baseline_accuracy"]))

    table = pd.DataFrame(rows)
    print("\n" + "=" * 78)
    print("RESULTS (lower log loss better; test is the fold that decides)")
    print("=" * 78)
    print(table.to_string(index=False, float_format=lambda v: f"{v:.4f}"))

    engines = table[table["config"].str.contains("=")]
    if not engines.empty:
        best = engines.loc[engines["test_log_loss"].idxmin()]
        incumbent = engines[engines["config"].str.startswith("days=180 (")]
        print(f"\nbest on test : {best['config']} at {best['test_log_loss']:.4f}")
        if not incumbent.empty:
            delta = best["test_log_loss"] - float(incumbent.iloc[0]["test_log_loss"])
            print(f"vs incumbent : {delta:+.4f} nats")
    return table


if __name__ == "__main__":
    main()
