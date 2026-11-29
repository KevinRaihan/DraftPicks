"""
Bayesian additive rating engine.

    R = side
      + sum(hero ratings, blue)      - sum(hero ratings, red)
      + sum(duo deltas,   blue)      - sum(duo deltas,   red)
      + sum(matchup deltas, blue vs red)
      + ban term

    P(blue wins) = sigmoid(R)

Three properties matter, and each is a deliberate choice rather than a
convenience:

**Shrinkage.** Every term is pulled toward its expectation by a prior. With
34k games and 133 heroes there are ~8,800 hero pairs, so most pairs are seen a
handful of times; unshrunk pair win rates are noise, and the v1.x pipeline used
them raw. The prior strength is exposed as a user-facing risk control.

**Interactions as deltas from expected.** A duo's rating is what the pair
achieves *beyond* what its two heroes achieve individually. Measuring a raw
pair win rate would mostly restate that both heroes are strong, and adding that
to the solo ratings double-counts them.

**Antisymmetry by construction.** Blue terms are added and red terms
subtracted, so f(A,B) = 1 - f(B,A) holds exactly, and the side prior cannot
leak into hero ratings.

Not role-conditioned, unlike DraftGap. We have picks in draft order, not role
assignments, and inferring role from a hero's primary role would be an
approximation applied to every term. With 34k games rather than millions,
splitting each statistic five ways would also fragment the evidence badly. See
docs/04-ml/Rating-Engine.md.
"""

import logging
import math
from dataclasses import dataclass, replace, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from pipeline.rating import composition as comp
from pipeline.rating.elo import rating_to_winrate, winrate_to_rating

