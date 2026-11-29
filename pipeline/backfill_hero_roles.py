"""
Fill in roles for heroes Liquipedia's hero table never carried.

    python -m pipeline.backfill_hero_roles [--dry-run]

Four heroes were ingested with entirely NULL metadata - Aulus, Hirara, Marcel
and Sora. The interface renders that as "no role data" rather than guessing a
lane, which is correct but not useful, and the composition views planned for
P4c need the role.

These values are **operator-supplied domain knowledge**, not scraped. They are
recorded here rather than typed into the database directly so that the source
is traceable and a rebuilt database can be repaired the same way. Only the
fields actually supplied are written: hero_class, damage type, archetypes and
mobility stay NULL, because nobody has stated them and a plausible guess in a
metadata table is indistinguishable from a fact later on.
"""

import argparse
import logging
import sqlite3

from pipeline.config import BACKEND_DATA_DIR

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

DB_PATH = BACKEND_DATA_DIR / "mlbb.db"

# {hero: (primary_role, secondary_roles)}. Roles use the same vocabulary as the
# rest of the table: jungle, roam, exp_lane, mid_lane, gold_lane.
ROLES = {
    "Marcel": ("roam", ""),
    "Aulus": ("jungle", "exp_lane"),
    "Sora": ("exp_lane", ""),
    "Hirara": ("jungle", ""),
}

# {hero: (hero_class, archetypes, mobility_tier)}. None means "not stated" and
# is left NULL rather than filled with a plausible value - these four are the
# heroes the composition features currently contribute nothing for, and a
# guess here would be indistinguishable from evidence later.
#
# Archetype vocabulary in use elsewhere: burst, cc, dps, sustain, poke, tank,
# assassin, support. Class vocabulary: assassin, tank, fighter, support, mage,
# marksman. See docs/04-ml/Hero-Attributes-Evaluation.md for why these matter:
# cc + cc lineups win 51.5% over 26,832 games, so a missing cc tag is a real
# gap rather than cosmetic.
#
# Aulus was stated as "attack speed", which is not one of the eight tags. It is
# recorded as `dps`, because that is what `dps` already means here - every
# attack-speed carry in the table (Karrie, Claude, Wanwan, Hanabi, Irithel)
# carries it. The mapping is an interpretation of the operator's words, not a
# separate claim; a new single-member `attack_speed` tag would pool with
# nothing and would break the fixed-width composition feature vector.
ATTRIBUTES = {
    "Aulus": ("fighter", "dps", None),
    "Hirara": ("assassin", "assassin", "high"),
    "Marcel": ("tank", "cc", None),
    "Sora": ("fighter", "cc", None),
}

SOURCE = ("operator-supplied, 2026-08-30 (roles), 2026-08-31 (attributes), "
          "2026-09-01 (Aulus archetype, Marcel class)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(DB_PATH))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    try:
        updated = skipped = missing = 0
        for hero, (primary, secondary) in ROLES.items():
            row = conn.execute(
                "SELECT primary_role FROM hero WHERE name = ?", (hero,)
            ).fetchone()
            if row is None:
                logger.warning("%s is not in the hero table", hero)
                missing += 1
                continue
            if row[0]:
                # Never overwrite a value that came from the data source.
                logger.info("%s already has role %r; leaving it", hero, row[0])
                skipped += 1
                continue
            if not args.dry_run:
                conn.execute(
                    "UPDATE hero SET primary_role = ?, secondary_roles = ? WHERE name = ?",
                    (primary, secondary, hero),
                )
            updated += 1
            logger.info("%s -> %s%s", hero, primary, f" / {secondary}" if secondary else "")

        attrs_written = 0
        for hero, (hero_class, archetypes, mobility) in ATTRIBUTES.items():
            row = conn.execute(
                "SELECT hero_class, archetypes, mobility_tier FROM hero WHERE name = ?",
                (hero,),
            ).fetchone()
            if row is None:
                continue

            # Only fill what is empty, and only what was actually stated.
            updates, values = [], []
            for column, current, supplied in (
                ("hero_class", row[0], hero_class),
                ("archetypes", row[1], archetypes),
                ("mobility_tier", row[2], mobility),
            ):
                if supplied is not None and not current:
                    updates.append(f"{column} = ?")
                    values.append(supplied)
            if not updates:
                continue

            if not args.dry_run:
                conn.execute(
                    f"UPDATE hero SET {', '.join(updates)} WHERE name = ?",
                    (*values, hero),
                )
            attrs_written += 1
            logger.info("%s attributes -> %s", hero, dict(zip(
                [u.split(" =")[0] for u in updates], values)))

        if not args.dry_run:
            conn.commit()

        remaining = conn.execute(
            "SELECT COUNT(*) FROM hero WHERE primary_role IS NULL OR primary_role = ''"
        ).fetchone()[0]
        no_archetype = [
            row[0] for row in conn.execute(
                "SELECT name FROM hero WHERE archetypes IS NULL OR archetypes = ''"
            )
        ]
    finally:
        conn.close()

    print(f"source           : {SOURCE}")
    print(f"updated          : {updated}{' (dry run)' if args.dry_run else ''}")
    print(f"already set      : {skipped}")
    print(f"not in table     : {missing}")
    print(f"still without    : {remaining}")
    print(f"attributes filled: {attrs_written}")
    if no_archetype:
        print(f"no archetypes    : {', '.join(no_archetype)}")


if __name__ == "__main__":
    main()
