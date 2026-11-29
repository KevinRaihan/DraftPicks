"""
MLBB Draft System - Stage 0: Ingest

Fetches tournament pages from Liquipedia's MediaWiki API and writes normalised
games into the game table. Replaces refresh_data.py, whose LiquipediaDB v3
access is enterprise-only and which assigned sides incorrectly.

Usage:
    python -m pipeline.ingest --discover --limit 50
    python -m pipeline.ingest --discover              # full backfill
    python -m pipeline.ingest --pages "MPL/Indonesia/Season 15/Regular Season"
"""

import argparse
import json
import logging
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from pipeline.config import BACKEND_DATA_DIR, DATA_DIR
from pipeline.sources.fetch_hero_aliases import load as load_hero_aliases
from pipeline.sources.heroes import HeroResolver
from pipeline.sources.liquipedia_mw import (
    ATTRIBUTION, LiquipediaMediaWikiClient, TierResolver, TournamentPageParser,
)
from pipeline.sources.store import GameStore
from pipeline.sync_heroes import sync_heroes

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

CACHE_DIR = DATA_DIR / "cache" / "liquipedia"
DB_PATH = BACKEND_DATA_DIR / "mlbb.db"


def load_hero_names(db_path: Path) -> List[str]:
    if not Path(db_path).exists():
        sync_heroes(db_path)
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute("SELECT name FROM hero").fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        conn.close()
    if not rows:
        sync_heroes(db_path)
        conn = sqlite3.connect(str(db_path))
        try:
            rows = conn.execute("SELECT name FROM hero").fetchall()
        finally:
            conn.close()
    return [row[0] for row in rows]


def run(
    pages: Optional[List[str]] = None,
    discover: bool = False,
    limit: Optional[int] = None,
    db_path: Path = DB_PATH,
    no_cache: bool = False,
    incremental: bool = False,
) -> dict:
    started_at = datetime.now().isoformat(timespec="seconds")
    client = LiquipediaMediaWikiClient(cache_dir=CACHE_DIR)
    resolver = HeroResolver(load_hero_names(db_path), wiki_aliases=load_hero_aliases())
    parser = TournamentPageParser(resolver, tiers=TierResolver(client))
    store = GameStore(db_path)

    if discover:
        logger.info("discovering pages with draft data...")
        pages = client.discover_draft_pages(limit=limit)
    pages = pages or []
    skipped_unchanged = 0
    if incremental and pages:
        stored = store.stored_revids()
        remote = client.fetch_revids(pages)
        to_fetch = [
            title for title in pages
            if remote.get(title) is None or stored.get(title) != remote.get(title)
        ]
        skipped_unchanged = len(pages) - len(to_fetch)
        logger.info(
            "incremental check: %d unchanged skipped, %d new/updated to fetch",
            skipped_unchanged, len(to_fetch),
        )
        pages = to_fetch
        no_cache = True
    logger.info("%d pages to ingest", len(pages))

    # Pre-warm ancestor pages in batches so TierResolver hits disk cache.
    ancestors = sorted({
        anc
        for title in pages
        for anc in TierResolver.ancestors(title)
    })
    if ancestors:
        logger.info("pre-fetching %d unique ancestor pages for tier resolution...", len(ancestors))
        client.fetch_pages(ancestors, use_cache=True)

    written = usable = failed = 0
    started = time.monotonic()
    batch_size = 20

    for start in range(0, len(pages), batch_size):
        chunk = pages[start:start + batch_size]
        try:
            fetched = client.fetch_pages(chunk, use_cache=not no_cache, batch_size=batch_size)
        except Exception as exc:
            logger.error("batch fetch failed at %d: %s; falling back per page", start, exc)
            fetched = {}
            for title in chunk:
                try:
                    fetched[title] = client.fetch_page(title, use_cache=not no_cache)
                except Exception as inner:
                    logger.error("failed on %s: %s", title, inner)
                    fetched[title] = None

        for offset, title in enumerate(chunk, start=1):
            index = start + offset
            try:
                page = fetched.get(title)
                if page is None:
                    failed += 1
                    continue
                games = parser.parse(page)
                if not games:
                    continue
                result = store.upsert_games(games)
                written += result["written"]
                usable += result["usable"]
            except Exception as exc:  # keep going; one bad page must not end a backfill
                logger.error("failed on %s: %s", title, exc)
                failed += 1

        done = min(start + batch_size, len(pages))
        if done % 100 == 0 or done == len(pages):
            rate = done / max(time.monotonic() - started, 1e-6)
            remaining = (len(pages) - done) / rate if rate else 0
            logger.info(
                "%d/%d pages | %d games (%d usable) | %d failed | ~%.0fs left",
                done, len(pages), written, usable, failed, remaining,
            )

    finished_at = datetime.now().isoformat(timespec="seconds")
    unresolved = resolver.report()
    store.record_run({
        "started_at": started_at,
        "finished_at": finished_at,
        "source": "liquipedia_mediawiki",
        "pages_seen": len(pages),
        "games_written": written,
        "games_usable": usable,
        "notes": json.dumps({
            "failed_pages": failed,
            "unresolved_heroes": unresolved,
            "ambiguous_heroes": resolver.ambiguous,
            "requests": client.request_count,
            "attribution": ATTRIBUTION,
        }),
    })

    summary = store.summary()
    store.close()

    print("=" * 78)
    print("INGEST COMPLETE")
    print("=" * 78)
    print(f"  pages           {len(pages)}  ({failed} failed)")
    print(f"  games written   {written}")
    print(f"  games usable    {usable}")
    print(f"  requests        {client.request_count}")
    print(f"  total in store  {summary['total_games']} ({summary['usable_games']} usable, "
          f"{summary['usable_with_side']} with known side)")
    print(f"  by format       {summary['by_format']}")
    print(f"  usable by tier  {summary['usable_by_tier']}")
    print(f"  date range      {summary['date_range']}")
    sides = summary["side_wins"]
    total_sided = sum(sides.values())
    if total_sided:
        blue = sides.get("blue", 0)
        print(f"  side win rate   blue {blue}/{total_sided} = {blue / total_sided:.1%}")
    if unresolved:
        print(f"  UNRESOLVED HEROES {unresolved}")
    print(f"\n  {ATTRIBUTION}")
    print("=" * 78)

    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="Ingest MLBB drafts from Liquipedia")
    ap.add_argument("--discover", action="store_true", help="find all pages with draft data")
    ap.add_argument("--pages", nargs="*", help="explicit page titles")
    ap.add_argument("--limit", type=int, help="cap discovered pages")
    ap.add_argument("--no-cache", action="store_true", help="bypass the disk cache")
    ap.add_argument(
        "--incremental", action="store_true",
        help="batch-check revids and refetch only new or modified pages",
    )
    args = ap.parse_args()

    if not args.discover and not args.pages:
        ap.error("pass --discover or --pages")

    run(
        pages=args.pages, discover=args.discover, limit=args.limit,
        no_cache=args.no_cache, incremental=args.incremental,
    )


if __name__ == "__main__":
    main()
