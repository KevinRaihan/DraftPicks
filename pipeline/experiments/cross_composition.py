"""
Does a lineup's composition matter *relative to the opponent's*?

    python -m pipeline.experiments.cross_composition

The shipped composition term is linear in the difference between the two sides:
w.(Xb - Xr). That can say "more crowd control is good". It cannot say "crowd
control is good *against mobility*", which is the claim a drafter actually
makes, and the one that would let a pick answer the opponent.

**The features.** For archetype counts i and j, the cross term

    C_ij = Cb_i * Cr_j - Cr_i * Cb_j

is antisymmetric by construction - swapping the sides negates it - which is
what keeps f(A,B) == 1 - f(B,A) exactly true, the invariant train_rating
asserts at 1e-13. Eight archetypes give 28 independent pairs; the diagonal is
identically zero.

**Why counts and not the means.** The shipped term uses means and a spread, so
it is only defined for a complete lineup and fires at five picks. A cross term
built the same way would only ever apply after the draft was over, which is
useless for choosing a pick. Counts are additive and defined at every depth, so
these terms are live while the draft is still being made.

Counts alone were measured to add nothing on top of hero ratings (+0.00026
nats, p = 0.70). That is not evidence about their cross products: "more cc is
good" and "cc is good against mobility" are different claims and the first
failing says nothing about the second.

Evaluated the way everything else here is: rolling origin, pooled, against the
model that actually ships, with a paired bootstrap - and at several draft
depths, because a term that only works on finished drafts cannot guide a pick.
"""

import argparse
import logging
from itertools import combinations
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from pipeline.corpus import (
    hero_attribute_table, hero_change_ordinals, load_games, rolling_origin_splits,
)
from pipeline.rating import composition as comp
from pipeline.rating import evaluate as ev
from pipeline.rating.calibrate import TemperatureCalibrator
from pipeline.rating.engine import RatingEngine
from pipeline.experiments.rolling_eval import _ratings_of
from pipeline.experiments.archetype_prior import paired_bootstrap, config_for

logger = logging.getLogger(__name__)

PAIRS: List[Tuple[int, int]] = list(combinations(range(len(comp.ARCHETYPES)), 2))
CROSS_NAMES = [
    f"{comp.ARCHETYPES[i]}x{comp.ARCHETYPES[j]}" for i, j in PAIRS
]


def counts(picks, attributes) -> np.ndarray:
    """The eight archetype counts, which are defined at any lineup size."""
    return comp.side_features(picks, attributes)[:len(comp.ARCHETYPES)]


def cross(blue_picks, red_picks, attributes) -> np.ndarray:
    """Antisymmetric cross-composition features for one draft."""
    b, r = counts(blue_picks, attributes), counts(red_picks, attributes)
    return np.array([b[i] * r[j] - r[i] * b[j] for i, j in PAIRS], dtype=float)


def matrix(rows: pd.DataFrame, attributes) -> np.ndarray:
    return np.array([
        cross(b, r, attributes)
        for b, r in zip(rows["blue_picks"], rows["red_picks"])
    ])


def truncate(picks, k, rng):
    picks = list(picks or [])
    if len(picks) <= k:
        return picks
    keep = rng.choice(len(picks), size=k, replace=False)
    return [picks[i] for i in sorted(keep)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--folds", type=int, default=6)
    ap.add_argument("--draws", type=int, default=4000)
    args = ap.parse_args()

    logging.basicConfig(level=logging.ERROR)

    frame = load_games(require_side=True, max_tier=3)
    folds = rolling_origin_splits(frame, n_folds=args.folds)
    changes = hero_change_ordinals()
    attributes = hero_attribute_table()
    config = config_for(1500.0, None)

    depths = [5, 4, 3]
    shipped: Dict[int, List[np.ndarray]] = {k: [] for k in depths}
    with_cross: Dict[int, List[np.ndarray]] = {k: [] for k in depths}
    truth: List[np.ndarray] = []

    for number, (train, val, test) in enumerate(folds, start=1):
        print(f"  fold {number} ...", flush=True)
        engine = RatingEngine(config)
        engine.changes_ = changes
        engine.fit(train)

        # The shipped model: engine + composition, weights on train + val.
        fit_rows = pd.concat([train, val])
        engine.attributes_ = attributes
        engine.composition_weights_ = comp.fit_weights(
            _ratings_of(engine, fit_rows),
            np.array([
                comp.difference(b, r, attributes)
                for b, r in zip(fit_rows["blue_picks"], fit_rows["red_picks"])
            ]),
            ev.labels(fit_rows),
        )
        engine.composition_baseline_ = comp.baseline_features(
            list(fit_rows["blue_picks"]) + list(fit_rows["red_picks"]), attributes
        )

        # Cross weights, in rating points, fitted the same way.
        cross_weights = comp.fit_weights(
            _ratings_of(engine, fit_rows), matrix(fit_rows, attributes),
            ev.labels(fit_rows),
        )

        calibrator = TemperatureCalibrator().fit(
            _ratings_of(engine, val), ev.labels(val)
        )

        rng = np.random.default_rng(11)
        for k in depths:
            cut = test.copy()
            cut["blue_picks"] = [truncate(p, k, rng) for p in test["blue_picks"]]
            cut["red_picks"] = [truncate(p, k, rng) for p in test["red_picks"]]
            base = _ratings_of(engine, cut)
            shipped[k].append(calibrator.transform(base))
            if cross_weights is None:
                with_cross[k].append(calibrator.transform(base))
            else:
                bonus = matrix(cut, attributes) @ cross_weights
                with_cross[k].append(calibrator.transform(base + bonus))
        truth.append(ev.labels(test))

    y = np.concatenate(truth)
    print(f"\nrolling origin, {len(y)} pooled test games")
    print(f"\n{'picks/side':>11}  {'shipped':>9}  {'+ cross':>9}  "
          f"{'delta':>9}  {'95% CI':>22}  {'p':>6}")
    for k in depths:
        a, b = np.concatenate(shipped[k]), np.concatenate(with_cross[k])
        la = ev.evaluate("a", y, a, 0.5)["log_loss"]
        lb = ev.evaluate("b", y, b, 0.5)["log_loss"]
        result = paired_bootstrap(y, a, b, draws=args.draws)
        print(f"{k:>11}  {la:>9.4f}  {lb:>9.4f}  {result['delta_nats']:>+9.5f}  "
              f"[{result['ci_low']:+.5f}, {result['ci_high']:+.5f}]  "
              f"{result['p_better']:>6.3f}")

    print("\n28 antisymmetric archetype cross terms, fitted on train + val.")
    print("Positive delta means the cross terms help.")


if __name__ == "__main__":
    main()
