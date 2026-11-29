"""
What does log loss cost the recommendations?

    python -m pipeline.experiments.prior_tradeoff

`tune_priors` picks duo_prior and matchup_prior to minimise log loss, and it
chose 12000. At that shrinkage every context-dependent term is noise - duo
delta sd 0.08, matchup 0.10, against a hero-rating spread of 65 points - and
the model's top five is drawn from seven heroes regardless of the draft.

That is not a bug in the tuner. It is the tuner answering the question it was
asked. This sweep asks the other one, so the trade can be seen rather than
argued: at each prior, what does the model lose on outcome prediction, and
what does it gain in recommending something specific to the draft in front of
it?

Three columns, one objective each:

  log_loss     rolling origin, pooled - what tune_priors optimises
  top5         agreement with the professionals' actual pick, role-filtered
  distinct     heroes appearing in any top-5 across many different decisions,
               which is the blunt measure of whether advice depends on input

Accumulation is shared: both priors are derive-time, so one pass per fold
serves the whole sweep.
"""

import argparse
import logging
from collections import Counter
from typing import List, Tuple

import numpy as np
import pandas as pd

from pipeline.corpus import (
    hero_change_ordinals, hero_roles, load_games, rolling_origin_splits,
    temporal_split,
)
from pipeline.rating import evaluate as ev
from pipeline.rating.calibrate import TemperatureCalibrator
from pipeline.rating.engine import RatingConfig, RatingEngine
from pipeline.rating.pick_agreement import evaluate_pick_agreement
from pipeline.experiments.rolling_eval import _ratings_of

logger = logging.getLogger(__name__)

PRIORS = [300.0, 750.0, 1500.0, 3000.0, 6000.0, 12000.0]


def config_for(prior: float) -> RatingConfig:
    return RatingConfig(
        hero_prior=400.0, duo_prior=prior, matchup_prior=prior, ban_prior=200.0,
        recency_half_life_days=None, recency_half_life_patches=40.0,
        change_decay=0.7, hero_recency_half_life_days=0,
        hero_recency_half_life_patches=20.0, hero_change_decay=1.0,
    )


def suggestion_diversity(engine, rows, table, decisions: int = 250) -> Tuple[int, float]:
    """Distinct heroes across many top-5s, and the most frequent one's share."""
    from pipeline.rating import roles as role_rules

    tops = []
    for blue, red, bb, rb in zip(rows["blue_picks"], rows["red_picks"],
                                 rows["blue_bans"], rows["red_bans"]):
        blue, red = list(blue or []), list(red or [])
        if len(blue) < 5:
            continue
        for step in (1, 3):
            unavailable = set(blue[:step]) | set(red[:step]) | set(bb or []) | set(rb or [])
            pool = [h for h in engine.heroes_ if h not in unavailable]
            pool = role_rules.feasible_candidates(blue[:step], pool, table)
            if len(pool) < 5:
                continue
            scores = np.array([
                engine.rating(blue[:step] + [h], red[:step], bb, rb) for h in pool
            ])
            tops.append(tuple(pool[i] for i in np.argsort(-scores)[:5]))
            if len(tops) >= decisions:
                break
        if len(tops) >= decisions:
            break

    seen = Counter(h for top in tops for h in top)
    if not seen:
        return 0, 0.0
    return len(seen), seen.most_common(1)[0][1] / len(tops)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--folds", type=int, default=6)
    ap.add_argument("--agreement-games", type=int, default=200)
    args = ap.parse_args()

    logging.basicConfig(level=logging.ERROR)

    frame = load_games(require_side=True, max_tier=3)
    folds = rolling_origin_splits(frame, n_folds=args.folds)
    train, _, test = temporal_split(frame)
    changes = hero_change_ordinals()
    table = hero_roles()

    # --- outcome prediction, shared accumulation across priors
    print("rolling origin ...", flush=True)
    predictions = {p: [] for p in PRIORS}
    truth = []
    for number, (tr, va, te) in enumerate(folds, start=1):
        print(f"  fold {number}", flush=True)
        engine = RatingEngine(config_for(PRIORS[0]))
        engine.changes_ = changes
        engine.accumulate(tr)
        for prior in PRIORS:
            engine.derive(config_for(prior))
            calibrator = TemperatureCalibrator().fit(
                _ratings_of(engine, va), ev.labels(va)
            )
            predictions[prior].append(calibrator.transform(_ratings_of(engine, te)))
        truth.append(ev.labels(te))
    y = np.concatenate(truth)

    # --- recommendation quality, one fit re-derived per prior
    print("pick agreement and diversity ...", flush=True)
    ranker = RatingEngine(config_for(PRIORS[0]))
    ranker.changes_ = changes
    ranker.accumulate(train)

    rows: List[dict] = []
    for prior in PRIORS:
        ranker.derive(config_for(prior))
        agreement = evaluate_pick_agreement(
            ranker, test, max_games=args.agreement_games, role_table=table
        )
        distinct, top_share = suggestion_diversity(ranker, test, table)
        scored = ev.evaluate(f"prior={prior:.0f}", y, np.concatenate(predictions[prior]), 0.5)
        interaction = float(np.std(np.triu(ranker.duo_delta_, 1)))
        rows.append({
            "prior": prior,
            "log_loss": scored["log_loss"],
            "accuracy": scored["accuracy"],
            "duo_sd": interaction,
            "top5": agreement["top5_rate"],
            "top5_chance": agreement["random_top5_rate"],
            "distinct": distinct,
            "top_hero_share": top_share,
        })
        print(f"  prior={prior:.0f} done", flush=True)

    table_out = pd.DataFrame(rows)
    table_out["top5_over_chance"] = table_out["top5"] - table_out["top5_chance"]
    print("\n" + "=" * 78)
    print("OUTCOME PREDICTION vs RECOMMENDATION SPECIFICITY")
    print("=" * 78)
    print(table_out.to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    print("\nlog_loss: lower better (what tune_priors optimises)")
    print("top5_over_chance: higher better (agreement above the chance level")
    print("  for the set actually ranked)")
    print("distinct: heroes appearing in any top-5 across 250 decisions;")
    print("  a small number means the advice barely depends on the draft")


if __name__ == "__main__":
    main()
