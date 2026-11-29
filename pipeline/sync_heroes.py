"""
Bootstrap and synchronize the hero table from reference data and Liquipedia.

    python -m pipeline.sync_heroes [--fetch-aliases] [--db ...]

Creates the `hero` table if absent, seeds baseline roles and attributes from
backend/data/hero_reference.csv and pipeline/backfill_hero_roles.py without
overwriting existing non-null values, and registers any newer canonical heroes
present in data/hero_aliases.json (Liquipedia Module:HeroNames) with NULL
metadata so ingest never drops games containing newly released heroes.
"""

import argparse
import csv
import logging
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List

from pipeline.backfill_hero_roles import ATTRIBUTES as EXTRA_ATTRS
from pipeline.backfill_hero_roles import ROLES as EXTRA_ROLES
from pipeline.config import BACKEND_DATA_DIR, PROJECT_ROOT
from pipeline.sources.fetch_hero_aliases import ALIAS_PATH
from pipeline.sources.fetch_hero_aliases import fetch as fetch_aliases_module
from pipeline.sources.fetch_hero_aliases import load as load_hero_aliases
from pipeline.sources.heroes import PLACEHOLDERS, normalise
from pipeline.sources.store import GameStore

logger = logging.getLogger(__name__)
DB_PATH = BACKEND_DATA_DIR / "mlbb.db"


def load_reference_heroes(csv_path: Path) -> List[Dict]:
    heroes: Dict[str, Dict] = {}
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            name = row["hero_name"].strip()
            if not name:
                continue
            heroes[name] = {
                "name": name,
                "primary_role": row["primary_role"].strip() or None,
                "secondary_roles": row["secondary_roles"].strip() or "",
                "hero_class": row["hero_class"].strip() or None,
                "damage_type_magic": (
                    float(row["damage_type_magic"])
                    if row["damage_type_magic"] else None
                ),
                "damage_type_physical": (
                    float(row["damage_type_physical"])
                    if row["damage_type_physical"] else None
                ),
                "archetypes": row["archetypes"].strip() or None,
                "mobility_tier": row["mobility_tier"].strip() or None,
            }

    for name, (primary, secondary) in EXTRA_ROLES.items():
        if name in heroes:
            continue
        hero_class, archetypes, mobility = EXTRA_ATTRS.get(name, (None, None, None))
        heroes[name] = {
            "name": name,
            "primary_role": primary,
            "secondary_roles": secondary,
            "hero_class": hero_class,
            "damage_type_magic": None,
            "damage_type_physical": None,
            "archetypes": archetypes,
            "mobility_tier": mobility,
        }

    return [heroes[name] for name in sorted(heroes)]


def sync_heroes(
    db_path: Path = DB_PATH,
    aliases_path: Path = ALIAS_PATH,
    fetch_aliases: bool = False,
) -> Dict:
    if fetch_aliases:
        fetch_aliases_module(aliases_path)

    csv_path = PROJECT_ROOT / "backend" / "data" / "hero_reference.csv"
    baseline = load_reference_heroes(csv_path)

    store = GameStore(db_path)
    try:
        conn = store.conn
        existing = {
            row[0]: row[1:]
            for row in conn.execute(
                "SELECT name, primary_role, secondary_roles, hero_class,"
                " damage_type_magic, damage_type_physical, archetypes, mobility_tier"
                " FROM hero"
            ).fetchall()
        }

        seeded = 0
        for hero in baseline:
            name = hero["name"]
            if name not in existing:
                conn.execute(
                    "INSERT INTO hero (name, primary_role, secondary_roles, hero_class,"
                    " damage_type_magic, damage_type_physical, archetypes, mobility_tier)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        name, hero["primary_role"], hero["secondary_roles"],
                        hero["hero_class"], hero["damage_type_magic"],
                        hero["damage_type_physical"], hero["archetypes"],
                        hero["mobility_tier"],
                    ),
                )
                seeded += 1
            else:
                conn.execute(
                    "UPDATE hero SET"
                    " primary_role = COALESCE(primary_role, ?),"
                    " secondary_roles = CASE WHEN secondary_roles IS NULL OR secondary_roles = '' THEN ? ELSE secondary_roles END,"
                    " hero_class = COALESCE(hero_class, ?),"
                    " damage_type_magic = COALESCE(damage_type_magic, ?),"
                    " damage_type_physical = COALESCE(damage_type_physical, ?),"
                    " archetypes = COALESCE(archetypes, ?),"
                    " mobility_tier = COALESCE(mobility_tier, ?)"
                    " WHERE name = ?",
                    (
                        hero["primary_role"], hero["secondary_roles"],
                        hero["hero_class"], hero["damage_type_magic"],
                        hero["damage_type_physical"], hero["archetypes"],
                        hero["mobility_tier"], name,
                    ),
                )

        known_keys = {
            normalise(row[0])
            for row in conn.execute("SELECT name FROM hero").fetchall()
        }
        aliases = load_hero_aliases(aliases_path)
        new_from_wiki: List[str] = []
        for canonical in sorted(set(aliases.values())):
            clean = canonical.strip()
            key = normalise(clean)
            if not key or key in PLACEHOLDERS or key in known_keys:
                continue
            conn.execute(
                "INSERT OR IGNORE INTO hero (name) VALUES (?)",
                (clean,),
            )
            known_keys.add(key)
            new_from_wiki.append(clean)

        conn.commit()
        total = conn.execute("SELECT COUNT(*) FROM hero").fetchone()[0]
        missing_roles = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM hero WHERE primary_role IS NULL OR primary_role = '' ORDER BY name"
            ).fetchall()
        ]
    finally:
        store.close()

    return {
        "total": int(total),
        "seeded": seeded,
        "new_from_wiki": new_from_wiki,
        "missing_roles": missing_roles,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--fetch-aliases", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    result = sync_heroes(db_path=args.db, fetch_aliases=args.fetch_aliases)
    print(f"heroes in table : {result['total']} ({result['seeded']} seeded)")
    print(f"new from wiki   : {len(result['new_from_wiki'])}"
          + (f" ({', '.join(result['new_from_wiki'])})" if result["new_from_wiki"] else ""))
    print(f"missing roles   : {len(result['missing_roles'])}"
          + (f" ({', '.join(result['missing_roles'])})" if result["missing_roles"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
