"""
Generate a synthetic local corpus and fitted model for UI development.

    python -m pipeline.seed_demo [--games 1200] [--force]

Liquipedia's MediaWiki API enforces 1 action=parse request per 30 seconds, so a
full ingest takes hours on a fresh clone. This script seeds a self-contained
synthetic database and rating engine from backend/data/hero_reference.csv so
contributors can boot `./run-dev.sh` and exercise every console route in
seconds.

Every row is tagged `source='synthetic_demo'`. Do not confuse demo outputs with
measured professional statistics.
"""

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List

import joblib
import numpy as np

from pipeline.app_manifest import write_rating_manifest
from pipeline.config import BACKEND_DATA_DIR, MODELS_DIR, PROJECT_ROOT
from pipeline.corpus import (
    ROLE_SLOTS,
    hero_attribute_table,
    hero_change_ordinals,
    load_games,
)
from pipeline.rating import composition as comp
from pipeline.rating.calibrate import TemperatureCalibrator
from pipeline.rating.engine import RatingConfig, RatingEngine
from pipeline.sources.store import SCHEMA as STORE_SCHEMA
from pipeline.sync_heroes import load_reference_heroes

DEMO_PATCHES = [
    ("demo-1.0", "2026-01-05"),
    ("demo-1.1", "2026-01-26"),
    ("demo-1.2", "2026-02-16"),
    ("demo-1.3", "2026-03-09"),
    ("demo-1.4", "2026-03-30"),
    ("demo-1.5", "2026-04-20"),
    ("demo-1.6", "2026-05-11"),
    ("demo-1.7", "2026-06-01"),
]


