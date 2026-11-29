"""
Training corpus access.

Single entry point for "which games may a model learn from". Centralised
because the answer is not obvious and got silently wrong in v1.x: the old
pipeline read every row of the `match` table, including games whose sides were
inverted and games from a different regional format.

Anything that trains, evaluates or computes statistics goes through here.
"""

import json
import logging
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from pipeline.config import BACKEND_DATA_DIR

logger = logging.getLogger(__name__)

DB_PATH = BACKEND_DATA_DIR / "mlbb.db"


def load_games(
    db_path: Path = DB_PATH,
    usable_only: bool = True,
    require_side: bool = False,
    max_tier: Optional[int] = None,
    since: Optional[str] = None,
) -> pd.DataFrame:
    """
    Games as a DataFrame, picks and bans decoded to lists.

    usable_only keeps the definition in one place (see sources/store.is_usable):
    known winner, five picks a side, 10-ban tournament format, no recorded
    issues.

    require_side additionally demands that the page recorded which team played
    blue. About 40% of games do not, and their drafts remain valid evidence for
    hero strength, synergy and counters - only a side term needs the side. Ask
    for it when fitting that term, and leave it off otherwise so the corpus is
    not needlessly halved. Games are stored team-relative for exactly this
    reason; blue/red columns below are derived, and are NaN when unknown.

    max_tier optionally restricts to stronger competition — 1 is S-Tier, 2
    A-Tier, rising numbers for lower tiers. Left open by default: low-tier games
    are a different meta but still evidence, and the decision belongs to the
    model rather than to data loading.
    """
    if not Path(db_path).exists():
        raise FileNotFoundError(f"Corpus database not found: {db_path}")
    conn = sqlite3.connect(str(db_path))
    try:
        clauses, params = [], []
        if usable_only:
            clauses.append("usable = 1")
        if require_side:
            clauses.append("side_known = 1")
        if max_tier is not None:
            clauses.append("tier IS NOT NULL AND tier <= ?")
            params.append(max_tier)
        if since:
            clauses.append("date >= ?")
            params.append(since)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        frame = pd.read_sql_query(
            f"SELECT * FROM game {where} ORDER BY date", conn, params=params
        )
    finally:
        conn.close()

    for column in ("team1_picks", "team2_picks", "team1_bans", "team2_bans", "issues"):
        frame[column] = frame[column].apply(
            lambda raw: json.loads(raw) if isinstance(raw, str) else []
        )

    _derive_sides(frame)
    _attach_patch_ordinal(frame, db_path)
    logger.info("loaded %d games from %s", len(frame), db_path)
    return frame


def _derive_sides(frame: pd.DataFrame) -> None:
    """
    Add blue/red views of a team-relative row.

    Only meaningful where blue_team_index is known; elsewhere these are None so
    that a caller which forgets to filter gets an obvious failure rather than
    the silently inverted labels that v1.x shipped.
    """
    def pick(row, side: str, kind: str):
        index = row["blue_team_index"]
        if index not in (1, 2):
            return None
        if side == "blue":
            return row[f"team{int(index)}_{kind}"]
        return row[f"team{2 if index == 1 else 1}_{kind}"]

    for side in ("blue", "red"):
        for kind in ("picks", "bans"):
            frame[f"{side}_{kind}"] = frame.apply(
                lambda row, s=side, k=kind: pick(row, s, k), axis=1
            )

    # Team names follow the same side derivation. Omitting these silently gave
    # a model an empty team feature and identical results with and without it.
    for side in ("blue", "red"):
        frame[f"{side}_team"] = frame.apply(
            lambda row, s=side: (
                None if row["blue_team_index"] not in (1, 2)
                else row["team1"] if (s == "blue") == (row["blue_team_index"] == 1)
                else row["team2"]
            ),
            axis=1,
        )

    frame["winner_side"] = frame.apply(
        lambda row: None if row["blue_team_index"] not in (1, 2) or row["winner_team"] not in (1, 2)
        else ("blue" if row["winner_team"] == row["blue_team_index"] else "red"),
        axis=1,
    )


