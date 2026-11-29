"""
Hero strength conditioned on how long the game ran.

The one honest route to the "early game / late game potential" bars that
broadcast graphics show. Those numbers are almost certainly a vendor lookup
table - they appear on screen the instant a draft ends, sit on a clean 0-10
scale, and no public feed carries the telemetry they would otherwise need.
We cannot reproduce them, and should not pretend to.

What we can measure is different and defensible: 99.5% of usable games record
their duration, so a hero's win rate in short games versus long games is
directly observable over 34,199 games. A hero that wins early and fades has a
real, visible signature in that split.

Short and long are defined by corpus quartiles rather than fixed minute
marks, because professional game length drifts with the patch - the median is
about 15 minutes now and was not always.
"""

import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from pipeline.config import BACKEND_DATA_DIR
from pipeline.meta import MIN_RELIABLE, wilson_interval

logger = logging.getLogger(__name__)

DB_PATH = BACKEND_DATA_DIR / "mlbb.db"

# Quartile bounds. The middle half of games is deliberately ignored: the
# question is whether a hero is better at the extremes, and including the
# middle in both buckets would wash the contrast out.
SHORT_QUANTILE = 0.25
LONG_QUANTILE = 0.75


@dataclass
class Tempo:
    """One hero's record in short and in long games."""

    hero: str
    short_n: int
    short_wins: int
    short_rate: Optional[float]
    short_low: Optional[float]
    short_high: Optional[float]
    long_n: int
    long_wins: int
    long_rate: Optional[float]
    long_low: Optional[float]
    long_high: Optional[float]
    # Positive means the hero does better the longer the game runs.
    scaling: Optional[float]
    reliable: bool

    def as_dict(self) -> Dict:
        return asdict(self)


def tempo_table(
    games: pd.DataFrame,
    min_reliable: int = MIN_RELIABLE,
) -> Dict:
    """
    Per-hero win rate in short and long games, with intervals.

    Games with no recorded duration are dropped rather than assigned to a
    bucket. Both buckets carry their own sample size, because a hero can be
    common early in the corpus and rare later, and a scaling figure computed
    from four long games would otherwise look like the others.
    """
    frame = games[games["duration_seconds"].notna()].copy()
    if frame.empty:
        return {"heroes": [], "short_max": None, "long_min": None, "games": 0}

    short_max = float(frame["duration_seconds"].quantile(SHORT_QUANTILE))
    long_min = float(frame["duration_seconds"].quantile(LONG_QUANTILE))

    short = frame[frame["duration_seconds"] <= short_max]
    long_games = frame[frame["duration_seconds"] >= long_min]

    def tally(subset: pd.DataFrame) -> Dict[str, List[int]]:
        counts: Dict[str, List[int]] = {}
        for row in subset.itertuples(index=False):
            for team_index, picks in ((1, row.team1_picks), (2, row.team2_picks)):
                won = row.winner_team == team_index
                for hero in set(picks or []):
                    entry = counts.setdefault(hero, [0, 0])
                    entry[0] += 1
                    entry[1] += won
        return counts

    short_counts = tally(short)
    long_counts = tally(long_games)

    rows: List[Tempo] = []
    for hero in sorted(set(short_counts) | set(long_counts)):
        sn, sw = short_counts.get(hero, (0, 0))
        ln, lw = long_counts.get(hero, (0, 0))

        short_rate = sw / sn if sn else None
        long_rate = lw / ln if ln else None
        s_low, s_high = wilson_interval(sw, sn) if sn else (None, None)
        l_low, l_high = wilson_interval(lw, ln) if ln else (None, None)

        rows.append(Tempo(
            hero=hero,
            short_n=sn, short_wins=sw, short_rate=short_rate,
            short_low=s_low, short_high=s_high,
            long_n=ln, long_wins=lw, long_rate=long_rate,
            long_low=l_low, long_high=l_high,
            scaling=(long_rate - short_rate) if (sn and ln) else None,
            # Both buckets must clear the bar; a confident short-game figure
            # beside a four-game long-game figure is not a scaling result.
            reliable=sn >= min_reliable and ln >= min_reliable,
        ))

    return {
        "heroes": [row.as_dict() for row in rows],
        "short_max": short_max,
        "long_min": long_min,
        "games": len(frame),
        "short_games": len(short),
        "long_games": len(long_games),
    }


def lineup_tempo(tempo: Dict, heroes: List[str]) -> Dict:
    """
    A drafted side's early and late standing: the mean over its picks.

    Reported with the number of picks that actually carried a reliable figure,
    so a lineup averaged from two heroes cannot be read as one averaged from
    five.
    """
    index = {row["hero"]: row for row in tempo["heroes"]}
    short, long_, counted = [], [], 0

    for hero in heroes:
        row = index.get(hero)
        if not row or not row["reliable"]:
            continue
        short.append(row["short_rate"])
        long_.append(row["long_rate"])
        counted += 1

    if counted == 0:
        return {"short": None, "long": None, "covered": 0, "of": len(heroes)}

    return {
        "short": sum(short) / counted,
        "long": sum(long_) / counted,
        "covered": counted,
        "of": len(heroes),
    }
