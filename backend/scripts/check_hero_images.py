"""
Every hero has a portrait, and the mapping agrees with the files on disk.

    python backend/scripts/check_hero_images.py          # report
    python backend/scripts/check_hero_images.py --strict # exit 1 on any gap

Hero portraits under frontend/public/heroes are fetched locally with
backend/scripts/download_hero_images.py and gitignored so third-party Moonton
artwork is not redistributed in git. When portraits are present locally, this
script guards coverage so a newly released hero does not silently stay on the
monogram fallback without notice.

It also catches the failure that shipped once already: hero_mapping.json
truncated to a single page of results while the images sat on disk, which made
every hero past the first page render as a monogram.

See docs/03-data/Rone-Arena-API.md for the re-fetch drill.
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "backend" / "data" / "mlbb.db"
HEROES = ROOT / "frontend" / "public" / "heroes"
MAPPING = HEROES / "hero_mapping.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 when any hero lacks a portrait")
    args = parser.parse_args()

    if not DB.exists():
        print(f"no database at {DB}; nothing to check")
        return 0
    if not MAPPING.exists():
        print(f"MISSING mapping: {MAPPING}")
        return 1

    conn = sqlite3.connect(str(DB))
    try:
        heroes = [row[0] for row in conn.execute("SELECT name FROM hero ORDER BY name")]
    finally:
        conn.close()

    mapping = json.loads(MAPPING.read_text(encoding="utf-8"))

    unmapped = [h for h in heroes if h not in mapping]
    # A mapping entry whose file is absent is worse than no entry at all: the
    # page requests it, the request 200s with the SPA shell, and the image
    # fails to decode.
    broken = []
    for hero, entry in mapping.items():
        for key in ("head", "smallmap"):
            reference = entry.get(key)
            if not reference:
                continue
            path = HEROES / reference.lstrip("/").removeprefix("heroes/")
            if not path.exists():
                broken.append(f"{hero}.{key} -> {reference}")

    orphans = [h for h in mapping if h not in heroes]

    print(f"heroes in corpus : {len(heroes)}")
    print(f"mapping entries  : {len(mapping)}")
    print(f"without portrait : {len(unmapped)}"
          + (f" — {', '.join(unmapped)}" if unmapped else ""))
    print(f"mapped but absent: {len(broken)}"
          + (f" — {', '.join(broken[:6])}" if broken else ""))
    print(f"mapping orphans  : {len(orphans)}"
          + (f" — {', '.join(orphans[:6])}" if orphans else ""))

    if broken:
        print("\nA mapping entry pointing at a missing file makes the page request "
              "an image that does not exist. Re-run the fetch, or remove the entry.")
    if unmapped:
        print("\nHeroes without a portrait render as a monogram. That is a valid "
              "fallback, not a crash — but it should be a decision, not a surprise.")

    failed = bool(broken) or (bool(unmapped) and args.strict)
    if not failed:
        print("\nOK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
