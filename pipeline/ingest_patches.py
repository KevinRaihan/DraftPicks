"""
Fetch the patch timeline and backfill game.patch.

    python -m pipeline.ingest_patches

Cheap and idempotent: ~5 API requests for the whole history, and re-running
replaces rows rather than duplicating them.
"""

import argparse
import logging
import sqlite3

from pipeline.config import BACKEND_DATA_DIR
from pipeline.sources.fetch_hero_aliases import load as load_hero_aliases
from pipeline.sources.heroes import HeroResolver
from pipeline.sources.patches import collect_patches
from pipeline.sources.store import GameStore

logger = logging.getLogger(__name__)
DB_PATH = BACKEND_DATA_DIR / "mlbb.db"


def load_hero_names(db_path) -> list:
    conn = sqlite3.connect(str(db_path))
    try:
        return [row[0] for row in conn.execute("SELECT name FROM hero")]
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(DB_PATH))
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    resolver = HeroResolver(load_hero_names(args.db), wiki_aliases=load_hero_aliases())
    patches = collect_patches(resolver)

    store = GameStore(args.db)
    try:
        written = store.upsert_patches(patches)
        backfill = store.backfill_game_patch()
    finally:
        store.close()

    dated = [p for p in patches if p.release]
    print(f"patches stored     : {written['patches']} ({len(dated)} dated)")
    print(f"hero changes       : {written['hero_changes']}")
    if dated:
        print(f"coverage           : {dated[0].release} .. {dated[-1].release}")
    print(f"games labelled     : {backfill['labelled']}")
    print(f"games unlabelled   : {backfill['unlabelled']}")


if __name__ == "__main__":
    main()
