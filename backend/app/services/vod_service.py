"""
Read-only player hero-pool service backed by DraftVision's standalone `vod.db` (T-0159).

Strictly opens `vod.db` with `mode=ro` and NEVER touches `mlbb.db`.
Every empty or missing-data case returns an explicit empty state rather than
guessing or emitting zeroes (ADR-0007).
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_VOD_DB = Path(__file__).resolve().parents[2] / "data" / "vod.db"

_OPTIONAL_POSTGAME_COLS = ("hero_damage", "damage_taken", "is_mvp", "final_items_json")


def _round_half_up_int(total: int, count: int) -> int:
    """Exact half-up integer mean matching SQLite CAST(ROUND(AVG(x)) AS INTEGER)."""
    return (2 * total + count) // (2 * count)


def _parse_final_item_names(raw_json: Any) -> Optional[List[str]]:
    """Extract catalog item names from `final_items_json` (`item` slots only; `base_equip_id` uses base name).

    Returns None when `raw_json` is NULL or invalid JSON (excluded from `items_games`).
    """
    if raw_json is None:
        return None
    if isinstance(raw_json, str):
        text = raw_json.strip()
        if not text:
            return None
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return None
    elif isinstance(raw_json, list):
        parsed = raw_json
    else:
        return None

    if not isinstance(parsed, list):
        return None

    names: List[str] = []
    for slot in parsed:
        if not isinstance(slot, dict):
            continue
        if slot.get("state") != "item":
            continue
        if slot.get("equip_id") is None and slot.get("base_equip_id") is None:
            continue
        name = str(slot.get("name") or "").strip()
        if name:
            names.append(name)
    return names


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
                "mvp_count": None,
                "mvp_games": 0,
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
                "mvp_count": None,
                "mvp_games": 0,
                "heroes": [],
                "message": "No VOD data loaded (vod.db not found).",
            }

        try:
            pg_cols = {
                str(r[1])
                for r in conn.execute("PRAGMA table_info(vod_player_postgame)").fetchall()
            }
            opt_select = ",\n                    ".join(
                f"pg.{c} AS {c}" if c in pg_cols else f"NULL AS {c}"
                for c in _OPTIONAL_POSTGAME_COLS
            )
            rows = conn.execute(
                f"""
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
                    pg.assists,
                    {opt_select}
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
                "mvp_count": None,
                "mvp_games": 0,
                "heroes": [],
                "message": f"No VOD games recorded for '{query}'.",
            }

        name_counts: Counter[str] = Counter()
        team_counts: Counter[str] = Counter()
        by_hero: Dict[str, Dict[str, Any]] = {}
        total_wins = 0
        total_win_games = 0
        total_mvp_count = 0
        total_mvp_games = 0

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
                    "hero_damage_sum": 0,
                    "hero_damage_games": 0,
                    "damage_taken_sum": 0,
                    "damage_taken_games": 0,
                    "mvp_count": 0,
                    "mvp_games": 0,
                    "item_counts": Counter(),
                    "items_games": 0,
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
            if r["hero_damage"] is not None:
                bucket["hero_damage_sum"] += int(r["hero_damage"])
                bucket["hero_damage_games"] += 1
            if r["damage_taken"] is not None:
                bucket["damage_taken_sum"] += int(r["damage_taken"])
                bucket["damage_taken_games"] += 1
            if r["is_mvp"] is not None:
                bucket["mvp_games"] += 1
                total_mvp_games += 1
                if int(r["is_mvp"]) == 1:
                    bucket["mvp_count"] += 1
                    total_mvp_count += 1
            parsed_items = _parse_final_item_names(r["final_items_json"])
            if parsed_items is not None:
                bucket["items_games"] += 1
                for item_name in parsed_items:
                    bucket["item_counts"][item_name] += 1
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
            hd_n = int(b["hero_damage_games"])
            dt_n = int(b["damage_taken_games"])
            mvp_n = int(b["mvp_games"])
            items_n = int(b["items_games"])
            top_items = [
                {"name": nm, "count": int(cnt)}
                for nm, cnt in sorted(
                    b["item_counts"].items(),
                    key=lambda kv: (-kv[1], kv[0].lower(), kv[0]),
                )[:3]
            ]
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
                    "avg_hero_damage": _round_half_up_int(b["hero_damage_sum"], hd_n) if hd_n > 0 else None,
                    "hero_damage_games": hd_n,
                    "avg_damage_taken": _round_half_up_int(b["damage_taken_sum"], dt_n) if dt_n > 0 else None,
                    "damage_taken_games": dt_n,
                    "mvp_count": int(b["mvp_count"]) if mvp_n > 0 else None,
                    "mvp_games": mvp_n,
                    "top_final_items": top_items,
                    "items_games": items_n,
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
            "mvp_count": total_mvp_count if total_mvp_games > 0 else None,
            "mvp_games": total_mvp_games,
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
