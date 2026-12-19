"""Tests for the read-only DraftVision vod.db hero-pool endpoints (T-0159).

Uses only made-up players, teams, and heroes in temporary SQLite databases.
Never touches backend/data/mlbb.db.
"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, Tuple
from urllib.parse import unquote

from app.main import app
from app.services.vod_service import VodService


def _asgi_get(path: str) -> Tuple[int, Dict[str, Any]]:
    """Invoke the FastAPI ASGI app directly over HTTP GET with zero external test deps."""
    raw_path, _, query = path.partition("?")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": unquote(raw_path),
        "raw_path": raw_path.encode("ascii"),
        "query_string": query.encode("ascii"),
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }
    status_code = 500
    body_chunks: list[bytes] = []

    async def _receive() -> Dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def _send(message: Dict[str, Any]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
        elif message["type"] == "http.response.body":
            body_chunks.append(bytes(message.get("body", b"")))

    asyncio.run(app(scope, _receive, _send))
    return status_code, json.loads(b"".join(body_chunks).decode("utf-8"))


def _create_fake_vod_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE vod_matches (
            match_id TEXT PRIMARY KEY,
            blue_team TEXT,
            red_team TEXT,
            winner_side TEXT,
            tournament TEXT,
            match_date TEXT
        );
        CREATE TABLE vod_players (
            match_id TEXT NOT NULL,
            side TEXT NOT NULL,
            slot INTEGER NOT NULL,
            ign TEXT,
            hero TEXT,
            PRIMARY KEY (match_id, side, slot)
        );
        CREATE TABLE vod_player_postgame (
            match_id TEXT NOT NULL,
            side TEXT NOT NULL,
            slot INTEGER NOT NULL,
            hero TEXT,
            kills INTEGER,
            deaths INTEGER,
            assists INTEGER,
            PRIMARY KEY (match_id, side, slot)
        );
        """
    )
    # Match 1: Solar Wolves (blue, wins) vs Lunar Foxes (red). Zelmar plays Starblade (4/1/6).
    conn.execute(
        "INSERT INTO vod_matches VALUES ('m1', 'Solar Wolves', 'Lunar Foxes', 'blue', 'Test Cup', '2025-10-01 15:00')"
    )
    conn.execute("INSERT INTO vod_players VALUES ('m1', 'blue', 0, 'Zelmar', 'Starblade')")
    conn.execute("INSERT INTO vod_players VALUES ('m1', 'blue', 1, 'Kaelen', 'Frostguard')")
    conn.execute("INSERT INTO vod_player_postgame VALUES ('m1', 'blue', 0, 'Starblade', 4, 1, 6)")

    # Match 2: Lunar Foxes (blue, wins) vs Solar Wolves (red). Zelmar plays Starblade again (2/3/4).
    conn.execute(
        "INSERT INTO vod_matches VALUES ('m2', 'Lunar Foxes', 'Solar Wolves', 'blue', 'Test Cup', '2025-10-12 18:00')"
    )
    conn.execute("INSERT INTO vod_players VALUES ('m2', 'red', 0, 'zelmar', 'Starblade')")
    conn.execute("INSERT INTO vod_player_postgame VALUES ('m2', 'red', 0, 'Starblade', 2, 3, 4)")

    # Match 3: Solar Wolves (blue), winner_side NULL, no postgame KDA (ADR-0007: must stay NULL, never 0).
    conn.execute(
        "INSERT INTO vod_matches VALUES ('m3', 'Solar Wolves', 'Iron Owls', NULL, 'Test Cup', NULL)"
    )
    conn.execute("INSERT INTO vod_players VALUES ('m3', 'blue', 0, 'Zelmar', 'Voidweaver')")
    conn.commit()
    conn.close()


