"""
Are the hand-written hero attributes worth keeping?

    python -m pipeline.experiments.hero_attributes

`hero.archetypes`, `hero.mobility_tier` and `hero.damage_type_*` were written
by hand because no reliable public source exists. That makes their value an
empirical question, not a matter of trust, and three questions answer it:

  1. Do the labels predict something they never saw? The tempo split (win rate
     in short versus long games) was computed from match outcomes alone. If
     'sustain' and 'tank' heroes systematically scale up and 'burst' and
     'assassin' scale down, the labels encode something real about the game.

  2. Do composition features add predictive value on top of hero ratings?
     Fitting a logistic on [engine rating, composition] and asking whether
     composition earns a coefficient answers it directly.

  3. Can archetype pairs pool synergy that hero pairs cannot estimate? The
     median duo in a patch window has five games, which is why the pairwise
     terms are shrunk almost to nothing. There are 36 archetype pairs against
     4,158 hero pairs, so the same evidence spread over far fewer cells.
"""

import argparse
import logging
import sqlite3
from collections import defaultdict
from itertools import combinations
from typing import Dict, List

import numpy as np
import pandas as pd

from pipeline.config import BACKEND_DATA_DIR
from pipeline.corpus import load_games, rolling_origin_splits
from pipeline.rating import evaluate as ev
from pipeline.rating.engine import RatingConfig, RatingEngine
from pipeline.corpus import hero_change_ordinals

logger = logging.getLogger(__name__)
DB = BACKEND_DATA_DIR / "mlbb.db"

ARCHETYPES = ["burst", "cc", "dps", "sustain", "poke", "tank", "assassin", "support"]


def attributes() -> pd.DataFrame:
    conn = sqlite3.connect(str(DB))
    try:
        frame = pd.read_sql_query(
            "SELECT name, primary_role, hero_class, damage_type_magic,"
            " damage_type_physical, archetypes, mobility_tier FROM hero", conn
        )
    finally:
        conn.close()
    frame["tags"] = frame["archetypes"].fillna("").apply(
        lambda raw: {t.strip() for t in raw.split(",") if t.strip()}
    )
    return frame.set_index("name")


# --------------------------------------------------------------- question 1

def labels_vs_tempo(attrs: pd.DataFrame, tempo: Dict) -> pd.DataFrame:
    """
    Do the tags predict scaling, which they were written without seeing?

    Reported as a mean and a standard error over the heroes carrying each tag,
    so a tag on six heroes cannot be read like a tag on forty.
    """
    reliable = [row for row in tempo["heroes"] if row["reliable"]]
    scaling = {row["hero"]: row["scaling"] for row in reliable}

    rows = []
    for tag in ARCHETYPES:
        values = [
            scaling[hero] for hero in scaling
            if hero in attrs.index and tag in attrs.loc[hero, "tags"]
        ]
        if len(values) < 4:
            continue
        values = np.array(values)
        rows.append({
            "tag": tag,
            "heroes": len(values),
            "mean_scaling": values.mean(),
            "stderr": values.std(ddof=1) / np.sqrt(len(values)),
        })

    overall = np.array(list(scaling.values()))
    frame = pd.DataFrame(rows).sort_values("mean_scaling")
    frame["vs_all"] = frame["mean_scaling"] - overall.mean()
    # A tag whose mean sits more than two standard errors from the corpus mean
    # is saying something the data agrees with.
    frame["z"] = frame["vs_all"] / frame["stderr"]
    return frame


# --------------------------------------------------------------- question 2

def composition_features(picks: List[str], attrs: pd.DataFrame) -> np.ndarray:
    """Counts and mixes a draft determines, from the hand-written labels."""
    tags = defaultdict(int)
    magic, known, mobility = [], 0, []
    for hero in picks or []:
        if hero not in attrs.index:
            continue
        known += 1
        row = attrs.loc[hero]
        for tag in row["tags"]:
            tags[tag] += 1
        if row["damage_type_magic"] is not None and not pd.isna(row["damage_type_magic"]):
            magic.append(float(row["damage_type_magic"]))
        mobility.append({"low": 0.0, "medium": 0.5, "high": 1.0}.get(row["mobility_tier"], 0.5))

    counts = [tags[tag] for tag in ARCHETYPES]
    mean_magic = float(np.mean(magic)) if magic else 0.5
    # Balance, not level: an all-physical lineup is counterable by armour.
    magic_spread = float(np.std(magic)) if len(magic) > 1 else 0.0
    return np.array(counts + [mean_magic, magic_spread,
                              float(np.mean(mobility)) if mobility else 0.5,
                              float(known)])


def build_matrix(frame: pd.DataFrame, engine: RatingEngine, attrs: pd.DataFrame):
    ratings, composition = [], []
    for row in frame.itertuples(index=False):
        ratings.append(engine.rating(row.blue_picks, row.red_picks,
                                     row.blue_bans, row.red_bans))
        blue = composition_features(row.blue_picks, attrs)
        red = composition_features(row.red_picks, attrs)
        composition.append(blue - red)
    return np.array(ratings).reshape(-1, 1), np.array(composition)