# Below this many observations a term is reported but flagged. Matches
# pipeline/meta.py so the same figure is never called reliable in one view and
# thin in another.
MIN_RELIABLE = 30


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple:
    """Wilson score interval; stays inside [0, 1] at the small counts here."""
    if total <= 0:
        return (0.0, 1.0)
    phat = successes / total
    denominator = 1 + z * z / total
    centre = (phat + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(
        phat * (1 - phat) / total + z * z / (4 * total * total)
    ) / denominator
    return (max(0.0, centre - margin), min(1.0, centre + margin))

logger = logging.getLogger(__name__)


@dataclass
class RatingConfig:
    """
    Prior strengths, in units of pseudo-games.

    Higher means more shrinkage: safer, more conventional suggestions. These
    are the "risk level" the interface exposes. Defaults are scaled to our
    corpus - DraftGap's 250-3000 assume millions of games.
    """
    hero_prior: float = 50.0
    duo_prior: float = 40.0
    matchup_prior: float = 40.0
    ban_prior: float = 60.0
    recency_half_life_days: Optional[float] = 365.0
    ban_weight: float = 1.0

    # Patch-aware weighting. Calendar decay treats balance as drifting
    # smoothly, but it does not: a patch lands and a hero's kit is different
    # the next day. Two knobs, both off by default so the calendar model stays
    # the baseline any change has to beat.
    #
    # recency_half_life_patches decays by patches elapsed rather than days,
    # so a quiet three months costs less evidence than three months of weekly
    # patches.
    #
    # change_decay discounts a hero's own history across its own balance
    # changes: evidence for Fanny from before Fanny was reworked describes a
    # different hero, while the same game remains perfectly good evidence for
    # everyone else in it. Applied per hero rather than per game for exactly
    # that reason. 1.0 disables it.
    recency_half_life_patches: Optional[float] = None
    change_decay: float = 1.0

    # Hero terms are weighted separately from the interaction terms, because
    # they want opposite things. Measured on validation and confirmed on test:
    # hero strength is persistent and every extra game helps, so decaying it
    # only adds variance (no decay 0.6883 vs 180-day decay 0.6905, hero terms
    # alone). Synergy and matchup evidence is the part that goes stale when a
    # kit changes, and it is also the data-starved part, so cleaning it is
    # worth the games it costs.
    #
    # None means "inherit the interaction setting"; set explicitly to opt out.
    # hero_recency_half_life_days = 0 disables decay on hero terms entirely.
    hero_recency_half_life_days: Optional[float] = None
    hero_recency_half_life_patches: Optional[float] = None
    hero_change_decay: Optional[float] = None

    # Archetype-pooled duo prior. The median hero pair has a handful of games,
    # so the duo prior dominates it, and a prior centred on
    # rating_to_winrate(expected_duo) says "a pair we have not seen has no
    # synergy". Pooling by archetype pair says instead "it has whatever pairs
    # of this shape have", over 36 cells rather than 4,158 hero pairs.
    #
    # The value is the cell's own shrinkage, in pseudo-observations: a cell is
    # pulled toward zero offset by this much before it is allowed to move a
    # hero pair. None disables the feature and restores the zero-synergy
    # prior, which is the baseline any change has to beat.
    archetype_prior: Optional[float] = None

    def hero_weighting(self) -> "RatingConfig":
        """This config as it applies to hero terms."""
        if (self.hero_recency_half_life_days is None
                and self.hero_recency_half_life_patches is None
                and self.hero_change_decay is None):
            return self
        return replace(
            self,
            recency_half_life_days=(
                None if not self.hero_recency_half_life_days
                else self.hero_recency_half_life_days
            ),
            recency_half_life_patches=self.hero_recency_half_life_patches,
            change_decay=(
                self.change_decay if self.hero_change_decay is None
                else self.hero_change_decay
            ),
        )


class RatingEngine:
    name = "rating_engine"

    def __init__(self, config: Optional[RatingConfig] = None):
        self.config = config or RatingConfig()
        self.heroes_: List[str] = []
        self.index_: Dict[str, int] = {}
        # {hero: [patch ordinals on which it was changed]}, set by the caller
        # when change_decay is in use. Left None so the engine stays usable
        # without the patch tables.
        self.changes_: Optional[Dict[str, List[int]]] = None
        # {hero: [archetype tags]}, set by the caller when archetype_prior is
        # in use. Left None so the engine stays usable without the hero table.
        self.archetypes_: Optional[Dict[str, List[str]]] = None
        self.tags_: List[str] = []
        self.tag_matrix_: Optional[np.ndarray] = None
        # {hero: {tags, magic, mobility}} and the fitted composition weights,
        # in rating points per feature. Both set by the caller after fitting;
        # left None so an engine without them simply omits the term rather
        # than reporting a zero that reads as a measurement.
        self.attributes_: Optional[Dict[str, Dict]] = None
        self.composition_weights_: Optional[np.ndarray] = None
        self.composition_baseline_: Optional[np.ndarray] = None
        # Cross-team composition: how the two lineup shapes stand against each
        # other. Antisymmetric, so it needs no baseline.
        self.cross_weights_: Optional[np.ndarray] = None

    # ---------------------------------------------------------------- fitting

    def _weights(self, frame: pd.DataFrame, config: Optional[RatingConfig] = None) -> np.ndarray:
        """
        Exponential recency weights on match age.

        Applied to counts *before* shrinkage, so stale evidence widens
        uncertainty rather than producing a confident out-of-date estimate.

        Age is measured in patches when recency_half_life_patches is set and
        the frame carries a patch_ordinal column, and in days otherwise.
        """
        config = config or self.config
        if config.recency_half_life_patches and "patch_ordinal" in frame:
            ordinals = pd.to_numeric(frame["patch_ordinal"], errors="coerce")
            if ordinals.notna().any():
                age = ordinals.max() - ordinals
                # An unlabelled game is as old as the oldest labelled one
                # rather than as new as the newest; guessing in the optimistic
                # direction would silently promote undated evidence.
                age = age.fillna(age.max()).to_numpy()
                return np.power(0.5, age / config.recency_half_life_patches)
            logger.warning("patch decay requested but no game carries a patch ordinal")

        half_life = config.recency_half_life_days
        if not half_life:
            return np.ones(len(frame), dtype=float)

        dates = pd.to_datetime(frame["date"], errors="coerce")
        newest = dates.max()
        age_days = (newest - dates).dt.total_seconds() / 86400.0
        age_days = age_days.fillna(age_days.max() if len(age_days) else 0.0)
        return np.power(0.5, age_days.to_numpy() / half_life)

    def _change_multipliers(
        self, frame: pd.DataFrame, config: Optional[RatingConfig] = None
    ) -> Optional[np.ndarray]:
        """
        Per (game, hero) discount for balance changes since the game was played.

        Returns an (n_games, n_heroes) array, or None when the feature is off
        or the inputs to compute it are missing. Dense because n_heroes is
        ~130 and n_games ~20k: 20MB, built once, and it keeps the inner loop a
        plain lookup.
        """
        decay = (config or self.config).change_decay
        if decay >= 1.0 or "patch_ordinal" not in frame or self.changes_ is None:
            return None

        ordinals = pd.to_numeric(frame["patch_ordinal"], errors="coerce")
        if not ordinals.notna().any():
            return None
        ordinals = ordinals.fillna(ordinals.min()).to_numpy()

        n_games, n_heroes = len(frame), len(self.heroes_)
        counts = np.zeros((n_games, n_heroes), dtype=float)
        for hero, change_ordinals in self.changes_.items():
            index = self.index_.get(hero)
            if index is None or not change_ordinals:
                continue
            marks = np.asarray(sorted(change_ordinals), dtype=float)
            # Changes strictly after the game was played.
            counts[:, index] = len(marks) - np.searchsorted(marks, ordinals, side="right")

        return np.power(decay, counts)

    def _build_tag_matrix(self) -> None:
        """
        (n_heroes x n_tags) membership matrix for the archetype pooling.

        Built once per fit so derive() stays cheap enough to call repeatedly
        during a prior sweep. None when no tags were supplied, which disables
        the pooling rather than failing.
        """
        self.tags_, self.tag_matrix_ = [], None
        if not self.archetypes_:
            return
        tags = sorted({t for values in self.archetypes_.values() for t in values})
        if not tags:
            return

        position = {tag: k for k, tag in enumerate(tags)}
        matrix = np.zeros((len(self.heroes_), len(tags)), dtype=float)
        for hero, hero_tags in self.archetypes_.items():
            i = self.index_.get(hero)
            if i is None:
                continue
            for tag in hero_tags:
                k = position.get(tag)
                if k is not None:
                    matrix[i, k] = 1.0

        self.tags_ = tags
        self.tag_matrix_ = matrix

    def _archetype_offset(
        self, duo_w: np.ndarray, duo_win: np.ndarray, expected_rate: np.ndarray
    ) -> Optional[np.ndarray]:
        """
        Win-rate offset for every hero pair, pooled over archetype pairs.

        Pools the *residual* - observed wins minus what the two heroes' own
        ratings already predict - rather than the raw pair win rate. The raw
        rate would re-count hero strength: `cc` heroes winning 51.5% together
        says nothing about synergy if `cc` heroes simply win, and the hero
        term has already claimed that. What is left after the hero term is
        subtracted is the part a synergy prior is entitled to.

        Cell weights are in directed tag-pair observations, not games: a pair
        appears once per ordering and once per combination of the two heroes'
        tags. That inflates the denominator uniformly, so it cancels in the
        ratio and only sets the scale of `archetype_prior`.
        """
        prior = self.config.archetype_prior
        matrix = self.tag_matrix_
        if prior is None or matrix is None:
            return None

        residual = duo_win - duo_w * expected_rate
        cell_weight = matrix.T @ duo_w @ matrix
        cell_residual = matrix.T @ residual @ matrix
        # Each cell shrinks toward "no offset" on its own evidence, so a thin
        # cell cannot move a hero pair far.
        cell_offset = cell_residual / (cell_weight + prior)
        self.archetype_cells_ = {
            "tags": list(self.tags_),
            "offset": cell_offset,
            "weight": cell_weight,
        }

        # A hero pair takes the mean of the cells its tags put it in. Heroes
        # with no tags land in no cell and keep the zero-synergy prior.
        combinations = matrix.sum(axis=1)[:, None] * matrix.sum(axis=1)[None, :]
        pooled = matrix @ cell_offset @ matrix.T
        return np.where(combinations > 0, pooled / np.maximum(combinations, 1.0), 0.0)

    def fit(self, frame: pd.DataFrame) -> "RatingEngine":
        """Accumulate weighted counts, then derive ratings from them."""
        self.accumulate(frame)
        return self.derive()

    def accumulate(self, frame: pd.DataFrame) -> "RatingEngine":
        """
        Weighted win/appearance counts for every term.

        Separated from derive() because the counts do not depend on the priors
        — only the shrinkage does. Tuning therefore accumulates once and
        re-derives per candidate, turning a grid search from dozens of full
        passes over the corpus into one.
        """
        heroes = set()
        for column in ("blue_picks", "red_picks", "blue_bans", "red_bans"):
            for entry in frame[column]:
                heroes.update(entry or [])
        self.heroes_ = sorted(heroes)
        self.index_ = {h: i for i, h in enumerate(self.heroes_)}
        n = len(self.heroes_)
        self._build_tag_matrix()

        hero_config = self.config.hero_weighting()
        w = self._weights(frame)
        change_mult = self._change_multipliers(frame)
        hero_w_row = self._weights(frame, hero_config)
        hero_change_mult = self._change_multipliers(frame, hero_config)
        blue_won = (frame["winner_side"] == "blue").to_numpy()

        hero_w = np.zeros(n)
        hero_win = np.zeros(n)
        duo_w = np.zeros((n, n))
        duo_win = np.zeros((n, n))
        mu_w = np.zeros((n, n))
        mu_win = np.zeros((n, n))
        ban_w = np.zeros(n)
        ban_win = np.zeros(n)

        # Unweighted counts, kept beside the weighted ones. The weighted count
        # is what the shrinkage arithmetic needs; the raw count is what a
        # person needs in order to judge a number ("299 games" means something,
        # "141.7 effective games" does not). The Evidence Sheet shows both.
        hero_n = np.zeros(n, dtype=np.int32)
        hero_nwin = np.zeros(n, dtype=np.int32)
        duo_n = np.zeros((n, n), dtype=np.int32)
        duo_nwin = np.zeros((n, n), dtype=np.int32)
        mu_n = np.zeros((n, n), dtype=np.int32)
        mu_nwin = np.zeros((n, n), dtype=np.int32)
        ban_n = np.zeros(n, dtype=np.int32)
        ban_nwin = np.zeros(n, dtype=np.int32)

        blue_picks = frame["blue_picks"].tolist()
        red_picks = frame["red_picks"].tolist()
        blue_bans = frame["blue_bans"].tolist()
        red_bans = frame["red_bans"].tolist()

        for row in range(len(frame)):
            base = w[row]
            hero_base = hero_w_row[row]
            won = blue_won[row]
            b = [self.index_[h] for h in (blue_picks[row] or []) if h in self.index_]
            r = [self.index_[h] for h in (red_picks[row] or []) if h in self.index_]

            hero_mult = change_mult[row] if change_mult is not None else None
            solo_mult = hero_change_mult[row] if hero_change_mult is not None else None

            for i in b:
                wi = hero_base * solo_mult[i] if solo_mult is not None else hero_base
                hero_w[i] += wi
                hero_win[i] += wi * won
                hero_n[i] += 1
                hero_nwin[i] += won
            for i in r:
                wi = hero_base * solo_mult[i] if solo_mult is not None else hero_base
                hero_w[i] += wi
                hero_win[i] += wi * (not won)
                hero_n[i] += 1
                hero_nwin[i] += not won

            # Duos are unordered: accumulate symmetrically.
            for team, team_won in ((b, won), (r, not won)):
                for x in range(len(team)):
                    for y in range(x + 1, len(team)):
                        i, j = team[x], team[y]
                        wij = (
                            base * hero_mult[i] * hero_mult[j]
                            if hero_mult is not None else base
                        )
                        duo_w[i, j] += wij
                        duo_w[j, i] += wij
                        duo_win[i, j] += wij * team_won
                        duo_win[j, i] += wij * team_won
                        duo_n[i, j] += 1
                        duo_n[j, i] += 1
                        duo_nwin[i, j] += team_won
                        duo_nwin[j, i] += team_won

            # Matchups are directed: [i, j] is i's record against j. Recording
            # both directions uses each encounter as evidence twice over, which
            # is what symmetrising a matchup means.
            for i in b:
                for j in r:
                    wij = (
                        base * hero_mult[i] * hero_mult[j]
                        if hero_mult is not None else base
                    )
                    mu_w[i, j] += wij
                    mu_win[i, j] += wij * won
                    mu_w[j, i] += wij
                    mu_win[j, i] += wij * (not won)
                    mu_n[i, j] += 1
                    mu_n[j, i] += 1
                    mu_nwin[i, j] += won
                    mu_nwin[j, i] += not won

            for hero_list, banner_won in (
                (blue_bans[row] or [], won), (red_bans[row] or [], not won)
            ):
                for h in hero_list:
                    i = self.index_.get(h)
                    if i is not None:
                        wi = base * hero_mult[i] if hero_mult is not None else base
                        ban_w[i] += wi
                        ban_win[i] += wi * banner_won
                        ban_n[i] += 1
                        ban_nwin[i] += banner_won

        self._counts = {
            "hero_w": hero_w, "hero_win": hero_win,
            "duo_w": duo_w, "duo_win": duo_win,
            "mu_w": mu_w, "mu_win": mu_win,
            "ban_w": ban_w, "ban_win": ban_win,
            "hero_n": hero_n, "hero_nwin": hero_nwin,
            "duo_n": duo_n, "duo_nwin": duo_nwin,
            "mu_n": mu_n, "mu_nwin": mu_nwin,
            "ban_n": ban_n, "ban_nwin": ban_nwin,
            "blue_won_w": float((w * blue_won).sum()), "total_w": float(w.sum()),
            "n_games": len(frame),
        }

        # Provenance for the Evidence Sheet: what a figure was learned from.
        dates = pd.to_datetime(frame["date"], errors="coerce")
        patches = frame["patch"].dropna().unique() if "patch" in frame else []
        self.window_ = {
            "games": int(len(frame)),
            "date_from": str(dates.min())[:10] if dates.notna().any() else None,
            "date_to": str(dates.max())[:10] if dates.notna().any() else None,
            "patches": int(len(patches)),
            "patch_from": str(min(patches)) if len(patches) else None,
            "patch_to": str(max(patches)) if len(patches) else None,
        }
        return self

    def derive(self, config: Optional[RatingConfig] = None) -> "RatingEngine":
        """Apply priors to the accumulated counts. Cheap; safe to call repeatedly."""
        if config is not None:
            self.config = config
        cfg = self.config
        c = self._counts
        hero_w, hero_win = c["hero_w"], c["hero_win"]
        duo_w, duo_win = c["duo_w"], c["duo_win"]
        mu_w, mu_win = c["mu_w"], c["mu_win"]
        ban_w, ban_win = c["ban_w"], c["ban_win"]
        n = len(self.heroes_)

        # Side term, fit rather than assumed.
        total_w = c["total_w"]
        self.side_ = float(winrate_to_rating(
            c["blue_won_w"] / total_w if total_w else 0.5
        ))

        # Hero ratings, shrunk toward even.
        self.hero_rating_ = winrate_to_rating(
            (hero_win + cfg.hero_prior * 0.5) / (hero_w + cfg.hero_prior)
        )
        self.hero_games_ = hero_w
        self.hero_n_ = c["hero_n"]
        self.hero_nwin_ = c["hero_nwin"]

        # Duo delta: observed minus what the pair's solo ratings already imply.
        expected_duo = self.hero_rating_[:, None] + self.hero_rating_[None, :]
        expected_rate = rating_to_winrate(expected_duo)

        # Where the prior pulls a thin pair to. Without archetype pooling that
        # is the pair's own hero ratings and nothing else, i.e. "no synergy".
        self.archetype_offset_ = self._archetype_offset(duo_w, duo_win, expected_rate)
        duo_centre = expected_rate
        if self.archetype_offset_ is not None:
            duo_centre = np.clip(expected_rate + self.archetype_offset_, 1e-6, 1 - 1e-6)
        self.duo_centre_ = duo_centre

        duo_adjusted = (duo_win + cfg.duo_prior * duo_centre) / (duo_w + cfg.duo_prior)
        self.duo_delta_ = winrate_to_rating(duo_adjusted) - expected_duo
        np.fill_diagonal(self.duo_delta_, 0.0)
        self.duo_games_ = duo_w
        self.duo_n_ = c["duo_n"]
        self.duo_nwin_ = c["duo_nwin"]

        # Matchup delta: same idea across teams.
        expected_mu = self.hero_rating_[:, None] - self.hero_rating_[None, :]
        mu_adjusted = (
            mu_win + cfg.matchup_prior * rating_to_winrate(expected_mu)
        ) / (mu_w + cfg.matchup_prior)
        self.matchup_delta_ = winrate_to_rating(mu_adjusted) - expected_mu
        np.fill_diagonal(self.matchup_delta_, 0.0)
        # Force exact antisymmetry: m[i,j] == -m[j,i].
        self.matchup_delta_ = 0.5 * (self.matchup_delta_ - self.matchup_delta_.T)
        self.matchup_games_ = mu_w
        self.matchup_n_ = c["mu_n"]
        self.matchup_nwin_ = c["mu_nwin"]

        # Ban value: how a side fares having removed this hero, beyond even.
        self.ban_delta_ = winrate_to_rating(
            (ban_win + cfg.ban_prior * 0.5) / (ban_w + cfg.ban_prior)
        )
        self.ban_games_ = ban_w
        self.ban_n_ = c["ban_n"]
        self.ban_nwin_ = c["ban_nwin"]

        logger.debug(
            "derived over %d games, %d heroes (effective weight %.0f)",
            c["n_games"], n, total_w,
        )
        return self

    # -------------------------------------------------------------- inference

    def _ids(self, heroes: Optional[Sequence[str]]) -> List[int]:
        return [self.index_[h] for h in (heroes or []) if h in self.index_]

    def rating(
        self,
        blue_picks: Sequence[str],
        red_picks: Sequence[str],
        blue_bans: Optional[Sequence[str]] = None,
        red_bans: Optional[Sequence[str]] = None,
    ) -> float:
        return self.explain(blue_picks, red_picks, blue_bans, red_bans)["total"]

    # ------------------------------------------------------------- evidence

    def evidence(self, kind: str, a: str, b: Optional[str] = None) -> Optional[Dict]:
        """
        Everything needed to justify one term to a person.

        The UI's Evidence Sheet renders exactly this. It exists because the
        shrunk point estimate on its own is misleading in the one direction
        that matters: a duo with a 62% raw win rate over 299 games becomes
        +1.3 rating points, and without seeing the prior and the sample size
        that looks like the model disagreeing with the data rather than the
        model declining to over-read it.

        Returns None when the term does not apply to known heroes, so callers
        render an empty state rather than a fabricated one.
        """
        i = self.index_.get(a)
        if i is None:
            return None
        j = self.index_.get(b) if b is not None else None
        if b is not None and j is None:
            return None

        cfg = self.config
        # Where the prior pulls this term to, in rating points, when that is
        # somewhere other than "no effect". Only the duo term has one.
        pooled = None
        if kind == "hero":
            value = float(self.hero_rating_[i])
            n, wins = int(self.hero_n_[i]), int(self.hero_nwin_[i])
            effective, prior, expected = float(self.hero_games_[i]), cfg.hero_prior, 0.0
        elif kind == "duo":
            value = float(self.duo_delta_[i, j])
            n, wins = int(self.duo_n_[i, j]), int(self.duo_nwin_[i, j])
            effective, prior = float(self.duo_games_[i, j]), cfg.duo_prior
            expected = float(self.hero_rating_[i] + self.hero_rating_[j])
            if getattr(self, "archetype_offset_", None) is not None:
                centre = float(self.duo_centre_[i, j])
                pooled = float(winrate_to_rating(centre)) - expected
        elif kind == "matchup":
            value = float(self.matchup_delta_[i, j])
            n, wins = int(self.matchup_n_[i, j]), int(self.matchup_nwin_[i, j])
            effective, prior = float(self.matchup_games_[i, j]), cfg.matchup_prior
            expected = float(self.hero_rating_[i] - self.hero_rating_[j])
        elif kind == "ban":
            value = float(self.ban_delta_[i])
            n, wins = int(self.ban_n_[i]), int(self.ban_nwin_[i])
            effective, prior, expected = float(self.ban_games_[i]), cfg.ban_prior, 0.0
        else:
            return None

        raw_rate = wins / n if n else None
        low, high = wilson_interval(wins, n)

        # The interval is on the *observed* rate, expressed in the same units
        # as the value. It is deliberately not an interval on the shrunk
        # estimate: the honest statement is "the data alone supports this
        # range, and the prior pulled the estimate to here", which is what
        # lets a reader see the shrinkage doing its work.
        if n:
            interval = [
                float(winrate_to_rating(low) - expected),
                float(winrate_to_rating(high) - expected),
            ]
            observed = float(winrate_to_rating(raw_rate) - expected)
        else:
            interval, observed = None, None

        return {
            "kind": kind,
            "subject": a if b is None else f"{a} + {b}" if kind == "duo" else f"{a} vs {b}",
            "value": value,
            "observed": observed,
            "interval": interval,
            "raw_rate": raw_rate,
            "n": n,
            "wins": wins,
            "effective_n": effective,
            "prior": float(prior),
            # Fraction of the estimate coming from the prior rather than the
            # evidence. 1.0 means the number is entirely prior.
            "shrinkage": float(prior / (effective + prior)) if (effective + prior) else 1.0,
            "reliable": n >= MIN_RELIABLE,
            # The archetype-pooled prior centre, in the same units as `value`.
            # None when the pooling is off, so the sheet renders nothing
            # rather than a zero that reads as a measurement.
            "pooled_prior": pooled,
            "window": getattr(self, "window_", None),
        }

    def explain(
        self,
        blue_picks: Sequence[str],
        red_picks: Sequence[str],
        blue_bans: Optional[Sequence[str]] = None,
        red_bans: Optional[Sequence[str]] = None,
    ) -> Dict:
        """
        The prediction and every named term that produced it.

        This is the engine's reason for existing: the attribution waterfall in
        expert mode renders exactly this structure. A scalar would rank picks
        without ever explaining one.
        """
        b = self._ids(blue_picks)
        r = self._ids(red_picks)
        bb = self._ids(blue_bans)
        rb = self._ids(red_bans)

        terms: List[Dict] = []
        total = self.side_
        terms.append({"kind": "side", "label": "Blue side", "points": self.side_})

        for i in b:
            total += self.hero_rating_[i]
            terms.append({
                "kind": "hero", "team": "blue", "label": self.heroes_[i],
                "points": float(self.hero_rating_[i]),
                "games": float(self.hero_games_[i]),
                "n": int(self.hero_n_[i]),
                "ref": {"kind": "hero", "a": self.heroes_[i]},
            })
        for i in r:
            total -= self.hero_rating_[i]
            terms.append({
                "kind": "hero", "team": "red", "label": self.heroes_[i],
                "points": float(-self.hero_rating_[i]),
                "games": float(self.hero_games_[i]),
                "n": int(self.hero_n_[i]),
                "ref": {"kind": "hero", "a": self.heroes_[i]},
            })

        for team, ids, sign in (("blue", b, 1.0), ("red", r, -1.0)):
            for x in range(len(ids)):
                for y in range(x + 1, len(ids)):
                    i, j = ids[x], ids[y]
                    value = sign * self.duo_delta_[i, j]
                    total += value
                    terms.append({
                        "kind": "duo", "team": team,
                        "label": f"{self.heroes_[i]} + {self.heroes_[j]}",
                        "points": float(value),
                        "games": float(self.duo_games_[i, j]),
                        "n": int(self.duo_n_[i, j]),
                        "ref": {"kind": "duo", "a": self.heroes_[i], "b": self.heroes_[j]},
                    })

        for i in b:
            for j in r:
                value = self.matchup_delta_[i, j]
                total += value
                terms.append({
                    "kind": "matchup", "team": "blue",
                    "label": f"{self.heroes_[i]} vs {self.heroes_[j]}",
                    "points": float(value),
                    "games": float(self.matchup_games_[i, j]),
                    "n": int(self.matchup_n_[i, j]),
                    "ref": {"kind": "matchup", "a": self.heroes_[i], "b": self.heroes_[j]},
                })

        for team, ids, sign in (("blue", bb, 1.0), ("red", rb, -1.0)):
            for i in ids:
                value = sign * self.config.ban_weight * self.ban_delta_[i]
                total += value
                terms.append({
                    "kind": "ban", "team": team,
                    "label": f"ban {self.heroes_[i]}",
                    "points": float(value),
                    "games": float(self.ban_games_[i]),
                    "n": int(self.ban_n_[i]),
                    "ref": {"kind": "ban", "a": self.heroes_[i]},
                })

        # Composition, per side and only for a lineup that is finished. The
        # term is built from means and a spread, so it says nothing until a
        # side has five picks - see pipeline/rating/composition.py for the
        # measurement that sets the threshold. A side short of five contributes
        # nothing and reports nothing, rather than a zero that would read as
        # "assessed, and balanced".
        weights = getattr(self, "composition_weights_", None)
        attributes = getattr(self, "attributes_", None)
        for team, picks, sign in (
            ("blue", blue_picks, 1.0), ("red", red_picks, -1.0)
        ):
            points = comp.side_points(
                picks, attributes, weights,
                getattr(self, "composition_baseline_", None),
            )
            if points is None:
                continue
            value = sign * points
            total += value
            terms.append({
                "kind": "composition", "team": team,
                "label": f"{team.capitalize()} composition",
                "points": float(value),
                "ref": {"kind": "composition", "a": team},
                # Composition belongs to a lineup, not to a hero, so there is
                # no name the evidence endpoint could look it up by. The
                # breakdown travels with the term instead.
                "detail": comp.side_detail(
                    picks, attributes, weights,
                    getattr(self, "composition_baseline_", None),
                ),
            })

        # Cross-team composition. One term for the draft rather than one per
        # side: the features are antisymmetric, so the quantity already belongs
        # to the pairing rather than to either lineup.
        cross_weights = getattr(self, "cross_weights_", None)
        cross_value = comp.cross_points(
            blue_picks, red_picks, attributes, cross_weights
        )
        if cross_value is not None:
            total += cross_value
            terms.append({
                "kind": "cross", "team": "blue",
                "label": "Lineup counter",
                "points": float(cross_value),
                "ref": {"kind": "cross", "a": "blue"},
                "detail": comp.cross_detail(
                    blue_picks, red_picks, attributes, cross_weights
                ),
            })

        return {
            "total": float(total),
            "win_probability": float(rating_to_winrate(total)),
            "terms": terms,
            "window": getattr(self, "window_", None),
        }

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        out = np.empty(len(frame), dtype=float)
        blue_picks = frame["blue_picks"].tolist()
        red_picks = frame["red_picks"].tolist()
        blue_bans = frame["blue_bans"].tolist() if "blue_bans" in frame else [None] * len(frame)
        red_bans = frame["red_bans"].tolist() if "red_bans" in frame else [None] * len(frame)
        for i in range(len(frame)):
            out[i] = rating_to_winrate(self.rating(
                blue_picks[i], red_picks[i], blue_bans[i], red_bans[i]
            ))
        return out

    def predict_partial(self, frame: pd.DataFrame, n_blue: int, n_red: int) -> np.ndarray:
        """Predictions with only the first n picks per side revealed."""
        truncated = frame.copy()
        truncated["blue_picks"] = [ (p or [])[:n_blue] for p in frame["blue_picks"] ]
        truncated["red_picks"] = [ (p or [])[:n_red] for p in frame["red_picks"] ]
        return self.predict_proba(truncated)
