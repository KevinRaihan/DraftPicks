"""
Match store: schema and idempotent ingest.

The v1.x `match` table recorded only tournament, date, patch, team names,
picks, bans and winner - and its sides were wrong, because the ingest never
read team1side. There was no provenance, so a bad row could not be traced to
its source and a re-fetch could not be distinguished from a duplicate.

The `game` table replaces it. One row per game (not per series), sides
resolved, provenance recorded, and the distinctions that matter for training
kept explicit rather than inferred later: draft_format separates 10-ban
tournament play from the 6-ban regional format and from missing ban data, and
`issues` records why a row is unusable instead of dropping it silently.

The old table is left untouched so v1.2-legacy keeps working.
"""

import json
import logging
import sqlite3
from pathlib import Path
from typing import Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS game (
    game_key        TEXT PRIMARY KEY,   -- series_id + game number, stable across re-ingest
    source          TEXT NOT NULL,
    source_page     TEXT NOT NULL,
    source_revid    INTEGER,
    fetched_at      TEXT,

    tournament      TEXT,
    tier            INTEGER,
    date            TEXT,
    patch           TEXT,
    series_id       TEXT,
    game_number     INTEGER,
    best_of         INTEGER,

    team1           TEXT,
    team2           TEXT,
    winner_team     INTEGER,            -- 1 | 2 | NULL
    blue_team_index INTEGER,            -- 1 | 2 | NULL when the page records no side

    team1_picks     TEXT NOT NULL,      -- JSON array, draft order
    team2_picks     TEXT NOT NULL,
    team1_bans      TEXT NOT NULL,
    team2_bans      TEXT NOT NULL,

    duration_seconds INTEGER,
    mvp             TEXT,

    draft_format    TEXT,               -- tournament_10ban | regional_6ban | no_ban_data | partial_ban_data
    usable          INTEGER NOT NULL,   -- valid draft and known winner; side not required
    side_known      INTEGER NOT NULL,   -- 1 when blue_team_index is known
    issues          TEXT                -- JSON array; empty when clean
);

CREATE INDEX IF NOT EXISTS idx_game_date        ON game(date);
CREATE INDEX IF NOT EXISTS idx_game_format      ON game(draft_format);
CREATE INDEX IF NOT EXISTS idx_game_usable      ON game(usable);
CREATE INDEX IF NOT EXISTS idx_game_tier        ON game(tier);
CREATE INDEX IF NOT EXISTS idx_game_tournament  ON game(tournament);
CREATE INDEX IF NOT EXISTS idx_game_side_known  ON game(side_known);
CREATE INDEX IF NOT EXISTS idx_game_patch       ON game(patch);

CREATE TABLE IF NOT EXISTS patch (
    version         TEXT PRIMARY KEY,   -- '2.1.90'
    page            TEXT NOT NULL,
    release         TEXT,               -- ISO date; NULL when the page records none
    previous        TEXT,
    next            TEXT,
    fetched_at      TEXT
);

CREATE INDEX IF NOT EXISTS idx_patch_release ON patch(release);

CREATE TABLE IF NOT EXISTS hero_change (
    patch           TEXT NOT NULL,
    hero            TEXT NOT NULL,
    kind            TEXT NOT NULL,      -- buff | nerf | rework | new | adjust
    note            TEXT,
    PRIMARY KEY (patch, hero)
);

CREATE INDEX IF NOT EXISTS idx_hero_change_hero ON hero_change(hero);

CREATE TABLE IF NOT EXISTS ingest_run (
    started_at      TEXT PRIMARY KEY,
    finished_at     TEXT,
    source          TEXT,
    pages_seen      INTEGER,
    games_written   INTEGER,
    games_usable    INTEGER,
    notes           TEXT
);

