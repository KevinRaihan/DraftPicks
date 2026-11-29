"""
Jointly fitted additive model.

The closed-form engine estimates hero strength from raw win rates, which in
professional play confounds two very different things: how good a hero is, and
how good the teams that pick it are. ONIC winning with a hero makes that hero
look strong. With team skill unmodelled, the hero terms absorb it, and the
draft signal that remains is close to nothing — which is exactly what the first
evaluation showed (without the ban term the engine did not beat always-guessing
blue).

Fitting team strength and draft terms *together* separates them. Each hero
coefficient is then "what this hero contributes once you already know who is
playing", which is the quantity a draft assistant actually needs.

Still additive and still fully decomposable: every coefficient is a named
contribution in rating space, so the attribution waterfall works exactly as
before. L2 regularisation is the same shrinkage idea as the closed-form priors,
applied by the fit rather than assumed in advance.
"""

import logging
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.linear_model import LogisticRegression

from pipeline.rating.elo import SCALE

logger = logging.getLogger(__name__)


class LogisticRatingModel:
    """Additive draft model with an explicit team-strength term."""

    name = "logistic_rating"

    def __init__(
        self,
        C: float = 1.0,
        use_teams: bool = True,
        use_bans: bool = True,
        recency_half_life_days: Optional[float] = 365.0,
    ):
        self.C = C
        self.use_teams = use_teams
        self.use_bans = use_bans
        self.recency_half_life_days = recency_half_life_days

    # ------------------------------------------------------------- design

    def _index(self, frame: pd.DataFrame) -> None:
        heroes, teams = set(), set()
        for column in ("blue_picks", "red_picks", "blue_bans", "red_bans"):
            for entry in frame[column]:
                heroes.update(entry or [])
        for column in ("blue_team", "red_team"):
            if column in frame:
                teams.update(t for t in frame[column] if isinstance(t, str))

        self.heroes_ = sorted(heroes)
        self.hero_index_ = {h: i for i, h in enumerate(self.heroes_)}
        self.teams_ = sorted(teams) if self.use_teams else []
        self.team_index_ = {t: i for i, t in enumerate(self.teams_)}

        self.n_heroes_ = len(self.heroes_)
        self.n_teams_ = len(self.teams_)
        self.pick_offset_ = 0
        self.ban_offset_ = self.n_heroes_ if self.use_bans else self.n_heroes_
        self.team_offset_ = self.n_heroes_ + (self.n_heroes_ if self.use_bans else 0)
        self.n_features_ = self.team_offset_ + self.n_teams_

    def _design(self, frame: pd.DataFrame) -> sparse.csr_matrix:
        rows, cols, vals = [], [], []

        blue_picks = frame["blue_picks"].tolist()
        red_picks = frame["red_picks"].tolist()
        blue_bans = frame["blue_bans"].tolist()
        red_bans = frame["red_bans"].tolist()
        blue_team = frame["blue_team"].tolist() if "blue_team" in frame else [None] * len(frame)
        red_team = frame["red_team"].tolist() if "red_team" in frame else [None] * len(frame)

        for row in range(len(frame)):
            def add(index: Optional[int], value: float) -> None:
                if index is not None:
                    rows.append(row)
                    cols.append(index)
                    vals.append(value)

            for hero in blue_picks[row] or []:
                i = self.hero_index_.get(hero)
                add(None if i is None else self.pick_offset_ + i, 1.0)
            for hero in red_picks[row] or []:
                i = self.hero_index_.get(hero)
                add(None if i is None else self.pick_offset_ + i, -1.0)

            if self.use_bans:
                for hero in blue_bans[row] or []:
                    i = self.hero_index_.get(hero)
                    add(None if i is None else self.ban_offset_ + i, 1.0)
                for hero in red_bans[row] or []:
                    i = self.hero_index_.get(hero)
                    add(None if i is None else self.ban_offset_ + i, -1.0)

            if self.use_teams:
                i = self.team_index_.get(blue_team[row])
                add(None if i is None else self.team_offset_ + i, 1.0)
                i = self.team_index_.get(red_team[row])
                add(None if i is None else self.team_offset_ + i, -1.0)

        matrix = sparse.csr_matrix(
            (vals, (rows, cols)), shape=(len(frame), self.n_features_), dtype=np.float64
        )
        # Duplicate entries (a hero picked and banned) are summed by csr_matrix,
        # which is the intended behaviour for a signed indicator.
        matrix.sum_duplicates()
        return matrix

    def _weights(self, frame: pd.DataFrame) -> np.ndarray:
        if not self.recency_half_life_days:
            return np.ones(len(frame))
        dates = pd.to_datetime(frame["date"], errors="coerce")
        newest = dates.max()
        age = (newest - dates).dt.total_seconds() / 86400.0
        age = age.fillna(age.max() if len(age) else 0.0)
        return np.power(0.5, age.to_numpy() / self.recency_half_life_days)

    # ------------------------------------------------------------- fitting

    def fit(self, frame: pd.DataFrame) -> "LogisticRatingModel":
        self._index(frame)
        X = self._design(frame)
        y = (frame["winner_side"] == "blue").astype(int).to_numpy()
        w = self._weights(frame)

        self.model_ = LogisticRegression(
            C=self.C, max_iter=2000, solver="lbfgs", fit_intercept=True,
        )
        self.model_.fit(X, y, sample_weight=w)
        logger.info(
            "fitted logistic model: %d games, %d heroes, %d teams, C=%.4g",
            len(frame), self.n_heroes_, self.n_teams_, self.C,
        )
        return self

    # ------------------------------------------------------------ inference

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        return self.model_.predict_proba(self._design(frame))[:, 1]

    def predict_partial(self, frame: pd.DataFrame, n_blue: int, n_red: int) -> np.ndarray:
        truncated = frame.copy()
        truncated["blue_picks"] = [(p or [])[:n_blue] for p in frame["blue_picks"]]
        truncated["red_picks"] = [(p or [])[:n_red] for p in frame["red_picks"]]
        return self.predict_proba(truncated)

    # ------------------------------------------------------------ reporting

    def coefficients(self) -> pd.DataFrame:
        """Every term as a named contribution, in Elo-style points."""
        coef = self.model_.coef_[0]
        points = coef * (SCALE / np.log(10.0))
        rows: List[Dict] = []
        for hero, i in self.hero_index_.items():
            rows.append({"kind": "hero", "name": hero, "points": points[self.pick_offset_ + i]})
            if self.use_bans:
                rows.append({"kind": "ban", "name": hero, "points": points[self.ban_offset_ + i]})
        for team, i in self.team_index_.items():
            rows.append({"kind": "team", "name": team, "points": points[self.team_offset_ + i]})
        return pd.DataFrame(rows).sort_values("points", ascending=False)
