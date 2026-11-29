"""
Baselines the rating engine must beat.

Stated as models rather than numbers so they are evaluated on exactly the same
split, with the same metrics, as anything they are compared against. A baseline
quoted from memory is how the v1.x "84% accuracy" survived for eight months.
"""

import numpy as np
import pandas as pd

from pipeline.rating.elo import rating_to_winrate, winrate_to_rating


class SideOnlyBaseline:
    """
    Always predict the more common side. Ignores the draft entirely.

    A model that cannot beat this has learned nothing at all.
    """

    name = "side_only"

    def fit(self, frame: pd.DataFrame) -> "SideOnlyBaseline":
        counts = frame["winner_side"].value_counts()
        blue = int(counts.get("blue", 0))
        total = blue + int(counts.get("red", 0))
        self.blue_rate_ = blue / total if total else 0.5
        return self

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        return np.full(len(frame), self.blue_rate_, dtype=float)


class SoloRatingBaseline:
    """
    Sum of individual hero ratings, with no interaction terms.

    The more demanding baseline. Beating side-only only shows the model knows
    some heroes are stronger than others. Beating this one is what shows it has
    learned something about *drafting* - synergy, counters, denial - rather than
    just hero strength.
    """

    name = "solo_rating"

    def __init__(self, prior_games: float = 100.0):
        self.prior_games = prior_games

    def fit(self, frame: pd.DataFrame) -> "SoloRatingBaseline":
        wins: dict = {}
        games: dict = {}
        for blue, red, winner in zip(
            frame["blue_picks"], frame["red_picks"], frame["winner_side"]
        ):
            for hero in blue or []:
                games[hero] = games.get(hero, 0) + 1
                wins[hero] = wins.get(hero, 0) + (1 if winner == "blue" else 0)
            for hero in red or []:
                games[hero] = games.get(hero, 0) + 1
                wins[hero] = wins.get(hero, 0) + (1 if winner == "red" else 0)

        # Shrink toward 50%: a hero seen five times must not read as elite.
        self.rating_ = {
            hero: float(winrate_to_rating(
                (wins[hero] + self.prior_games * 0.5) / (n + self.prior_games)
            ))
            for hero, n in games.items()
        }
        self.side_ = float(winrate_to_rating(
            (frame["winner_side"] == "blue").mean()
        ))
        return self

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        out = np.empty(len(frame), dtype=float)
        for i, (blue, red) in enumerate(zip(frame["blue_picks"], frame["red_picks"])):
            total = self.side_
            total += sum(self.rating_.get(h, 0.0) for h in blue or [])
            total -= sum(self.rating_.get(h, 0.0) for h in red or [])
            out[i] = rating_to_winrate(total)
        return out