class TestVodHeroPool(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self._old_env = os.environ.get("VOD_DB_PATH")

    def tearDown(self) -> None:
        if self._old_env is None:
            os.environ.pop("VOD_DB_PATH", None)
        else:
            os.environ["VOD_DB_PATH"] = self._old_env
        self._tmp.cleanup()

    def test_missing_vod_db_returns_explicit_empty_state(self) -> None:
        os.environ["VOD_DB_PATH"] = str(self.tmp_dir / "absent_vod.db")
        status, body = _asgi_get("/api/v2/vod/players/Zelmar/hero-pool")
        self.assertEqual(status, 200)
        self.assertFalse(body["available"])
        self.assertFalse(body["has_data"])
        self.assertEqual(body["sample_size"], 0)
        self.assertEqual(body["heroes"], [])
        self.assertIn("vod.db", body["message"].lower())

        c_status, cat = _asgi_get("/api/v2/vod/catalog")
        self.assertEqual(c_status, 200)
        self.assertFalse(cat["available"])
        self.assertEqual(cat["teams"], [])
        self.assertEqual(cat["players"], [])

    def test_populated_player_pool_and_null_honesty(self) -> None:
        vod_path = self.tmp_dir / "vod.db"
        _create_fake_vod_db(vod_path)
        os.environ["VOD_DB_PATH"] = str(vod_path)

        # Case-insensitive lookup for Zelmar.
        status, body = _asgi_get("/api/v2/vod/players/ZELMAR/hero-pool")
        self.assertEqual(status, 200)
        self.assertTrue(body["available"])
        self.assertTrue(body["has_data"])
        self.assertEqual(body["sample_size"], 3)
        self.assertEqual(body["wins"], 1)
        self.assertEqual(body["win_games"], 2)
        self.assertEqual(body["team"], "Solar Wolves")

        heroes = {h["hero"]: h for h in body["heroes"]}
        sb = heroes["Starblade"]
        self.assertEqual(sb["games"], 2)
        self.assertEqual(sb["wins"], 1)
        self.assertEqual(sb["win_games"], 2)
        self.assertAlmostEqual(sb["win_rate"], 0.5)
        self.assertAlmostEqual(sb["kills"], 3.0)
        self.assertAlmostEqual(sb["deaths"], 2.0)
        self.assertAlmostEqual(sb["assists"], 5.0)
        self.assertAlmostEqual(sb["kda_ratio"], 4.0)
        self.assertEqual(sb["kda_games"], 2)
        self.assertEqual(sb["last_seen"], "2025-10-12 18:00")

        # Hero with unknown winner_side & missing postgame KDA must return None, never 0.
        vw = heroes["Voidweaver"]
        self.assertEqual(vw["games"], 1)
        self.assertEqual(vw["win_games"], 0)
        self.assertIsNone(vw["win_rate"])
        self.assertIsNone(vw["kills"])
        self.assertIsNone(vw["deaths"])
        self.assertIsNone(vw["assists"])
        self.assertIsNone(vw["kda_ratio"])
        self.assertIsNone(vw["last_seen"])

    def test_unknown_player_and_team_return_explicit_empty_state(self) -> None:
        vod_path = self.tmp_dir / "vod.db"
        _create_fake_vod_db(vod_path)
        os.environ["VOD_DB_PATH"] = str(vod_path)

        status, body = _asgi_get("/api/v2/vod/players/GhostPlayer/hero-pool")
        self.assertEqual(status, 200)
        self.assertTrue(body["available"])
        self.assertFalse(body["has_data"])
        self.assertEqual(body["sample_size"], 0)
        self.assertEqual(body["heroes"], [])
        self.assertIn("GhostPlayer", body["message"])

        t_status, team_empty = _asgi_get("/api/v2/vod/teams/UnknownSquad/hero-pools")
        self.assertEqual(t_status, 200)
        self.assertTrue(team_empty["available"])
        self.assertFalse(team_empty["has_data"])
        self.assertEqual(team_empty["players"], [])

    def test_team_roster_pools_and_catalog(self) -> None:
        vod_path = self.tmp_dir / "vod.db"
        _create_fake_vod_db(vod_path)
        os.environ["VOD_DB_PATH"] = str(vod_path)

        _, cat = _asgi_get("/api/v2/vod/catalog")
        self.assertTrue(cat["available"])
        self.assertEqual(cat["matches"], 3)
        team_names = [t["team"] for t in cat["teams"]]
        self.assertIn("Solar Wolves", team_names)

        t_status, tp = _asgi_get("/api/v2/vod/teams/Solar%20Wolves/hero-pools")
        self.assertEqual(t_status, 200)
        self.assertTrue(tp["has_data"])
        self.assertEqual(tp["sample_size"], 3)
        p_names = [p["player"] for p in tp["players"]]
        self.assertIn("Zelmar", p_names)
        self.assertIn("Kaelen", p_names)

    def test_vod_service_opens_strictly_readonly(self) -> None:
        vod_path = self.tmp_dir / "vod.db"
        _create_fake_vod_db(vod_path)
        svc = VodService(db_path=vod_path)
        conn = svc._open_readonly()
        self.assertIsNotNone(conn)
        assert conn is not None
        try:
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("INSERT INTO vod_matches (match_id) VALUES ('bad_write')")
        finally:
            conn.close()

    def test_old_schema_vod_db_without_v10_columns_still_works(self) -> None:
        """T-0304: an old vod.db missing v10 postgame columns loads cleanly with explicit NULL/empty stats."""
        vod_path = self.tmp_dir / "old_schema_vod.db"
        _create_fake_vod_db(vod_path)  # Intentionally lacks hero_damage, damage_taken, is_mvp, final_items_json, level.
        os.environ["VOD_DB_PATH"] = str(vod_path)

        status, body = _asgi_get("/api/v2/vod/players/Zelmar/hero-pool")
        self.assertEqual(status, 200)
        self.assertTrue(body["available"])
        self.assertTrue(body["has_data"])
        self.assertIsNone(body["mvp_count"])
        self.assertEqual(body["mvp_games"], 0)
        heroes = {h["hero"]: h for h in body["heroes"]}
        sb = heroes["Starblade"]
        self.assertEqual(sb["kda_games"], 2)
        self.assertIsNone(sb["avg_hero_damage"])
        self.assertEqual(sb["hero_damage_games"], 0)
        self.assertIsNone(sb["avg_damage_taken"])
        self.assertEqual(sb["damage_taken_games"], 0)
        self.assertIsNone(sb["mvp_count"])
        self.assertEqual(sb["mvp_games"], 0)
        self.assertEqual(sb["top_final_items"], [])
        self.assertEqual(sb["items_games"], 0)

    def test_v10_damage_mvp_and_final_items_aggregation(self) -> None:
        """T-0304: non-NULL averages with counts, MVP count/games, and top-3 items (`item` only, `base_equip_id` as base name)."""
        vod_path = self.tmp_dir / "v10_vod.db"
        conn = sqlite3.connect(str(vod_path))
        conn.executescript(
            """
            CREATE TABLE vod_matches (
                match_id TEXT PRIMARY KEY,
                blue_team TEXT,
                red_team TEXT,
                winner_side TEXT,
                tournament TEXT,
                match_date TEXT,
                pg_scoreboard_state TEXT,
                pg_damage_state TEXT,
                pg_mvp_state TEXT
            );
            CREATE TABLE vod_players (
                match_id TEXT NOT NULL,
                side TEXT NOT NULL,
                slot INTEGER NOT NULL,
                ign TEXT,
                hero TEXT,
                PRIMARY KEY (match_id, side, slot)
            );
            CREATE TABLE vod_player_postgame (
                match_id TEXT NOT NULL,
                side TEXT NOT NULL,
                slot INTEGER NOT NULL,
                hero TEXT,
                level INTEGER,
                kills INTEGER,
                deaths INTEGER,
                assists INTEGER,
                hero_damage INTEGER,
                damage_taken INTEGER,
                is_mvp INTEGER,
                gpm REAL,
                teamfight_participation INTEGER,
                final_items_json TEXT,
                PRIMARY KEY (match_id, side, slot)
            );
            """
        )
        items_g1 = json.dumps(
            [
                {"slot": 0, "state": "item", "equip_id": None, "base_equip_id": 2304, "name": "Iron Boots", "confidence": 0.94},
                {"slot": 1, "state": "item", "equip_id": 101, "base_equip_id": None, "name": "Sun Blade", "confidence": 0.98},
                {"slot": 2, "state": "item", "equip_id": 102, "base_equip_id": None, "name": "Storm Shield", "confidence": 0.97},
                {"slot": 3, "state": "empty", "equip_id": None, "base_equip_id": None, "name": None, "confidence": 0.95},
                {"slot": 4, "state": "unread", "equip_id": 999, "base_equip_id": None, "name": "Unread Suggestion", "confidence": 0.40},
                {"slot": 5, "state": "item", "equip_id": 103, "base_equip_id": None, "name": "Dawn Mantle", "confidence": 0.96},
            ]
        )
        items_g2 = json.dumps(
            [
                {"slot": 0, "state": "item", "equip_id": None, "base_equip_id": 2304, "name": "Iron Boots", "confidence": 0.92},
                {"slot": 1, "state": "item", "equip_id": 101, "base_equip_id": None, "name": "Sun Blade", "confidence": 0.99},
                {"slot": 2, "state": "item", "equip_id": 104, "base_equip_id": None, "name": "Gale Lance", "confidence": 0.95},
                {"slot": 3, "state": "item", "equip_id": None, "base_equip_id": None, "name": "Bad NoId Item", "confidence": 0.90},
                {"slot": 4, "state": "empty", "equip_id": 998, "base_equip_id": None, "name": "Empty Suggestion", "confidence": 0.95},
                {"slot": 5, "state": "unread", "equip_id": 999, "base_equip_id": None, "name": "Unread Suggestion", "confidence": 0.40},
            ]
        )
        conn.execute(
            "INSERT INTO vod_matches VALUES ('m1', 'Solar Wolves', 'Lunar Foxes', 'blue', 'Test Cup', '2026-01-01', 'read', 'read', 'read')"
        )
        conn.execute("INSERT INTO vod_players VALUES ('m1', 'blue', 0, 'Zelmar', 'Starblade')")
        conn.execute(
            "INSERT INTO vod_player_postgame VALUES ('m1', 'blue', 0, 'Starblade', 15, 6, 1, 8, 40000, 20000, 1, 780.0, 80, ?)",
            (items_g1,),
        )

        conn.execute(
            "INSERT INTO vod_matches VALUES ('m2', 'Lunar Foxes', 'Solar Wolves', 'blue', 'Test Cup', '2026-01-02', 'read', 'read', 'read')"
        )
        conn.execute("INSERT INTO vod_players VALUES ('m2', 'red', 0, 'zelmar', 'Starblade')")
        conn.execute(
            "INSERT INTO vod_player_postgame VALUES ('m2', 'red', 0, 'Starblade', 14, 3, 4, 5, 50001, NULL, 0, NULL, NULL, ?)",
            (items_g2,),
        )

        # Match 3: damage dealt NULL, damage taken present, MVP NULL, items NULL.
        conn.execute(
            "INSERT INTO vod_matches VALUES ('m3', 'Solar Wolves', 'Iron Owls', 'blue', 'Test Cup', '2026-01-03', 'not_shown', 'read', 'not_shown')"
        )
        conn.execute("INSERT INTO vod_players VALUES ('m3', 'blue', 0, 'Zelmar', 'Starblade')")
        conn.execute(
            "INSERT INTO vod_player_postgame VALUES ('m3', 'blue', 0, 'Starblade', 13, 2, 2, 7, NULL, 30000, NULL, NULL, NULL, NULL)"
        )

        # Match 4: different hero with no postgame v10 data -> must return None / 0 / [].
        conn.execute(
            "INSERT INTO vod_matches VALUES ('m4', 'Solar Wolves', 'Iron Owls', 'red', 'Test Cup', '2026-01-04', 'not_shown', 'not_shown', 'not_shown')"
        )
        conn.execute("INSERT INTO vod_players VALUES ('m4', 'blue', 0, 'Zelmar', 'Voidweaver')")
        conn.commit()
        conn.close()

        os.environ["VOD_DB_PATH"] = str(vod_path)
        status, body = _asgi_get("/api/v2/vod/players/Zelmar/hero-pool")
        self.assertEqual(status, 200)
        self.assertEqual(body["mvp_count"], 1)
        self.assertEqual(body["mvp_games"], 2)

        heroes = {h["hero"]: h for h in body["heroes"]}
        sb = heroes["Starblade"]
        self.assertEqual(sb["games"], 3)
        self.assertEqual(sb["avg_hero_damage"], 45001)
        self.assertEqual(sb["hero_damage_games"], 2)
        self.assertEqual(sb["avg_damage_taken"], 25000)
        self.assertEqual(sb["damage_taken_games"], 2)
        self.assertEqual(sb["mvp_count"], 1)
        self.assertEqual(sb["mvp_games"], 2)
        self.assertEqual(sb["items_games"], 2)
        self.assertEqual(
            sb["top_final_items"],
            [
                {"name": "Iron Boots", "count": 2},
                {"name": "Sun Blade", "count": 2},
                {"name": "Dawn Mantle", "count": 1},
            ],
        )

        vw = heroes["Voidweaver"]
        self.assertIsNone(vw["avg_hero_damage"])
        self.assertEqual(vw["hero_damage_games"], 0)
        self.assertIsNone(vw["avg_damage_taken"])
        self.assertEqual(vw["damage_taken_games"], 0)
        self.assertIsNone(vw["mvp_count"])
        self.assertEqual(vw["mvp_games"], 0)
        self.assertEqual(vw["top_final_items"], [])
        self.assertEqual(vw["items_games"], 0)


if __name__ == "__main__":
    unittest.main()
