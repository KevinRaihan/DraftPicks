"""
Fill in tiers that were lost to subpages.

    python -m pipeline.backfill_tiers [--dry-run]

Games live on subpages ("MSC/2026/Group Stage") which declare no
`liquipediatier`; it is set on the parent tournament page and inherited
through tab templates that a wikitext reader never sees. Every such game was
stored with a NULL tier and then silently dropped by every `max_tier` filter -
including the whole of MSC 2026 and MPL Indonesia Season 17.

`pipeline.ingest` now resolves ancestors as it goes, so this is a one-off
repair for rows already in the database. Idempotent; safe to re-run.
"""

import argparse
import logging
import sqlite3
from pathlib import Path

from pipeline.config import BACKEND_DATA_DIR, DATA_DIR
from pipeline.sources.liquipedia_mw import LiquipediaMediaWikiClient, TierResolver

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

CACHE_DIR = DATA_DIR / "cache" / "liquipedia"
DB_PATH = BACKEND_DATA_DIR / "mlbb.db"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    conn = sqlite3.connect(args.db)
    pages = [
        row[0] for row in conn.execute(
            "SELECT DISTINCT source_page FROM game WHERE tier IS NULL"
        )
    ]
    logger.info("%d pages carry no tier", len(pages))

    client = LiquipediaMediaWikiClient(cache_dir=CACHE_DIR)
    tiers = TierResolver(client)

    resolved = unresolved = games = 0
    for index, title in enumerate(pages, start=1):
        tier = tiers.resolve(title)
        if tier is None:
            unresolved += 1
            logger.warning("no tier for %s or any ancestor", title)
            continue
        resolved += 1
        affected = conn.execute(
            "SELECT COUNT(*) FROM game WHERE source_page = ? AND usable = 1", (title,)
        ).fetchone()[0]
        games += affected
        if not args.dry_run:
            conn.execute(
                "UPDATE game SET tier = ? WHERE source_page = ? AND tier IS NULL",
                (tier, title),
            )
        if index % 25 == 0 or index == len(pages):
            logger.info("%d/%d pages, %d requests", index, len(pages), client.request_count)

    if not args.dry_run:
        conn.commit()

    print(f"pages resolved   : {resolved}")
    print(f"pages unresolved : {unresolved}")
    print(f"usable games     : {games}{' (dry run, not written)' if args.dry_run else ''}")
    print(f"API requests     : {client.request_count}")
    conn.close()


if __name__ == "__main__":
    main()
