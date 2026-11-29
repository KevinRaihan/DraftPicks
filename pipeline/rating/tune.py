"""
Prior selection on the validation fold.

The priors control how hard each term is pulled toward its expectation, and
with ~8,800 hero pairs over 34k games most pairs are thinly observed. Choosing
these by hand is guesswork; choosing them on the *test* fold is cheating. They
are selected on validation, by log loss, and the test fold is touched once.

The defaults that shipped first (duo 40, matchup 40) were far too weak and the
engine lost to a solo-rating baseline because of it.

The grid also serves as a check on whether the interaction terms are worth
having at all. Under calendar decay the tuner drove them to the top of the
grid - the optimiser asking for them to be shrunk away - which is what the P3
negative result rested on. Under patch-aware weighting it settles on a finite
value instead, so keep the grid wide enough at both ends for that signal to
remain visible.

**Log loss cannot finish the job.** Measured 2026-09-01: every interaction
prior from 300 to 12000 scores within 0.0005 nats on rolling origin - pure
noise - while top-5 pick agreement moves 15% across the same range and the
number of distinct heroes the model will ever suggest moves with it. Picking
the argmin of a flat surface is arbitrary, and the argmin landed on 12000, the
end of the range worst for recommendations.

So ties are broken on pick agreement. Any candidate within TIE_TOLERANCE of the
best validation loss is treated as indistinguishable on prediction, and among
those the one that ranks professional picks best wins. Prediction still decides
which candidates are admissible; recommendation only chooses among equals.
See docs/04-ml/Role-Feasibility.md.
"""

import itertools
import logging
from dataclasses import replace
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from pipeline.rating.engine import RatingConfig, RatingEngine
from pipeline.rating.evaluate import labels, log_loss

logger = logging.getLogger(__name__)

# Validation log-loss differences below this are noise on a fold of a few
# thousand games; the observed spread across the whole prior grid is 0.0005.
TIE_TOLERANCE = 0.001


def tune_priors(
    train: pd.DataFrame,
    val: pd.DataFrame,
    hero_priors: Optional[List[float]] = None,
    interaction_priors: Optional[List[float]] = None,
    ban_priors: Optional[List[float]] = None,
    half_life: Optional[float] = 365.0,
    base_config: Optional[RatingConfig] = None,
    changes: Optional[Dict[str, List[int]]] = None,
    agreement_frame: Optional[pd.DataFrame] = None,
    role_table: Optional[Dict[str, List[str]]] = None,
    agreement_games: int = 120,
) -> Tuple[RatingConfig, List[Dict]]:
    """
    Grid search priors by validation log loss. Returns the best config and the trace.

    base_config carries the evidence *weighting* (recency, patch decay, change
    decay), which the priors are tuned inside rather than alongside: weighting
    changes the accumulated counts and so cannot be re-derived cheaply, while
    priors can. Pass `changes` whenever base_config uses change decay.

    Pass `agreement_frame` to break ties on pick agreement - see the module
    docstring. Without it the tuner is a pure argmin over log loss, which on a
    flat surface is an arbitrary choice.
    """
    hero_priors = hero_priors or [50.0, 120.0, 200.0, 400.0]
    interaction_priors = interaction_priors or [80.0, 160.0, 320.0, 1500.0, 12000.0]
    ban_priors = ban_priors or [60.0, 200.0, 2000.0]

    y_val = labels(val)
    trace: List[Dict] = []
    best_config, best_loss = None, np.inf

    base = base_config or RatingConfig(recency_half_life_days=half_life)

    # Counts do not depend on the priors, so accumulate once and re-derive.
    engine = RatingEngine(base)
    engine.changes_ = changes
    engine.accumulate(train)

    for hero_prior, interaction, ban in itertools.product(
        hero_priors, interaction_priors, ban_priors
    ):
        config = replace(
            base,
            hero_prior=hero_prior,
            duo_prior=interaction,
            matchup_prior=interaction,
            ban_prior=ban,
        )
        engine.derive(config)
        loss = log_loss(y_val, engine.predict_proba(val))
        trace.append({
            "hero_prior": hero_prior,
            "interaction_prior": interaction,
            "ban_prior": ban,
            "val_log_loss": loss,
        })
        logger.info(
            "hero=%.0f interaction=%.0f ban=%.0f -> val log loss %.5f",
            hero_prior, interaction, ban, loss,
        )
        if loss < best_loss:
            best_config, best_loss = config, loss

    logger.info("best val log loss %.5f", best_loss)

    if agreement_frame is None or len(agreement_frame) == 0:
        return best_config, trace

    # Everything statistically level with the winner is a candidate; among
    # those, prefer the one that ranks real picks best. Scored on the same
    # validation rows the loss was measured on, so nothing new is spent.
    from pipeline.rating.pick_agreement import evaluate_pick_agreement

    contenders = [
        row for row in trace if row["val_log_loss"] <= best_loss + TIE_TOLERANCE
    ]
    if len(contenders) <= 1:
        return best_config, trace

    scored_contenders = []
    for row in contenders:
        config = replace(
            base,
            hero_prior=row["hero_prior"],
            duo_prior=row["interaction_prior"],
            matchup_prior=row["interaction_prior"],
            ban_prior=row["ban_prior"],
        )
        engine.derive(config)
        scored = evaluate_pick_agreement(
            engine, agreement_frame, max_games=agreement_games,
            role_table=role_table,
        )
        if not scored.get("decisions"):
            continue
        # Above chance for the set actually ranked, not the raw rate: a filter
        # or a smaller pool changes the bar, and the raw number would reward
        # that rather than the ranking.
        margin = scored["top5_rate"] - scored["random_top5_rate"]
        row["top5_over_chance"] = margin
        scored_contenders.append((margin, row["val_log_loss"], config))

    if not scored_contenders:
        return best_config, trace

    # Agreement decides, and log loss breaks *its* ties. Without the second key
    # the winner among equally-agreeing configs is whichever the grid happened
    # to visit first, which is how a run on 2026-09-02 moved ban_prior from 200
    # to 60 - a parameter that cannot affect pick ranking at all, because the
    # ban term contributes the same constant to every candidate - and cost
    # 0.0015 nats for nothing.
    scored_contenders.sort(key=lambda item: (-item[0], item[1]))
    best_score, best_tied_loss, chosen = scored_contenders[0]

    logger.info(
        "%d configs within %.4f of the best loss; chose hero=%.0f "
        "interaction=%.0f ban=%.0f on pick agreement (+%.4f over chance, "
        "val loss %.5f)",
        len(contenders), TIE_TOLERANCE, chosen.hero_prior, chosen.duo_prior,
        chosen.ban_prior, best_score, best_tied_loss,
    )
    return chosen, trace
