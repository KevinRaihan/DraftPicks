"""
Descriptive meta statistics per patch window.

This is the layer the draft assistant can honestly stand on. It is counting,
not modelling: how often a hero is picked, banned, and won with, over a window
of patches. No model fit, no interaction terms, nothing that failed evaluation
in the rating engine.

The counting is worth doing because the meta moves violently. Hero presence
(picked or banned) swings 60-70 points inside a year: Mathilda went from 91%
presence in 2024H1 to 25% in mid-2025, Minotaur 77% to 6%. A statistic pooled
over the whole corpus describes no patch that was ever played.

Every figure carries its sample size and a Wilson interval, and the callers
are expected to show both. A synergy of "+1.2% (n=3)" and one of "-4.1%
(n=340)" must not render identically.
"""

import logging
import math
import sqlite3
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from pipeline.config import BACKEND_DATA_DIR
from pipeline.corpus import load_games

logger = logging.getLogger(__name__)

DB_PATH = BACKEND_DATA_DIR / "mlbb.db"

# Below this many observations a rate is reported but flagged: it is shown with
# its interval and must not be presented as a finding. Chosen so that the
# Wilson half-width on a rate near 0.5 is under about 10 points.
MIN_RELIABLE = 30


def wilson_interval(successes: int, total: int, z: float = 1.96) -> Tuple[float, float]:
    """
    Wilson score interval for a binomial proportion.

    Preferred over the normal approximation because it stays inside [0, 1] and
    behaves at the small counts that dominate here - a hero with 4 games and a
    normal interval would be quoted a win rate range running past 100%.
    """
    if total <= 0:
        return (0.0, 1.0)
    phat = successes / total
    denominator = 1 + z * z / total
    centre = (phat + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(phat * (1 - phat) / total + z * z / (4 * total * total)) / denominator
    return (max(0.0, centre - margin), min(1.0, centre + margin))


@dataclass
class HeroMeta:
    """One hero's standing in one window."""

    hero: str
    games: int              # games in the window (denominator for rates)
    picks: int
    bans: int
    first_bans: int         # banned in the opening ban phase
    wins: int               # wins among games where the hero was picked
    pick_rate: float
    ban_rate: float
    presence: float         # picked or banned
    win_rate: Optional[float]
    win_low: Optional[float]
    win_high: Optional[float]
    reliable: bool          # enough picks for the win rate to mean anything

    def as_dict(self) -> Dict:
        return asdict(self)


_TIMELINE_CACHE: Dict[str, pd.DataFrame] = {}


def patch_timeline(db_path: Path = DB_PATH) -> pd.DataFrame:
    """
    Dated patches, oldest first, with the games recorded on each.

    Counted with a grouped join rather than a per-patch subquery: the
    correlated form re-scans the game table 113 times and takes over a minute,
    which is long enough that callers start avoiding the function.
    """
    key = str(db_path)
    if key in _TIMELINE_CACHE:
        return _TIMELINE_CACHE[key]

    if not Path(db_path).exists():
        raise FileNotFoundError(f"Corpus database not found: {db_path}")
    conn = sqlite3.connect(str(db_path))
    try:
        frame = pd.read_sql_query(
            "SELECT p.version, p.release, p.previous, p.next,"
            " COALESCE(c.games, 0) AS games"
            " FROM patch p"
            " LEFT JOIN (SELECT patch, COUNT(*) AS games FROM game"
            "            WHERE usable = 1 AND patch IS NOT NULL GROUP BY patch) c"
            "   ON c.patch = p.version"
            " WHERE p.release IS NOT NULL ORDER BY p.release",
            conn,
        )
    finally:
        conn.close()

    _TIMELINE_CACHE[key] = frame
    return frame


def hero_changes(db_path: Path = DB_PATH) -> pd.DataFrame:
    """Every recorded balance change, joined to its patch's release date."""
    if not Path(db_path).exists():
        raise FileNotFoundError(f"Corpus database not found: {db_path}")
    conn = sqlite3.connect(str(db_path))
    try:
        return pd.read_sql_query(
            "SELECT c.patch, c.hero, c.kind, c.note, p.release"
            " FROM hero_change c JOIN patch p ON p.version = c.patch"
            " WHERE p.release IS NOT NULL ORDER BY p.release",
            conn,
        )
    finally:
        conn.close()


def recent_patches(n: int, db_path: Path = DB_PATH, min_games: int = 1) -> List[str]:
    """
    The most recent n patches that actually have games recorded.

    Patches with no games are skipped rather than counted: asking for "the last
    5 patches" and getting three empty ones plus two real ones would quietly
    halve the window.
    """
    timeline = patch_timeline(db_path)
    played = timeline[timeline["games"] >= min_games]
    return played["version"].tail(n).tolist()


_CORPUS_CACHE: Dict[Tuple[str, Optional[int]], pd.DataFrame] = {}


def corpus(max_tier: Optional[int] = 3, db_path: Path = DB_PATH) -> pd.DataFrame:
    """
    The usable corpus, loaded once per process.

    Windowing is a filter over the same games, and callers slice many windows
    in a row (per patch, per stage, before/after). Reloading and re-deriving
    sides for 34k games each time turns a report into a coffee break.
    """
    key = (str(db_path), max_tier)
    if key not in _CORPUS_CACHE:
        _CORPUS_CACHE[key] = load_games(db_path=db_path, max_tier=max_tier)
    return _CORPUS_CACHE[key]


def window_games(
    patches: Optional[List[str]] = None,
    since: Optional[str] = None,
    until: Optional[str] = None,
    max_tier: Optional[int] = 3,
    db_path: Path = DB_PATH,
) -> pd.DataFrame:
    """Games in a window, named either by patch list or by date bounds."""
    frame = corpus(max_tier=max_tier, db_path=db_path)
    if patches is not None:
        frame = frame[frame["patch"].isin(patches)]
    if since is not None:
        frame = frame[frame["date"] >= since]
    if until is not None:
        frame = frame[frame["date"] < until]
    return frame


def _first_ban_slots(bans: List[str], phase_one_bans: int = 3) -> List[str]:
    """
    Bans from the opening ban phase.

    In the 10-ban tournament format each team bans three heroes before the
    first pick and two more later. The opening bans are the strongest
    statement about what a team fears, so they are counted separately.
    """
    return bans[:phase_one_bans]


def hero_meta(games: pd.DataFrame, min_reliable: int = MIN_RELIABLE) -> List[HeroMeta]:
    """
    Per-hero counts and rates over a set of games.

    Rates are per game, not per team-slot: a hero picked by either team in a
    game counts once, so pick_rate is "share of games this hero appeared in"
    and presence is directly comparable to how the community quotes it.
    """
    total = len(games)
    if total == 0:
        return []

    picks: Dict[str, int] = {}
    bans: Dict[str, int] = {}
    first_bans: Dict[str, int] = {}
    wins: Dict[str, int] = {}
    present: Dict[str, int] = {}

    for row in games.itertuples(index=False):
        winner = row.winner_team
        seen_pick = set()
        for team_index, picked in ((1, row.team1_picks), (2, row.team2_picks)):
            for hero in set(picked):
                seen_pick.add(hero)
                picks[hero] = picks.get(hero, 0) + 1
                if winner == team_index:
                    wins[hero] = wins.get(hero, 0) + 1

        seen_ban = set()
        for banned in (row.team1_bans, row.team2_bans):
            for hero in set(banned):
                seen_ban.add(hero)
                bans[hero] = bans.get(hero, 0) + 1
            for hero in set(_first_ban_slots(banned)):
                first_bans[hero] = first_bans.get(hero, 0) + 1

        for hero in seen_pick | seen_ban:
            present[hero] = present.get(hero, 0) + 1

    out: List[HeroMeta] = []
    for hero in sorted(set(picks) | set(bans)):
        picked = picks.get(hero, 0)
        won = wins.get(hero, 0)
        if picked > 0:
            rate = won / picked
            low, high = wilson_interval(won, picked)
        else:
            rate = low = high = None
        out.append(HeroMeta(
            hero=hero,
            games=total,
            picks=picked,
            bans=bans.get(hero, 0),
            first_bans=first_bans.get(hero, 0),
            wins=won,
            pick_rate=picked / total,
            ban_rate=bans.get(hero, 0) / total,
            presence=present.get(hero, 0) / total,
            win_rate=rate,
            win_low=low,
            win_high=high,
            reliable=picked >= min_reliable,
        ))

    out.sort(key=lambda h: -h.presence)
    return out


# A book needs a book's worth of evidence. Below this many games in the window
# there is no opening book, and the interface says so rather than ranking six
# bans off a handful of matches.
MIN_BOOK_GAMES = 100


def book_move(games: pd.DataFrame, min_games: int = MIN_BOOK_GAMES) -> Dict:
    """
    The opening book: what professionals actually ban before the first pick.

    The first six bans of a tournament draft are close to settled knowledge in
    any given patch - Marcel was banned in the opening phase of 81% of games
    over the last three patches - and that is a fact about the metagame rather
    than an opinion the model can improve on. It is also a fact the model
    cannot express: `ban_delta_` adds the same constant to every candidate, so
    it can never reorder them, and ranking opening bans by hero rating produces
    the same list every game regardless of patch.

    Ranked on **opening** bans specifically, not all bans. The later ban phase
    answers what has already been picked; the opening phase is the book, and
    mixing them would blur the one being asked for.

    Returns an explicit `available` flag rather than a short list, so a thin
    window renders as "no book" instead of six heroes drawn from nothing.
    """
    total = len(games)
    rows = hero_meta(games)
    if total < min_games or not rows:
        return {
            "available": False,
            "games": total,
            "min_games": min_games,
            "heroes": [],
        }

    book = [
        {
            "hero": row.hero,
            "first_bans": row.first_bans,
            "first_ban_rate": row.first_bans / total,
            "ban_rate": row.ban_rate,
            "pick_rate": row.pick_rate,
            "presence": row.presence,
        }
        for row in rows
        if row.first_bans > 0
    ]
    book.sort(key=lambda entry: -entry["first_ban_rate"])
    for rank, entry in enumerate(book, start=1):
        entry["rank"] = rank
    return {
        "available": True,
        "games": total,
        "min_games": min_games,
        "heroes": book,
    }


def ban_signals(
    games: pd.DataFrame,
    min_games: int = MIN_BOOK_GAMES,
    min_ban_games: int = 25,
    min_co: int = 8,
    min_lift: float = 1.30,
    min_diff_pp: float = 4.0,
    top_k: int = 3,
) -> Dict:
    """
    Within-patch opening-ban signaling: P(team picks Y | team banned X in ban_1)
    compared against that patch's expected pick rate for Y.

    Controlling strictly within each patch ensures patch popularity never
    masquerades as a ban tell. Returns an honest `available: False` on thin
    windows.
    """
    total = len(games)
    if total < min_games or "patch" not in games:
        return {"available": False, "games": total, "by_ban": {}}

    obs: Dict[Tuple[str, str], int] = {}
    exp: Dict[Tuple[str, str], float] = {}
    ban_n: Dict[str, int] = {}

    for _, group in games.groupby("patch"):
        team_games = len(group) * 2
        if team_games < 40:
            continue
        p_picks: Dict[str, int] = {}
        p_bans: Dict[str, int] = {}
        p_co: Dict[Tuple[str, str], int] = {}
        for row in group.itertuples(index=False):
            for own_bans, own_picks in (
                (_first_ban_slots(row.team1_bans), row.team1_picks),
                (_first_ban_slots(row.team2_bans), row.team2_picks),
            ):
                picks_set = set(own_picks)
                bans_set = set(own_bans)
                for p in picks_set:
                    p_picks[p] = p_picks.get(p, 0) + 1
                for b in bans_set:
                    p_bans[b] = p_bans.get(b, 0) + 1
                    for p in picks_set:
                        key = (b, p)
                        p_co[key] = p_co.get(key, 0) + 1
        for b, bn in p_bans.items():
            ban_n[b] = ban_n.get(b, 0) + bn
            for p, pn in p_picks.items():
                key = (b, p)
                if key in p_co:
                    obs[key] = obs.get(key, 0) + p_co[key]
                exp[key] = exp.get(key, 0.0) + bn * (pn / team_games)

    grouped: Dict[str, List[Dict]] = {}
    for (b, p), co in obs.items():
        if b == p:
            continue
        bn = ban_n.get(b, 0)
        if bn < min_ban_games or co < min_co:
            continue
        expected = exp.get((b, p), 0.0)
        if expected < 3.0:
            continue
        lift = co / expected
        rate = co / bn
        baseline = expected / bn
        diff_pp = (rate - baseline) * 100.0
        if lift < min_lift or diff_pp < min_diff_pp:
            continue
        grouped.setdefault(b, []).append({
            "hero": p,
            "lift": round(lift, 2),
            "rate": round(rate, 4),
            "baseline": round(baseline, 4),
            "diff_pp": round(diff_pp, 1),
            "count": int(co),
            "ban_games": int(bn),
        })

    by_ban = {
        b: sorted(rows, key=lambda r: (-r["diff_pp"], -r["lift"]))[:top_k]
        for b, rows in grouped.items()
    }
    return {"available": bool(by_ban), "games": total, "by_ban": by_ban}


def signaled_threats(
    opp_bans: List[str],
    available: set,
    signals_payload: Dict,
    limit: int = 6,
) -> List[Dict]:
    """
    Heroes still available that the opponent's locked ban_1 bans historically
    telegraph they want to pick. Deduplicated by strongest lift-adjusted shift.
    """
    if not opp_bans or not signals_payload.get("available"):
        return []
    by_ban = signals_payload.get("by_ban") or {}
    best_by_hero: Dict[str, Dict] = {}
    for ban_hero in opp_bans:
        for row in by_ban.get(ban_hero, ()):
            target = row["hero"]
            if target not in available:
                continue
            cand = {**row, "signaled_by": ban_hero}
            prev = best_by_hero.get(target)
            if prev is None or cand["diff_pp"] > prev["diff_pp"]:
                best_by_hero[target] = cand
    ranked = sorted(best_by_hero.values(), key=lambda r: (-r["diff_pp"], -r["lift"]))
    return ranked[:limit]


def role_pick_rates(games: pd.DataFrame) -> Dict[str, Dict[str, float]]:
    """
    {role: {hero: share of that role's picks}} over a window.

    Ranking picks by *global* pick rate does not work - it degenerates to
    "suggest the most popular hero" and agrees with professionals worse than
    the model does. Conditioned on the role being filled it agrees five times
    better. See docs/04-ml/Pick-Ranking-Negative.md for both measurements.

    The console cannot infer which role the next pick is for, so it does not
    try: the suggestions are grouped by open role and the drafter supplies the
    conditioning by reading the group they care about.

    Corpus pick lists are ordered by role slot - positions run exp / jungle /
    mid / gold / roam at 70-78% each - which is what makes this readable, and
    also why it is evidence rather than proof.
    """
    from pipeline.corpus import ROLE_SLOTS

    counts: Dict[str, Dict[str, int]] = {slot: {} for slot in ROLE_SLOTS}
    totals: Dict[str, int] = {slot: 0 for slot in ROLE_SLOTS}

    for column in ("team1_picks", "team2_picks"):
        if column not in games:
            continue
        for picks in games[column]:
            picks = list(picks or [])
            if len(picks) != len(ROLE_SLOTS):
                continue
            for index, hero in enumerate(picks):
                slot = ROLE_SLOTS[index]
                counts[slot][hero] = counts[slot].get(hero, 0) + 1
                totals[slot] += 1

    return {
        slot: {
            hero: n / totals[slot]
            for hero, n in sorted(heroes.items(), key=lambda kv: -kv[1])
        }
        for slot, heroes in counts.items()
        if totals[slot]
    }


def threat_table(
    games: pd.DataFrame, min_reliable: int = MIN_RELIABLE
) -> Dict[str, Dict]:
    """
    {hero: how much the field wants this hero, in this patch window}.

    Ranked on **presence** — the share of games a hero was picked or banned in.
    Presence is a count, so it carries none of the outcome variance that makes
    win rates fragile at these sample sizes, and it is the revealed preference
    of every coach in the window: a hero present in 80% of games is one both
    teams are organising around, whatever its win rate says.

    Win rate travels alongside with its interval, and is marked unreliable
    below `min_reliable` picks rather than being quietly folded into the
    ranking. A composite of presence and win rate would need a weight nobody
    can defend, and would hide which of the two moved a hero.
    """
    return {
        row.hero: {
            "hero": row.hero,
            "presence": row.presence,
            "pick_rate": row.pick_rate,
            "ban_rate": row.ban_rate,
            "picks": row.picks,
            "win_rate": row.win_rate,
            "win_low": row.win_low,
            "win_high": row.win_high,
            "reliable": row.reliable,
        }
        for row in hero_meta(games, min_reliable=min_reliable)
    }


def meta_shift(
    before: pd.DataFrame, after: pd.DataFrame, min_presence: float = 0.05
) -> pd.DataFrame:
    """
    Presence change between two windows, biggest risers and fallers.

    Used to answer "what changed" without a model: a hero whose presence moved
    40 points has been reassessed by every professional coach in the game, and
    that is more actionable than any win-rate delta we can measure.
    """
    a = {h.hero: h for h in hero_meta(before)}
    b = {h.hero: h for h in hero_meta(after)}
    rows = []
    for hero in set(a) | set(b):
        pa = a[hero].presence if hero in a else 0.0
        pb = b[hero].presence if hero in b else 0.0
        if max(pa, pb) < min_presence:
            continue
        rows.append({
            "hero": hero,
            "presence_before": pa,
            "presence_after": pb,
            "delta": pb - pa,
            "picks_before": a[hero].picks if hero in a else 0,
            "picks_after": b[hero].picks if hero in b else 0,
        })
    frame = pd.DataFrame(rows).sort_values("delta", ascending=False)
    return frame.reset_index(drop=True)