def _attach_patch_ordinal(frame: pd.DataFrame, db_path: Path) -> None:
    """
    Number each game's patch by release order, oldest = 0.

    An ordinal rather than the version string because models want to measure
    distance: "three patches ago" is meaningful and comparable, "2.1.67a" is
    not. NaN where the game predates the first recorded patch or has no date,
    which callers must handle rather than treating as patch zero.
    """
    if "patch" not in frame.columns:
        return

    if not Path(db_path).exists():
        return
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT version FROM patch WHERE release IS NOT NULL ORDER BY release"
        ).fetchall()
    except sqlite3.OperationalError:
        # The patch table is optional; a corpus built before it exists still loads.
        logger.debug("no patch table; patch_ordinal unavailable")
        return
    finally:
        conn.close()

    ordinal = {version: index for index, (version,) in enumerate(rows)}
    frame["patch_ordinal"] = frame["patch"].map(ordinal)


def hero_change_ordinals(db_path: Path = DB_PATH) -> Dict[str, List[int]]:
    """
    {hero: [patch ordinals on which it was changed]}, for the engine's
    change_decay term.

    Includes changes whose direction the wiki did not record. Direction is
    only available on newer patches, but "this hero was touched" is the part
    the weighting needs and it is available throughout.
    """
    if not Path(db_path).exists():
        return {}
    conn = sqlite3.connect(str(db_path))
    try:
        versions = [
            row[0] for row in conn.execute(
                "SELECT version FROM patch WHERE release IS NOT NULL ORDER BY release"
            )
        ]
        ordinal = {version: index for index, version in enumerate(versions)}
        changes: Dict[str, List[int]] = {}
        for hero, version in conn.execute("SELECT hero, patch FROM hero_change"):
            index = ordinal.get(version)
            if index is not None:
                changes.setdefault(hero, []).append(index)
    except sqlite3.OperationalError:
        return {}
    finally:
        conn.close()

    for hero in changes:
        changes[hero].sort()
    return changes


# A hero counts as playing a slot when it has appeared there this often and
# this many times. Chosen by measurement: at these thresholds the share of real
# professional picks the role filter rejects falls from 6.45% to 0.78% while
# the candidate pool stays at 106 of 119, so the filter still filters. Loosening
# to 5%/20 games reaches a pool of 115, which is barely a filter at all.
OBSERVED_ROLE_SHARE = 0.10
OBSERVED_ROLE_GAMES = 30

# Corpus pick lists are ordered by ROLE SLOT, not draft order - positions run
# exp / jungle / mid / gold / roam at 70-78% each. That is what makes occupancy
# readable at all, and also why it is evidence rather than proof.
ROLE_SLOTS = ["exp_lane", "jungle", "mid_lane", "gold_lane", "roam"]


def observed_role_slots(
    db_path: Path = DB_PATH,
    min_share: float = OBSERVED_ROLE_SHARE,
    min_games: int = OBSERVED_ROLE_GAMES,
) -> Dict[str, List[str]]:
    """
    {hero: [slots it has actually been played in]}, from the corpus.

    The recorded roles are operator- and wiki-supplied, and they are incomplete
    in one direction that matters: a hero listed `exp_lane` who is in practice
    played as a roamer gets refused by the role filter every time somebody
    drafts it that way. Khaleed alone accounted for 342 of 1,343 rejections.

    Rather than guessing the missing entries, they are measured. A hero is
    credited with a slot when it has appeared there in at least `min_share` of
    its games and at least `min_games` times - evidence of a role actually
    played, not an opinion about one.

    Deliberately generous in one direction only. This can add a role a hero has
    demonstrably filled; it can never remove a recorded one.
    """
    from collections import Counter, defaultdict

    frame = load_games(db_path=db_path)
    occupancy: Dict[str, Counter] = defaultdict(Counter)
    for column in ("team1_picks", "team2_picks"):
        for picks in frame[column]:
            picks = list(picks or [])
            if len(picks) != len(ROLE_SLOTS):
                continue
            for index, hero in enumerate(picks):
                occupancy[hero][ROLE_SLOTS[index]] += 1

    out: Dict[str, List[str]] = {}
    for hero, seen in occupancy.items():
        total = sum(seen.values())
        if not total:
            continue
        slots = [
            slot for slot, n in seen.items()
            if n >= min_games and n / total >= min_share
        ]
        if slots:
            out[hero] = slots
    return out


