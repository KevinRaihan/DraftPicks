"""
Does the engine rank picks the way professionals do?

Absolute outcome prediction is a weak signal in professional play - both teams
draft competently and team skill dominates. But the product does not predict
match outcomes; it *ranks candidate picks*. Those are different questions, and
the second is measured directly here.

At each pick decision in a held-out game, score every legal hero by the rating
the draft would have after taking it, and ask where the hero the professionals
actually took lands in that ranking. Random ranking gives a mean percentile of
0.5 and top-5 agreement of roughly 5/|candidates|.

This is evidence about recommendation quality, not proof of it: professionals
pick for reasons the model cannot see - player comfort, series strategy,
denying a counterpick. Ranking the real pick highly is necessary for a useful
tool, not sufficient.
"""

import logging
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from pipeline.rating import roles

logger = logging.getLogger(__name__)


def evaluate_pick_agreement(
    engine,
    frame: pd.DataFrame,
    max_games: int = 600,
    candidate_pool: Optional[Sequence[str]] = None,
    seed: int = 0,
    role_table: Optional[Dict[str, List[str]]] = None,
) -> Dict:
    """
    Percentile rank of the professionals' actual pick among all legal heroes.

    `role_table` restricts candidates to heroes the lineup could still give a
    distinct role to. Without it the ranking includes heroes that cannot play
    the position being filled, which is most of the pool at some slots - see
    pipeline/rating/roles.py.
    """
    rng = np.random.default_rng(seed)
    pool = list(candidate_pool or engine.heroes_)
    filtered_out = 0

    percentiles: List[float] = []
    sizes: List[int] = []
    top1 = top5 = top10 = 0
    decisions = 0

    subset = frame.head(max_games)
    for blue, red, bbans, rbans in zip(
        subset["blue_picks"], subset["red_picks"],
        subset["blue_bans"], subset["red_bans"],
    ):
        blue, red = list(blue or []), list(red or [])
        if len(blue) < 5 or len(red) < 5:
            continue

        # Evaluate blue's decisions, alternating picks as the draft fills.
        for step in range(len(blue)):
            partial_blue = blue[:step]
            partial_red = red[:step]
            taken = blue[step]
            unavailable = set(partial_blue) | set(partial_red) | set(bbans or []) | set(rbans or [])
            candidates = [h for h in pool if h not in unavailable]
            if role_table:
                narrowed = roles.feasible_candidates(
                    partial_blue, candidates, role_table
                )
                # Never drop the ground truth: a professional pick the filter
                # rejects is evidence against the filter, and hiding it would
                # flatter the metric. Counted instead.
                if taken not in narrowed:
                    filtered_out += 1
                    narrowed = narrowed + [taken]
                candidates = narrowed
            if taken not in candidates or len(candidates) < 20:
                continue

            scores = np.array([
                engine.rating(partial_blue + [h], partial_red, bbans, rbans)
                for h in candidates
            ])
            order = np.argsort(-scores)
            ranked = [candidates[i] for i in order]
            position = ranked.index(taken)

            sizes.append(len(ranked))
            percentiles.append(1.0 - position / (len(ranked) - 1))
            top1 += position < 1
            top5 += position < 5
            top10 += position < 10
            decisions += 1

    if not decisions:
        return {"decisions": 0}

    return {
        "decisions": decisions,
        "mean_percentile": float(np.mean(percentiles)),
        "top1_rate": top1 / decisions,
        "top5_rate": top5 / decisions,
        "top10_rate": top10 / decisions,
        "mean_candidates": float(np.mean(sizes)),
        # Chance level for THIS ranking, not for the whole hero pool. A filter
        # that shrinks the candidate set raises the bar it has to clear, and
        # comparing a filtered top-5 rate against the unfiltered pool's chance
        # level would credit the filter for the shrinking alone.
        "random_top1_rate": float(np.mean([1.0 / n for n in sizes])),
        "random_top5_rate": float(np.mean([min(5.0, n) / n for n in sizes])),
        "random_top10_rate": float(np.mean([min(10.0, n) / n for n in sizes])),
        # Decisions where the professionals' own pick failed the role filter.
        # The honest cost of the constraint: every one is a draft the filter
        # would have refused to suggest.
        "pick_rejected_by_filter": filtered_out / decisions if role_table else None,
    }
