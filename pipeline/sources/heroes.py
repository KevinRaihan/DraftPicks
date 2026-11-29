"""
Normalise Liquipedia hero slugs to canonical hero names.

Liquipedia writes heroes as lowercase slugs in match wikitext ("luoyi",
"yisunshin", "popolandkupa"), while our hero table uses display names
("Luo Yi", "Yi Sun-shin", "Popol and Kupa"). Matching them by string equality
silently drops heroes, and a dropped hero becomes a short draft that later
looks like missing data.

Resolution is by aggressive normalisation - strip everything that is not a
letter or digit, lowercase - which collapses both sides onto the same key and
handles apostrophes, spaces and hyphens without a hand-maintained table.
Genuine exceptions go in ALIASES.
"""

import re
import unicodedata
from typing import Dict, Iterable, Optional

# Local fallbacks only. The real alias table is Liquipedia's own
# Module:HeroNames, fetched into data/hero_aliases.json - see
# pipeline/sources/fetch_hero_aliases.py. Guessing these is dangerous: "nata"
# is Natalia rather than Natan, and "yi" is Yi Sun-shin rather than Yin. Both
# wrong guesses were plausible.
ALIASES: Dict[str, str] = {
    "popolkupa": "popolandkupa",
    "yinsunshin": "yisunshin",
    "changee": "change",
}

# Placeholder image names used where a hero was not recorded. These are not
# heroes and must not be reported as unresolved, or every such slot looks like
# a data error.
PLACEHOLDERS = {"transparent", "default", "tbd", "unknown", "none"}


def normalise(value: str) -> str:
    """Collapse a hero name or slug to a comparison key."""
    text = unicodedata.normalize("NFKD", value)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", text.lower())


class HeroResolver:
    """Maps Liquipedia slugs onto canonical hero names."""

    def __init__(
        self,
        canonical_names: Iterable[str],
        wiki_aliases: Optional[Dict[str, str]] = None,
    ):
        self.canonical = list(canonical_names)
        self._by_key: Dict[str, str] = {}
        for name in self.canonical:
            self._by_key[normalise(name)] = name

        # Liquipedia's own shorthand table, consulted before any heuristic.
        # Its values are canonical display names, so they resolve through the
        # same key space; an alias naming a hero we do not know is skipped
        # rather than inventing a hero.
        self._wiki: Dict[str, str] = {}
        for alias, target in (wiki_aliases or {}).items():
            canonical = self._by_key.get(normalise(target))
            if canonical is not None:
                self._wiki[normalise(alias)] = canonical
        self.unresolved: Dict[str, int] = {}
        self.ambiguous: Dict[str, list] = {}
        # Prefix results are cached separately: writing them back into
        # _by_key would add short keys that then match later prefix searches,
        # making a unique prefix look ambiguous with itself.
        self._prefix_memo: Dict[str, Optional[str]] = {}

    def resolve(self, slug: Optional[str]) -> Optional[str]:
        """Canonical name, or None if the slug is unknown or empty."""
        if not slug:
            return None
        key = normalise(slug)
        if not key:
            return None
        if key in PLACEHOLDERS:
            return None

        wiki = self._wiki.get(key)
        if wiki is not None:
            return wiki

        key = ALIASES.get(key, key)

        name = self._by_key.get(key)
        if name is not None:
            return name

        if key in self._prefix_memo:
            cached = self._prefix_memo[key]
            if cached is None:
                # Count every occurrence, not just the first, so the report
                # reflects how much data a bad slug actually costs.
                self.unresolved[slug] = self.unresolved.get(slug, 0) + 1
            return cached

        # Liquipedia editors also write prefix abbreviations - "gatot" for
        # Gatotkaca, "phove" for Phoveus, "mathil" for Mathilda. Accept a
        # prefix only when it identifies exactly one hero; an ambiguous prefix
        # such as "ali" (Alice, Alucard) stays unresolved rather than guessing.
        candidates = sorted({
            canonical for hero_key, canonical in self._by_key.items()
            if hero_key.startswith(key)
        })
        if len(candidates) == 1:
            self._prefix_memo[key] = candidates[0]
            return candidates[0]

        if len(candidates) > 1:
            self.ambiguous[slug] = candidates

        self._prefix_memo[key] = None
        self.unresolved[slug] = self.unresolved.get(slug, 0) + 1
        return None

    def report(self) -> Dict[str, int]:
        """Slugs seen that matched no canonical hero, with counts."""
        return dict(sorted(self.unresolved.items(), key=lambda kv: -kv[1]))