def hero_archetypes(db_path: Path = DB_PATH) -> Dict[str, List[str]]:
    """
    {hero: [archetype tags]}, for the engine's archetype-pooled duo prior.

    The tags are operator-authored - no reliable public source exists - and
    their predictive value was measured before they were wired into the model
    rather than assumed. See docs/04-ml/Hero-Attributes-Evaluation.md.

    A hero with no tags maps to an empty list and is pooled with nothing,
    which leaves its duos shrinking toward zero exactly as they do today.
    """
    if not Path(db_path).exists():
        return {}
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT name, archetypes FROM hero"
            " WHERE archetypes IS NOT NULL AND archetypes <> ''"
        ).fetchall()
    except sqlite3.OperationalError:
        return {}
    finally:
        conn.close()

    return {
        name: sorted({tag.strip() for tag in raw.split(",") if tag.strip()})
        for name, raw in rows
    }


def hero_attribute_table(db_path: Path = DB_PATH) -> Dict[str, Dict]:
    """
    {hero: {tags, magic, mobility}}, for the composition term.

    Operator-authored - no reliable public source exists - and measured before
    being wired into the model rather than trusted. A hero missing a field
    carries None for it, and the composition features drop it from their means
    rather than substituting a plausible value.
    """
    if not Path(db_path).exists():
        return {}
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT name, archetypes, damage_type_magic, mobility_tier FROM hero"
        ).fetchall()
    except sqlite3.OperationalError:
        return {}
    finally:
        conn.close()

    return {
        name: {
            "tags": sorted({t.strip() for t in (archetypes or "").split(",") if t.strip()}),
            "magic": None if magic is None else float(magic),
            "mobility": mobility,
        }
        for name, archetypes, magic, mobility in rows
    }


def hero_roles(
    db_path: Path = DB_PATH, observed: bool = True
) -> Dict[str, List[str]]:
    """
    {hero: [roles it can play]}, primary first.

    Roles come from Liquipedia's hero table plus the operator-supplied repairs
    in pipeline/backfill_hero_roles.py. All 133 heroes carry a primary role and
    56 carry a secondary. A hero with no recorded role is omitted from the
    table entirely, which the feasibility check reads as "can play anywhere"
    - absent evidence must not disqualify a hero. It is left out rather than
    mapped to [], because an empty list is how that check says "can play
    nothing", and the two must not be confused.
    """
    if not Path(db_path).exists():
        return {}
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT name, primary_role, secondary_roles FROM hero"
        ).fetchall()
    except sqlite3.OperationalError:
        return {}
    finally:
        conn.close()

    table: Dict[str, List[str]] = {}
    for name, primary, secondary in rows:
        roles = [primary] if primary else []
        for role in (secondary or "").split(","):
            role = role.strip()
            if role and role not in roles:
                roles.append(role)
        if roles:
            table[name] = roles

    if observed:
        # Union, never replacement: a measured slot is added, a recorded one is
        # never taken away.
        for hero, slots in observed_role_slots(db_path).items():
            if hero not in table:
                continue
            for slot in slots:
                if slot not in table[hero]:
                    table[hero].append(slot)
    return table


