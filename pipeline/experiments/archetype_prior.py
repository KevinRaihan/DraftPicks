"""
Does pooling duo synergy by archetype pair beat pooling it to zero?

    python -m pipeline.experiments.archetype_prior

The median hero pair in a patch window has about five games, so `duo_prior`
dominates it and the pair inherits whatever the prior's centre says. Today
that centre is `rating_to_winrate(expected_duo)`: "a pair we have not seen has
no synergy". [[Hero-Attributes-Evaluation]] measured archetype pairs
separating - `cc + cc` at 51.5% over 26,832 games - which suggests a better
centre exists, over 36 cells rather than 4,158 hero pairs.

Two cautions the earlier measurement did not carry, both of which this
experiment is built to answer honestly:

  1. That 51.5% is a **raw** pair win rate. `cc` heroes winning together says
     nothing about synergy if `cc` heroes simply win, and the hero term has
     already claimed that. The engine therefore pools the residual after hero
     ratings, and the residual is far smaller than the raw rate.

  2. The z-scores behind those cells are inflated. A duo is credited to every
     cell its two heroes' tags put it in, so the same games are counted
     repeatedly across cells and the observations within a cell are not
     independent. z = +4.96 is not 4.96 independent standard errors. Only
     out-of-sample loss settles this, which is what runs below.

Accumulation is shared across candidates: `duo_prior` and `archetype_prior`
are both derive-time, so one pass over the corpus per fold serves the whole
sweep.
"""

import argparse
import logging
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from pipeline.corpus import (
    hero_archetypes, hero_change_ordinals, load_games, rolling_origin_splits,
)
from pipeline.rating import evaluate as ev
from pipeline.rating.calibrate import TemperatureCalibrator
from pipeline.rating.engine import RatingConfig, RatingEngine

logger = logging.getLogger(__name__)

BASE = dict(
    hero_prior=400.0, matchup_prior=1500.0, ban_prior=200.0,
    recency_half_life_days=None, recency_half_life_patches=40.0, change_decay=0.7,
    hero_recency_half_life_days=0, hero_recency_half_life_patches=20.0,
    hero_change_decay=1.0,
)


def config_for(duo_prior: float, archetype_prior: Optional[float]) -> RatingConfig:
    return RatingConfig(duo_prior=duo_prior, archetype_prior=archetype_prior, **BASE)


def _ratings_of(engine: RatingEngine, rows: pd.DataFrame) -> np.ndarray:
    return np.array([
        engine.rating(b, r, bb, rb)
        for b, r, bb, rb in zip(
            rows["blue_picks"], rows["red_picks"], rows["blue_bans"], rows["red_bans"]
        )
    ])


def sweep(folds, candidates: List[Tuple[str, RatingConfig]],
          changes, archetypes) -> Tuple[pd.DataFrame, Dict[str, np.ndarray], np.ndarray]:
    """
    Pooled out-of-sample predictions for every candidate, over shared folds.

    Returns the score table, each candidate's pooled predictions, and the
    pooled truth, so the caller can test differences on the same games.
    """
    predictions: Dict[str, List[np.ndarray]] = {name: [] for name, _ in candidates}
    truth: List[np.ndarray] = []

    for number, (train, val, test) in enumerate(folds, start=1):
        print(f"  fold {number}: accumulating {len(train)} games ...", flush=True)
        engine = RatingEngine(candidates[0][1])
        engine.changes_ = changes
        engine.archetypes_ = archetypes
        engine.accumulate(train)

        for name, config in candidates:
            engine.derive(config)
            calibrator = TemperatureCalibrator().fit(
                _ratings_of(engine, val), ev.labels(val)
            )
            predictions[name].append(calibrator.transform(_ratings_of(engine, test)))
        truth.append(ev.labels(test))

    y = np.concatenate(truth)
    pooled = {name: np.concatenate(values) for name, values in predictions.items()}
    rows = []
    for name, _ in candidates:
        scored = ev.evaluate(name, y, pooled[name], 0.5)
        scored["n"] = len(y)
        rows.append(scored)
    return pd.DataFrame(rows), pooled, y


def paired_bootstrap(y: np.ndarray, a: np.ndarray, b: np.ndarray,
                     draws: int = 2000, seed: int = 0) -> Dict:
    """
    Is b's loss below a's on the same games, beyond resampling noise?

    Paired and per-game, because the two candidates predicted the identical
    fixtures: the question is whether the *difference* is stable, not whether
    two independent means differ.
    """
    eps = 1e-12
    loss_a = -(y * np.log(np.clip(a, eps, 1)) + (1 - y) * np.log(np.clip(1 - a, eps, 1)))
    loss_b = -(y * np.log(np.clip(b, eps, 1)) + (1 - y) * np.log(np.clip(1 - b, eps, 1)))
    difference = loss_a - loss_b               # positive means b is better

    rng = np.random.default_rng(seed)
    n = len(difference)
    means = np.array([
        difference[rng.integers(0, n, n)].mean() for _ in range(draws)
    ])
    return {
        "delta_nats": float(difference.mean()),
        "ci_low": float(np.quantile(means, 0.025)),
        "ci_high": float(np.quantile(means, 0.975)),
        "p_better": float((means > 0).mean()),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--folds", type=int, default=6)
    ap.add_argument("--max-tier", type=int, default=3)
    ap.add_argument("--draws", type=int, default=2000)
    args = ap.parse_args()

    logging.basicConfig(level=logging.ERROR)

    frame = load_games(require_side=True, max_tier=args.max_tier or None)
    folds = rolling_origin_splits(frame, n_folds=args.folds)
    changes = hero_change_ordinals()
    archetypes = hero_archetypes()

    print("=" * 78)
    print("ARCHETYPE-POOLED DUO PRIOR vs ZERO-SYNERGY DUO PRIOR")
    print("=" * 78)
    print(f"{len(frame)} games, {len(folds)} folds, "
          f"{len(archetypes)} heroes carrying tags\n")

    candidates: List[Tuple[str, RatingConfig]] = [("baseline", config_for(1500.0, None))]
    for prior in (50.0, 200.0, 1000.0, 5000.0):
        candidates.append((f"archetype={prior:.0f}", config_for(1500.0, prior)))
    # The duo prior was tuned against a centre that said nothing. An informative
    # centre may deserve to be trusted further, or less far.
    for duo in (300.0, 750.0, 3000.0):
        candidates.append((f"duo={duo:.0f}", config_for(duo, None)))
        candidates.append((f"duo={duo:.0f}+arch=200", config_for(duo, 200.0)))

    table, pooled, y = sweep(folds, candidates, changes, archetypes)

    print("\n" + "=" * 78)
    print("POOLED OVER ALL FOLDS (lower log loss better)")
    print("=" * 78)
    print(table.to_string(index=False, float_format=lambda v: f"{v:.4f}"))

    print("\n" + "=" * 78)
    print("PAIRED BOOTSTRAP AGAINST THE BASELINE (positive = better)")
    print("=" * 78)
    rows = []
    for name, _ in candidates[1:]:
        result = paired_bootstrap(y, pooled["baseline"], pooled[name], args.draws)
        rows.append({"candidate": name, **result})
    frame_out = pd.DataFrame(rows)
    print(frame_out.to_string(index=False, float_format=lambda v: f"{v:+.5f}"))
    print("\np_better is the fraction of bootstrap resamples in which the")
    print("candidate beat the baseline. Below ~0.95 means the corpus cannot")
    print("tell them apart.")


if __name__ == "__main__":
    main()
