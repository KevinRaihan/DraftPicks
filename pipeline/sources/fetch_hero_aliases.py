"""
Fetch Liquipedia's own hero alias table.

Liquipedia editors write heroes as shorthand in match templates - "paq",
"nata", "jh", "hc". Guessing what these mean is how you silently attribute a
game to the wrong hero: "nata" is Natalia, not Natan, and "yi" is Luo Yi, not
Yin. Both would have been plausible guesses and both would have been wrong.

Module:HeroNames is the mapping the wiki itself uses to render those templates,
so it is authoritative. This fetches it and writes a JSON alias table.

Usage:
    python -m pipeline.sources.fetch_hero_aliases
"""

import json
import logging
import re
from pathlib import Path
from typing import Dict

import requests

from pipeline.config import DATA_DIR
from pipeline.sources.liquipedia_mw import API_URL, USER_AGENT

logger = logging.getLogger(__name__)

ALIAS_PATH = DATA_DIR / "hero_aliases.json"
MODULE_TITLE = "Module:HeroNames"

# ['key'] = 'Value',  with Lua backslash escapes inside either side.
ENTRY = re.compile(r"\[\s*'((?:[^'\\]|\\.)*)'\s*\]\s*=\s*'((?:[^'\\]|\\.)*)'")


def _unescape(value: str) -> str:
    return value.replace("\\'", "'").replace('\\"', '"').replace("\\\\", "\\")


def parse_module(source: str) -> Dict[str, str]:
    return {
        _unescape(key).strip().lower(): _unescape(name).strip()
        for key, name in ENTRY.findall(source)
    }


def fetch(path: Path = ALIAS_PATH) -> Dict[str, str]:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT(), "Accept-Encoding": "gzip"})
    response = session.get(
        API_URL,
        params={
            "action": "query", "prop": "revisions", "rvprop": "content",
            "rvslots": "main", "titles": MODULE_TITLE,
            "format": "json", "formatversion": "2",
        },
        timeout=60,
    )
    response.raise_for_status()
    page = response.json()["query"]["pages"][0]
    if page.get("missing"):
        raise RuntimeError(f"{MODULE_TITLE} not found")

    aliases = parse_module(page["revisions"][0]["slots"]["main"]["content"])
    if len(aliases) < 100:
        raise RuntimeError(f"only {len(aliases)} aliases parsed; module format may have changed")

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(
            {
                "source": f"https://liquipedia.net/mobilelegends/{MODULE_TITLE}",
                "licence": "CC-BY-SA 3.0",
                "count": len(aliases),
                "aliases": dict(sorted(aliases.items())),
            },
            handle,
            indent=2,
            ensure_ascii=False,
        )
    logger.info("wrote %d aliases to %s", len(aliases), path)
    return aliases


def load(path: Path = ALIAS_PATH) -> Dict[str, str]:
    """Aliases from disk, or an empty mapping if not fetched yet."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle).get("aliases", {})


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    table = fetch()
    print(f"{len(table)} aliases written to {ALIAS_PATH}")
    for probe in ("nata", "jh", "hc", "js", "val", "yi", "paq", "rora", "yss"):
        print(f"  {probe:6} -> {table.get(probe)}")