def composition_adds_value(folds, attrs, changes, config) -> pd.DataFrame:
    from sklearn.linear_model import LogisticRegression

    rows = []
    rating_only, with_composition, truth = [], [], []

    for train, val, test in folds:
        engine = RatingEngine(config)
        engine.changes_ = changes
        engine.fit(train)

        xr_tr, xc_tr = build_matrix(pd.concat([train, val]), engine, attrs)
        xr_te, xc_te = build_matrix(test, engine, attrs)
        y_tr = ev.labels(pd.concat([train, val]))

        base = LogisticRegression(max_iter=2000).fit(xr_tr, y_tr)
        rating_only.append(base.predict_proba(xr_te)[:, 1])

        both = LogisticRegression(max_iter=2000).fit(
            np.hstack([xr_tr, xc_tr]), y_tr
        )
        with_composition.append(both.predict_proba(np.hstack([xr_te, xc_te]))[:, 1])
        truth.append(ev.labels(test))

    y = np.concatenate(truth)
    rows.append(ev.evaluate("rating only", y, np.concatenate(rating_only), 0.5))
    rows.append(ev.evaluate("+ composition", y, np.concatenate(with_composition), 0.5))
    return pd.DataFrame(rows)


# --------------------------------------------------------------- question 3

def archetype_pair_signal(frame: pd.DataFrame, attrs: pd.DataFrame) -> pd.DataFrame:
    """
    Win rate by archetype pair, over every duo in the corpus.

    The question is whether these cells separate at all. If every pairing sits
    within noise of 50%, pooling synergy by archetype buys nothing that
    pooling to zero does not.
    """
    wins = defaultdict(int)
    games = defaultdict(int)

    for row in frame.itertuples(index=False):
        for team_index, picks in ((1, row.team1_picks), (2, row.team2_picks)):
            won = row.winner_team == team_index
            tags_per_hero = [
                attrs.loc[hero, "tags"] if hero in attrs.index else set()
                for hero in (picks or [])
            ]
            seen = set()
            for a, b in combinations(range(len(tags_per_hero)), 2):
                for ta in tags_per_hero[a]:
                    for tb in tags_per_hero[b]:
                        key = tuple(sorted((ta, tb)))
                        if key in seen:
                            continue
                        seen.add(key)
                        games[key] += 1
                        wins[key] += won

    rows = []
    for key, n in games.items():
        if n < 200:
            continue
        rate = wins[key] / n
        stderr = np.sqrt(rate * (1 - rate) / n)
        rows.append({"pair": " + ".join(key), "n": n, "win_rate": rate,
                     "stderr": stderr, "z": (rate - 0.5) / stderr})
    return pd.DataFrame(rows).sort_values("z")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--patches", type=int, default=8)
    ap.parse_args()

    logging.basicConfig(level=logging.ERROR)

    from pipeline.meta import recent_patches, window_games
    from pipeline.tempo import tempo_table

    attrs = attributes()
    print("=" * 76)
    print("DO THE HAND-WRITTEN HERO ATTRIBUTES CARRY SIGNAL?")
    print("=" * 76)

    versions = recent_patches(8, min_games=20)
    window = window_games(patches=versions)
    tempo = tempo_table(window)

    print("\n1. Do the tags predict game-length scaling they never saw?")
    print("   (positive scaling = the hero does better the longer the game runs)\n")
    table = labels_vs_tempo(attrs, tempo)
    print(table.to_string(index=False, float_format=lambda v: f"{v:+.4f}"))

    print("\n\n2. Archetype pairs: do the cells separate? (all games, n >= 200)\n")
    everything = load_games(max_tier=3)
    pairs = archetype_pair_signal(everything, attrs)
    print(pairs.head(6).to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    print("   ...")
    print(pairs.tail(6).to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    print(f"\n   {len(pairs)} pairs with >= 200 games; "
          f"{int((pairs['z'].abs() > 2).sum())} more than 2 standard errors from even")

    print("\n\n3. Does composition add value on top of hero ratings?\n")
    sided = load_games(require_side=True, max_tier=3)
    folds = rolling_origin_splits(sided)
    config = RatingConfig(
        hero_prior=400.0, duo_prior=1500.0, matchup_prior=1500.0, ban_prior=200.0,
        recency_half_life_days=None, recency_half_life_patches=40.0, change_decay=0.7,
        hero_recency_half_life_days=0, hero_recency_half_life_patches=20.0,
        hero_change_decay=1.0,
    )
    scores = composition_adds_value(folds, attrs, hero_change_ordinals(), config)
    print(scores.to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    delta = scores.iloc[0]["log_loss"] - scores.iloc[1]["log_loss"]
    print(f"\n   composition contributes {delta:+.4f} nats")


if __name__ == "__main__":
    main()
