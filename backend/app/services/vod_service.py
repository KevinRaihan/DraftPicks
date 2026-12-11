"""
Read-only player hero-pool service backed by DraftVision's standalone `vod.db` (T-0159).

Strictly opens `vod.db` with `mode=ro` and NEVER touches `mlbb.db`.
Every empty or missing-data case returns an explicit empty state rather than
guessing or emitting zeroes (ADR-0007).
"""

from __future__ import annotations

import os
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_VOD_DB = Path(__file__).resolve().parents[2] / "data" / "vod.db"


class VodService:
    """Read-only queries over DraftVision's exported `vod.db`."""

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self._explicit_path = Path(db_path) if db_path is not None else None

    @property
    def db_path(self) -> Path:
        if self._explicit_path is not None:
            return self._explicit_path
        env = os.environ.get("VOD_DB_PATH")
        return Path(env) if env else DEFAULT_VOD_DB

    def _open_readonly(self) -> Optional[sqlite3.Connection]:
        path = self.db_path
        if not path.exists():
            return None
        conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    def catalog(self, *, min_team_games: int = 1) -> Dict[str, Any]:
        """List teams and players present in `vod.db`, or an explicit empty state."""
        conn = self._open_readonly()
        if conn is None:
            return {
                "available": False,
                "matches": 0,
                "teams": [],
                "players": [],
                "message": "No VOD data loaded (vod.db not found).",
            }
        try:
            has_tables = (
                conn.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('vod_matches', 'vod_players')"
                ).fetchone()[0]
                == 2
            )
            if not has_tables:
                return {
                    "available": False,
                    "matches": 0,
                    "teams": [],
                    "players": [],
                    "message": "VOD database has no DraftVision tables.",
                }

            match_count = int(conn.execute("SELECT COUNT(*) FROM vod_matches").fetchone()[0])
            if match_count == 0:
                return {
                    "available": True,
                    "matches": 0,
                    "teams": [],
                    "players": [],
                    "message": "VOD database contains 0 matches.",
                }

            # Team list with canonical display spelling + match count.
            team_rows = conn.execute(
                """
                SELECT team_name, COUNT(*) AS games FROM (
                    SELECT trim(blue_team) AS team_name FROM vod_matches WHERE blue_team IS NOT NULL AND trim(blue_team) != ''
                    UNION ALL
                    SELECT trim(red_team) AS team_name FROM vod_matches WHERE red_team IS NOT NULL AND trim(red_team) != ''
                )
                GROUP BY lower(team_name)
                HAVING COUNT(*) >= ?
                ORDER BY games DESC, team_name ASC
                """,
                (max(1, int(min_team_games)),),
            ).fetchall()

            # Per-player summary across all played matches.
            player_rows = conn.execute(
                """
                SELECT
                    p.ign AS ign,
                    CASE WHEN p.side = 'blue' THEN m.blue_team ELSE m.red_team END AS team_name,
                    p.hero AS hero
                FROM vod_players p
                JOIN vod_matches m ON m.match_id = p.match_id
                WHERE p.ign IS NOT NULL AND trim(p.ign) != '' AND p.hero IS NOT NULL
                """
            ).fetchall()

            by_player_key: Dict[str, Dict[str, Any]] = {}
            team_players: Dict[str, Counter[str]] = {}
            for r in player_rows:
                raw_ign = str(r["ign"]).strip()
                pkey = raw_ign.lower()
                entry = by_player_key.setdefault(
                    pkey,
                    {"names": Counter(), "teams": Counter(), "games": 0},
                )
                entry["names"][raw_ign] += 1
                entry["games"] += 1
                raw_team = str(r["team_name"]).strip() if r["team_name"] else ""
                if raw_team:
                    entry["teams"][raw_team] += 1
                    team_players.setdefault(raw_team.lower(), Counter())[pkey] += 1

            players_out: List[Dict[str, Any]] = []
            display_by_key: Dict[str, str] = {}
            for pkey, info in by_player_key.items():
                disp = info["names"].most_common(1)[0][0]
                display_by_key[pkey] = disp
                top_team = info["teams"].most_common(1)[0][0] if info["teams"] else None
                players_out.append(
                    {
                        "player": disp,
                        "team": top_team,
                        "games": int(info["games"]),
                    }
                )
            players_out.sort(key=lambda x: (-x["games"], x["player"].lower()))

            teams_out: List[Dict[str, Any]] = []
            for r in team_rows:
                tname = str(r["team_name"]).strip()
                tkey = tname.lower()
                roster_counts = team_players.get(tkey, Counter())
                roster = [
                    {"player": display_by_key[pk], "games": int(cnt)}
                    for pk, cnt in roster_counts.most_common(10)
                    if pk in display_by_key
                ]
                teams_out.append(
                    {
                        "team": tname,
                        "games": int(r["games"]),
                        "roster": roster,
                    }
                )

            return {
                "available": True,
                "matches": match_count,
                "teams": teams_out,
                "players": players_out,
                "message": None,
            }
        finally:
            conn.close()

    def player_hero_pool(self, player: str) -> Dict[str, Any]:
        """Return one player's VOD hero pool with sample sizes, or an explicit empty state (ADR-0007)."""
        query = (player or "").strip()
        if not query:
            return {
                "available": False,
                "has_data": False,
                "player": "",
                "team": None,
                "sample_size": 0,
                "wins": 0,
                "win_games": 0,
                "heroes": [],
                "message": "No player name provided.",
            }

        conn = self._open_readonly()
        if conn is None:
            return {
                "available": False,
                "has_data": False,
                "player": query,
                "team": None,
                "sample_size": 0,
                "wins": 0,
                "win_games": 0,
                "heroes": [],
                "message": "No VOD data loaded (vod.db not found).",
            }

        try:
            rows = conn.execute(
                """
                SELECT
                    p.match_id,
                    p.side,
                    p.ign,
                    p.hero,
                    m.winner_side,
                    m.match_date,
                    CASE WHEN p.side = 'blue' THEN m.blue_team ELSE m.red_team END AS team_name,
                    pg.kills,
                    pg.deaths,
                    pg.assists
                FROM vod_players p
                JOIN vod_matches m ON m.match_id = p.match_id
                LEFT JOIN vod_player_postgame pg
                    ON pg.match_id = p.match_id AND pg.side = p.side AND pg.slot = p.slot
                WHERE lower(trim(p.ign)) = lower(trim(?))
                  AND p.hero IS NOT NULL
                  AND trim(p.hero) != ''
                ORDER BY COALESCE(m.match_date, '') ASC, p.match_id ASC
                """,
                (query,),
            ).fetchall()
        finally:
            conn.close()

        if not rows:
            return {
                "available": True,
                "has_data": False,
                "player": query,
                "team": None,
                "sample_size": 0,
                "wins": 0,
                "win_games": 0,
                "heroes": [],
                "message": f"No VOD games recorded for '{query}'.",
            }

        name_counts: Counter[str] = Counter()
        team_counts: Counter[str] = Counter()
        by_hero: Dict[str, Dict[str, Any]] = {}
        total_wins = 0
        total_win_games = 0

        for r in rows:
            name_counts[str(r["ign"]).strip()] += 1
            if r["team_name"]:
                team_counts[str(r["team_name"]).strip()] += 1

            hero = str(r["hero"]).strip()
            bucket = by_hero.setdefault(
                hero,
                {
                    "hero": hero,
                    "games": 0,
                    "wins": 0,
                    "win_games": 0,
                    "k_sum": 0,
                    "d_sum": 0,
                    "a_sum": 0,
                    "kda_games": 0,
                    "last_seen": None,
                    "last_match_id": None,
                },
            )
            bucket["games"] += 1
            if r["winner_side"] in ("blue", "red"):
                bucket["win_games"] += 1
                total_win_games += 1
                if r["winner_side"] == r["side"]:
                    bucket["wins"] += 1
                    total_wins += 1
            if r["kills"] is not None and r["deaths"] is not None and r["assists"] is not None:
                bucket["k_sum"] += int(r["kills"])
                bucket["d_sum"] += int(r["deaths"])
                bucket["a_sum"] += int(r["assists"])
                bucket["kda_games"] += 1
            m_date = str(r["match_date"]).strip() if r["match_date"] else None
            if m_date and (bucket["last_seen"] is None or m_date > bucket["last_seen"]):
                bucket["last_seen"] = m_date
            mid = str(r["match_id"])
            if bucket["last_match_id"] is None or mid > bucket["last_match_id"]:
                bucket["last_match_id"] = mid

        heroes_out: List[Dict[str, Any]] = []
        for b in by_hero.values():
            kda_n = int(b["kda_games"])
            win_n = int(b["win_games"])
            heroes_out.append(
                {
                    "hero": b["hero"],
                    "games": int(b["games"]),
                    "wins": int(b["wins"]),
                    "win_games": win_n,
                    "win_rate": round(b["wins"] / win_n, 4) if win_n > 0 else None,
                    "kills": round(b["k_sum"] / kda_n, 2) if kda_n > 0 else None,
                    "deaths": round(b["d_sum"] / kda_n, 2) if kda_n > 0 else None,
                    "assists": round(b["a_sum"] / kda_n, 2) if kda_n > 0 else None,
                    "kda_ratio": (
                        round((b["k_sum"] + b["a_sum"]) / max(1, b["d_sum"]), 2)
                        if kda_n > 0
                        else None
                    ),
                    "kda_games": kda_n,
                    "last_seen": b["last_seen"],
                    "last_match_id": b["last_match_id"],
                }
            )
        heroes_out.sort(key=lambda h: (-h["games"], -h["wins"], h["hero"]))

        return {
            "available": True,
            "has_data": True,
            "player": name_counts.most_common(1)[0][0],
            "team": team_counts.most_common(1)[0][0] if team_counts else None,
            "sample_size": len(rows),
            "wins": total_wins,
            "win_games": total_win_games,
            "heroes": heroes_out,
            "message": None,
        }

    def team_hero_pools(self, team: str, *, limit_players: int = 8) -> Dict[str, Any]:
        """Return hero pools for players who played for `team` in `vod.db`, or an explicit empty state."""
        query = (team or "").strip()
        if not query:
            return {
                "available": False,
                "has_data": False,
                "team": "",
                "sample_size": 0,
                "players": [],
                "message": "No team name provided.",
            }

        conn = self._open_readonly()
        if conn is None:
            return {
                "available": False,
                "has_data": False,
                "team": query,
                "sample_size": 0,
                "players": [],
                "message": "No VOD data loaded (vod.db not found).",
            }

        try:
            match_rows = conn.execute(
                """
                SELECT match_id, blue_team, red_team
                FROM vod_matches
                WHERE lower(trim(COALESCE(blue_team, ''))) = lower(trim(?))
                   OR lower(trim(COALESCE(red_team, ''))) = lower(trim(?))
                """,
                (query, query),
            ).fetchall()
            if not match_rows:
                return {
                    "available": True,
                    "has_data": False,
                    "team": query,
                    "sample_size": 0,
                    "players": [],
                    "message": f"No VOD games recorded for team '{query}'.",
                }

            team_name_counts: Counter[str] = Counter()
            for r in match_rows:
                if r["blue_team"] and str(r["blue_team"]).strip().lower() == query.lower():
                    team_name_counts[str(r["blue_team"]).strip()] += 1
                if r["red_team"] and str(r["red_team"]).strip().lower() == query.lower():
                    team_name_counts[str(r["red_team"]).strip()] += 1

            roster_rows = conn.execute(
                """
                SELECT p.ign
                FROM vod_players p
                JOIN vod_matches m ON m.match_id = p.match_id
                WHERE p.ign IS NOT NULL AND trim(p.ign) != '' AND p.hero IS NOT NULL
                  AND (
                    (p.side = 'blue' AND lower(trim(COALESCE(m.blue_team, ''))) = lower(trim(?)))
                    OR (p.side = 'red' AND lower(trim(COALESCE(m.red_team, ''))) = lower(trim(?)))
                  )
                """,
                (query, query),
            ).fetchall()
        finally:
            conn.close()

        ign_by_lower: Dict[str, Counter[str]] = {}
        ign_totals: Counter[str] = Counter()
        for r in roster_rows:
            raw = str(r["ign"]).strip()
            lk = raw.lower()
            ign_totals[lk] += 1
            ign_by_lower.setdefault(lk, Counter())[raw] += 1

        if not ign_totals:
            return {
                "available": True,
                "has_data": False,
                "team": team_name_counts.most_common(1)[0][0] if team_name_counts else query,
                "sample_size": len(match_rows),
                "players": [],
                "message": f"No player VOD rows recorded for team '{query}'.",
            }

        players_pools: List[Dict[str, Any]] = []
        for lk, team_games in ign_totals.most_common(max(1, int(limit_players))):
            disp = ign_by_lower[lk].most_common(1)[0][0]
            pool = self.player_hero_pool(disp)
            if pool.get("has_data"):
                pool["team_games"] = int(team_games)
                players_pools.append(pool)

        return {
            "available": True,
            "has_data": len(players_pools) > 0,
            "team": team_name_counts.most_common(1)[0][0] if team_name_counts else query,
            "sample_size": len(match_rows),
            "players": players_pools,
            "message": None if players_pools else f"No player VOD rows recorded for team '{query}'.",
        }


_service: Optional[VodService] = None


def get_vod_service() -> VodService:
    global _service
    if _service is None:
        _service = VodService()
    return _service