def seed_database(db_path: Path, n_games: int = 1200, seed: int = 0) -> int:
    rng = np.random.default_rng(seed)
    csv_path = PROJECT_ROOT / "backend" / "data" / "hero_reference.csv"
    heroes = load_reference_heroes(csv_path)

    by_role: Dict[str, List[str]] = {slot: [] for slot in ROLE_SLOTS}
    for hero in heroes:
        roles = [hero["primary_role"]] if hero["primary_role"] else []
        roles += [r.strip() for r in (hero["secondary_roles"] or "").split(",") if r.strip()]
        for role in roles:
            if role in by_role and hero["name"] not in by_role[role]:
                by_role[role].append(hero["name"])
    all_names = [h["name"] for h in heroes]

    strength = {name: float(rng.normal(0.0, 0.25)) for name in all_names}
    early_ban = np.exp(rng.normal(0.0, 1.1, size=len(all_names)))
    late_ban = np.exp(rng.normal(0.0, 1.1, size=len(all_names)))
    early_ban /= early_ban.sum()
    late_ban /= late_ban.sum()
    early_pick = {name: float(np.exp(rng.normal(0.0, 0.9))) for name in all_names}
    late_pick = {name: float(np.exp(rng.normal(0.0, 0.9))) for name in all_names}

    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(STORE_SCHEMA)

        conn.executemany(
            "INSERT INTO hero (name, primary_role, secondary_roles, hero_class,"
            " damage_type_magic, damage_type_physical, archetypes, mobility_tier)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    h["name"], h["primary_role"], h["secondary_roles"],
                    h["hero_class"], h["damage_type_magic"],
                    h["damage_type_physical"], h["archetypes"], h["mobility_tier"],
                )
                for h in heroes
            ],
        )

        patch_rows = []
        for idx, (version, release) in enumerate(DEMO_PATCHES):
            prev_v = DEMO_PATCHES[idx - 1][0] if idx > 0 else None
            next_v = DEMO_PATCHES[idx + 1][0] if idx + 1 < len(DEMO_PATCHES) else None
            patch_rows.append((
                version, f"Patch_{version}", release, prev_v, next_v,
                "2026-06-01T00:00:00",
            ))
        conn.executemany(
            "INSERT INTO patch (version, page, release, previous, next, fetched_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            patch_rows,
        )

        change_rows = []
        kinds = ("buff", "nerf", "adjust")
        for version, _ in DEMO_PATCHES:
            touched = rng.choice(all_names, size=10, replace=False)
            for hero in touched:
                change_rows.append((version, str(hero), str(rng.choice(kinds)), "synthetic demo"))
        conn.executemany(
            "INSERT INTO hero_change (patch, hero, kind, note) VALUES (?, ?, ?, ?)",
            change_rows,
        )

        game_rows = []
        for i in range(n_games):
            patch_idx = min(len(DEMO_PATCHES) - 1, (i * len(DEMO_PATCHES)) // n_games)
            version, release = DEMO_PATCHES[patch_idx]
            day_offset = int(rng.integers(0, 18))
            game_date = (
                datetime.strptime(release, "%Y-%m-%d") + timedelta(days=day_offset)
            ).strftime("%Y-%m-%d 12:00")

            alpha = patch_idx / max(1, len(DEMO_PATCHES) - 1)
            ban_probs = (1.0 - alpha) * early_ban + alpha * late_ban
            ban_probs /= ban_probs.sum()
            bans = [str(h) for h in rng.choice(all_names, size=10, replace=False, p=ban_probs)]
            taken = set(bans)
            t1_picks, t2_picks = [], []
            for slot in ROLE_SLOTS:
                pool = [h for h in by_role[slot] if h not in taken]
                if len(pool) < 2:
                    pool = [h for h in all_names if h not in taken]
                p_weights = np.array([
                    (1.0 - alpha) * early_pick[h] + alpha * late_pick[h]
                    for h in pool
                ], dtype=float)
                p_weights /= p_weights.sum()
                chosen = [str(h) for h in rng.choice(pool, size=2, replace=False, p=p_weights)]
                t1_picks.append(chosen[0])
                t2_picks.append(chosen[1])
                taken.update(chosen)

            blue_index = 1 if (i % 2 == 0) else 2
            blue_picks = t1_picks if blue_index == 1 else t2_picks
            red_picks = t2_picks if blue_index == 1 else t1_picks
            logit = 0.04 + sum(strength[h] for h in blue_picks) - sum(strength[h] for h in red_picks)
            blue_prob = 1.0 / (1.0 + np.exp(-logit))
            blue_won = bool(rng.random() < blue_prob)
            winner_team = blue_index if blue_won else (3 - blue_index)
            duration = int(rng.integers(660, 1380))

            game_rows.append((
                f"demo-series-{i}#G1",
                "synthetic_demo",
                "SyntheticDemo",
                1,
                "2026-06-01T00:00:00",
                "Synthetic Demo League",
                1,
                game_date,
                version,
                f"demo-series-{i}",
                1,
                3,
                "Demo Alpha",
                "Demo Beta",
                winner_team,
                blue_index,
                json.dumps(t1_picks),
                json.dumps(t2_picks),
                json.dumps(bans[:5]),
                json.dumps(bans[5:]),
                duration,
                t1_picks[0] if winner_team == 1 else t2_picks[0],
                "tournament_10ban",
                1,
                1,
                "[]",
            ))

        conn.executemany(
            "INSERT INTO game ("
            " game_key, source, source_page, source_revid, fetched_at,"
            " tournament, tier, date, patch, series_id, game_number, best_of,"
            " team1, team2, winner_team, blue_team_index,"
            " team1_picks, team2_picks, team1_bans, team2_bans,"
            " duration_seconds, mvp, draft_format, usable, side_known, issues"
            ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            game_rows,
        )
        conn.commit()
    finally:
        conn.close()

    return n_games


def fit_demo_model(db_path: Path, model_dir: Path) -> Path:
    frame = load_games(db_path=db_path, require_side=True, max_tier=3)
    engine = RatingEngine(
        RatingConfig(
            hero_prior=100.0,
            duo_prior=300.0,
            matchup_prior=300.0,
            ban_prior=100.0,
            recency_half_life_days=None,
            recency_half_life_patches=8.0,
            change_decay=0.8,
            hero_recency_half_life_days=0,
            hero_recency_half_life_patches=8.0,
            hero_change_decay=1.0,
        )
    )
    engine.changes_ = hero_change_ordinals(db_path)
    engine.fit(frame)

    attributes = hero_attribute_table(db_path)
    if attributes:
        engine.attributes_ = attributes
        ratings = np.array([
            engine.rating(b, r, bb, rb)
            for b, r, bb, rb in zip(
                frame["blue_picks"], frame["red_picks"],
                frame["blue_bans"], frame["red_bans"],
            )
        ])
        outcomes = (frame["winner_side"] == "blue").astype(int).to_numpy()
        engine.composition_weights_ = comp.fit_weights(
            ratings,
            np.array([
                comp.difference(b, r, attributes)
                for b, r in zip(frame["blue_picks"], frame["red_picks"])
            ]),
            outcomes,
        )
        engine.composition_baseline_ = comp.baseline_features(
            list(frame["blue_picks"]) + list(frame["red_picks"]), attributes
        )
        engine.cross_weights_ = comp.fit_weights(
            ratings,
            np.array([
                comp.cross_features(b, r, attributes)
                for b, r in zip(frame["blue_picks"], frame["red_picks"])
            ]),
            outcomes,
        )

    calibrator = TemperatureCalibrator()
    calibrator.temperature_ = 1.0

    model_dir.mkdir(parents=True, exist_ok=True)
    artifact = model_dir / "rating_engine.joblib"
    joblib.dump({"engine": engine, "calibrator": calibrator}, artifact)
    payload = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "config": vars(engine.config),
        "corpus": {"games": len(frame), "source": "synthetic_demo"},
        "results": [],
    }
    write_rating_manifest(artifact, engine, calibrator, payload)
    return artifact


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=1200, help="synthetic games to generate")
    parser.add_argument("--seed", type=int, default=0, help="random seed")
    parser.add_argument("--db", type=Path, default=BACKEND_DATA_DIR / "mlbb.db")
    parser.add_argument("--model-dir", type=Path, default=MODELS_DIR)
    parser.add_argument(
        "--force", action="store_true",
        help="overwrite an existing database (refuses by default to protect real data)",
    )
    args = parser.parse_args()

    if args.db.exists() and not args.force:
        print(f"Refusing to overwrite existing database at {args.db}. Pass --force to replace it.")
        return 1

    count = seed_database(args.db, n_games=args.games, seed=args.seed)
    artifact = fit_demo_model(args.db, args.model_dir)
    print(f"seeded {count} synthetic demo games -> {args.db}")
    print(f"fitted demo rating engine           -> {artifact}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