def temporal_split(
    frame: pd.DataFrame,
    val_fraction: float = 0.15,
    test_fraction: float = 0.15,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Chronological train / validation / test split.

    Never random. A random split lets a model train on the future and test on
    the past, which hides meta drift — the one thing a draft model must
    survive. See docs/04-ml/Eval-Protocol.md.

    Undated games are dropped rather than sorted. Pandas places NaT last, so
    they would silently form the tail of the corpus and therefore the test set —
    which is exactly what happened when a date-format bug left 27% of games
    undated. A chronological split over rows with no chronology is not a
    chronological split.
    """
    dated = frame[frame["date"].notna()].copy()
    dropped = len(frame) - len(dated)
    if dropped:
        logger.warning(
            "temporal_split dropped %d of %d games with no date", dropped, len(frame)
        )

    ordered = dated.sort_values("date", kind="mergesort").reset_index(drop=True)
    n = len(ordered)
    test_start = int(n * (1 - test_fraction))
    val_start = int(n * (1 - test_fraction - val_fraction))
    return (
        ordered.iloc[:val_start].copy(),
        ordered.iloc[val_start:test_start].copy(),
        ordered.iloc[test_start:].copy(),
    )


def rolling_origin_splits(
    frame: pd.DataFrame,
    n_folds: int = 6,
    horizon_days: float = 45.0,
    val_days: float = 60.0,
    min_train: int = 4000,
) -> List[Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]]:
    """
    Rolling-origin folds: fit up to T, predict the next `horizon_days`.

    The single chronological split measures something the product never does.
    Its test fold begins eight months after training ends, and over eight
    months of MLBB the meta turns over almost completely - hero win rates
    across that gap correlate 0.16, and heroes with no training games at all
    (Marcel, Sora) take 70% and 47% of test drafts. A model judged there is
    being asked to forecast a game it has never seen.

    In deployment the model refits as games arrive and predicts days ahead,
    not months. Rolling origin measures that: several folds, each training on
    everything before its origin and scoring a short window after it. The
    validation slice sits immediately before the origin so calibration is
    fitted on the most recent data available at that moment, never on the
    future.

    Keep using temporal_split as well. It answers "how fast does this model go
    stale", which is a real question - just not the one that decides whether
    the model works.
    """
    dated = frame[frame["date"].notna()].copy()
    ordered = dated.sort_values("date", kind="mergesort").reset_index(drop=True)
    dates = pd.to_datetime(ordered["date"])

    horizon = pd.Timedelta(days=horizon_days)
    validation = pd.Timedelta(days=val_days)
    last = dates.max()

    folds: List[Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]] = []
    for index in range(n_folds):
        end = last - horizon * index
        origin = end - horizon
        train_mask = dates < (origin - validation)
        val_mask = (dates >= (origin - validation)) & (dates < origin)
        test_mask = (dates >= origin) & (dates < end)

        if int(train_mask.sum()) < min_train or not test_mask.any() or not val_mask.any():
            logger.debug("skipping fold at origin %s: too little data", origin)
            continue

        folds.append((
            ordered[train_mask.to_numpy()].copy(),
            ordered[val_mask.to_numpy()].copy(),
            ordered[test_mask.to_numpy()].copy(),
        ))

    folds.reverse()  # oldest origin first
    if not folds:
        raise ValueError("no usable rolling-origin folds; widen the horizon")
    logger.info(
        "%d rolling-origin folds, test sizes %s",
        len(folds), [len(test) for _, _, test in folds],
    )
    return folds


def side_baseline(frame: pd.DataFrame) -> Dict[str, float]:
    """
    Accuracy of always predicting the more common side.

    The floor every model must clear. The v1.x figure of 55.4% was not this: it
    measured which team Liquipedia listed first, because the ingest never read
    team1side. See docs/03-data/Side-Assignment-Bug.md.
    """
    counts = frame["winner_side"].value_counts()
    blue = int(counts.get("blue", 0))
    red = int(counts.get("red", 0))
    total = blue + red
    if total == 0:
        return {"blue": 0, "red": 0, "total": 0, "blue_rate": float("nan"),
                "baseline_accuracy": float("nan")}
    return {
        "blue": blue,
        "red": red,
        "total": total,
        "blue_rate": blue / total,
        "baseline_accuracy": max(blue, red) / total,
    }


def describe(frame: pd.DataFrame) -> Dict:
    """Corpus shape, for reports and for the vault."""
    heroes = set()
    for column in ("team1_picks", "team2_picks"):
        for picks in frame[column]:
            heroes.update(picks)

    dates = frame["date"].dropna()
    return {
        "games": len(frame),
        "date_range": (dates.min(), dates.max()) if len(dates) else (None, None),
        "tournaments": frame["tournament"].nunique(),
        "distinct_heroes_picked": len(heroes),
        "by_tier": frame["tier"].value_counts(dropna=False).to_dict(),
        "by_year": dates.str[:4].value_counts().sort_index().to_dict(),
        "side_known": int(frame["blue_team_index"].notna().sum()),
        "side": side_baseline(frame[frame["blue_team_index"].notna()]),
    }