CREATE TABLE IF NOT EXISTS hero (
    name                  TEXT PRIMARY KEY,
    primary_role          TEXT,
    secondary_roles       TEXT,
    hero_class            TEXT,
    damage_type_magic     REAL,
    damage_type_physical  REAL,
    archetypes            TEXT,
    mobility_tier         TEXT
);
"""


def is_usable(game) -> bool:
    """
    Whether a game can train a model.

    Requires a known outcome, both full five-hero teams, the 10-ban tournament
    format, and no recorded issues. The 6-ban regional format is excluded per
    ADR-0006: a three-ban meta is a different game and would corrupt the ban
    modelling.

    Deliberately does **not** require a known side. Roughly 40% of pages record
    no side at all, but their drafts are still valid evidence for hero
    strength, synergy and counters - only the side term needs the side. Callers
    that need it filter on side_known; see pipeline/corpus.py.
    """
    return (
        game.winner_team in {1, 2}
        and len(game.team1_picks) == 5
        and len(game.team2_picks) == 5
        and game.draft_format == "tournament_10ban"
        and not game.issues
    )


class GameStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def stored_revids(self) -> Dict[str, int]:
        rows = self.conn.execute(
            "SELECT source_page, MAX(source_revid) FROM game "
            "WHERE source_revid IS NOT NULL GROUP BY source_page"
        ).fetchall()
        return {page: int(revid) for page, revid in rows}

    @staticmethod
    def game_key(game) -> str:
        return f"{game.series_id}#G{game.game_number}"

    def upsert_games(self, games: Iterable) -> Dict[str, int]:
        """
        Insert or replace games by their stable key.

        Re-running an ingest over the same pages is a no-op in effect: rows are
        replaced with identical content. A page edited upstream produces a new
        revid and updated rows.
        """
        written = usable_count = 0
        rows = []

        for game in games:
            usable = is_usable(game)
            usable_count += int(usable)
            written += 1
            rows.append((
                self.game_key(game),
                game.source, game.source_page, game.source_revid, game.fetched_at,
                game.tournament, game.tier, game.date, None,
                game.series_id, game.game_number, game.best_of,
                game.team1, game.team2, game.winner_team, game.blue_team_index,
                json.dumps(game.team1_picks), json.dumps(game.team2_picks),
                json.dumps(game.team1_bans), json.dumps(game.team2_bans),
                game.duration_seconds, game.mvp,
                game.draft_format, int(usable),
                int(game.blue_team_index is not None), json.dumps(game.issues),
            ))

        self.conn.executemany(
            "INSERT OR REPLACE INTO game VALUES (" + ",".join("?" * 26) + ")",
            rows,
        )
        self.conn.commit()
        return {"written": written, "usable": usable_count}

    def record_run(self, run: Dict) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO ingest_run VALUES (?,?,?,?,?,?,?)",
            (
                run.get("started_at"), run.get("finished_at"), run.get("source"),
                run.get("pages_seen"), run.get("games_written"),
                run.get("games_usable"), run.get("notes"),
            ),
        )
        self.conn.commit()

    def summary(self) -> Dict:
        cur = self.conn.cursor()
        total = cur.execute("SELECT COUNT(*) FROM game").fetchone()[0]
        usable = cur.execute("SELECT COUNT(*) FROM game WHERE usable=1").fetchone()[0]
        by_format = dict(cur.execute(
            "SELECT draft_format, COUNT(*) FROM game GROUP BY draft_format"
        ).fetchall())
        by_tier = dict(cur.execute(
            "SELECT COALESCE(tier,-1), COUNT(*) FROM game WHERE usable=1 GROUP BY tier"
        ).fetchall())
        dates = cur.execute(
            "SELECT MIN(date), MAX(date) FROM game WHERE usable=1"
        ).fetchone()
        with_side = cur.execute(
            "SELECT COUNT(*) FROM game WHERE usable=1 AND side_known=1"
        ).fetchone()[0]
        sides = dict(cur.execute(
            "SELECT CASE WHEN winner_team = blue_team_index THEN 'blue' ELSE 'red' END,"
            " COUNT(*) FROM game WHERE usable=1 AND side_known=1 GROUP BY 1"
        ).fetchall())
        return {
            "total_games": total,
            "usable_games": usable,
            "usable_with_side": with_side,
            "by_format": by_format,
            "usable_by_tier": by_tier,
            "date_range": dates,
            "side_wins": sides,
        }

    # ------------------------------------------------------------------
    # Patches
    # ------------------------------------------------------------------

    def upsert_patches(self, patches: Iterable) -> Dict[str, int]:
        """Store patches and their hero change blocks, replacing by version."""
        from datetime import datetime, timezone

        fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        patch_rows, change_rows = [], []

        for patch in patches:
            patch_rows.append((
                patch.version, patch.page, patch.release,
                patch.previous, patch.next, fetched_at,
            ))
            for change in patch.changes:
                change_rows.append((change.patch, change.hero, change.kind, change.note))

        cur = self.conn.cursor()
        cur.executemany(
            "INSERT OR REPLACE INTO patch"
            " (version, page, release, previous, next, fetched_at)"
            " VALUES (?,?,?,?,?,?)",
            patch_rows,
        )
        cur.executemany(
            "INSERT OR REPLACE INTO hero_change (patch, hero, kind, note) VALUES (?,?,?,?)",
            change_rows,
        )
        self.conn.commit()
        return {"patches": len(patch_rows), "hero_changes": len(change_rows)}

    def backfill_game_patch(self) -> Dict[str, int]:
        """
        Label each game with the patch live on its date.

        A game belongs to the latest patch released on or before it was played.
        Games before the first recorded patch release, and games with no date,
        stay NULL rather than being pushed onto the earliest known patch - an
        invented patch label would silently distort every per-patch statistic.
        """
        cur = self.conn.cursor()
        releases = cur.execute(
            "SELECT version, release FROM patch WHERE release IS NOT NULL ORDER BY release"
        ).fetchall()
        if not releases:
            return {"labelled": 0, "unlabelled": 0, "patches": 0}

        cur.execute("UPDATE game SET patch = NULL")
        for index, (version, release) in enumerate(releases):
            if index + 1 < len(releases):
                cur.execute(
                    "UPDATE game SET patch = ? WHERE date >= ? AND date < ?",
                    (version, release, releases[index + 1][1]),
                )
            else:
                cur.execute(
                    "UPDATE game SET patch = ? WHERE date >= ?", (version, release)
                )

        labelled = cur.execute(
            "SELECT COUNT(*) FROM game WHERE usable=1 AND patch IS NOT NULL"
        ).fetchone()[0]
        unlabelled = cur.execute(
            "SELECT COUNT(*) FROM game WHERE usable=1 AND patch IS NULL"
        ).fetchone()[0]
        self.conn.commit()
        return {"labelled": labelled, "unlabelled": unlabelled, "patches": len(releases)}
