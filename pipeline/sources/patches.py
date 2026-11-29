"""
Patch timeline and per-hero balance changes from Liquipedia.

Match wikitext records no patch, so the patch a game was played on has to be
recovered from its date. Liquipedia keeps one page per patch carrying an
`{{Infobox patch}}` with an ISO `release=` date, which gives an exact
date -> patch mapping rather than an arbitrary time bin.

The same pages carry `{{Herobc}}` blocks - one per hero touched, labelled
buff, nerf or adjust. That is a per-hero change event with a direction and a
date, which is a stronger signal than "this hero's win rate moved" and is
available before any game is played on the new patch.

Both are needed because the meta shifts hard: hero presence swings by 60-70
points across a year, so a model pooled over six years is averaging over
several distinct games.
"""

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Dict, Iterator, List, Optional

import requests

from pipeline.sources.contact import user_agent
from pipeline.sources.heroes import HeroResolver
from pipeline.sources.wikitext import find_templates, parse_params

logger = logging.getLogger(__name__)

API_URL = "https://liquipedia.net/mobilelegends/api.php"
# See the note in liquipedia_mw: resolved per session, not at import.
def USER_AGENT() -> str:
    return user_agent("MLBB-DraftPicks", "0.2")
QUERY_DELAY_SECONDS = 2.2
TITLES_PER_REQUEST = 40

# Liquipedia labels a change block by direction, but only on newer patches:
# roughly a third of {{Herobc}} blocks carry no `type` at all, and pages before
# ~1.9 use a different template entirely. An unlabelled change is recorded as
# 'unknown', never as 'adjust' - claiming the wiki called something an
# adjustment when it said nothing is fabricated data.
#
# The direction is the weaker half of this anyway. "This hero was touched on
# this patch" is the field the model uses, and it is available everywhere.
CHANGE_KINDS = {"buff", "nerf", "revamp", "rework", "new", "adjust"}
UNKNOWN_KIND = "unknown"

# Section headings under which an inline {{Hic|hero=}} list names heroes that
# were changed. Harvesting Hic anywhere on the page would also collect hero
# mentions from item and battlefield notes.
HERO_SECTION = re.compile(r"^=+\s*'*(?:[IVX]+\.?)?'*\s*Hero Adjustments", re.M | re.I)
ANY_SECTION = re.compile(r"^==[^=]", re.M)


@dataclass
class Patch:
    """One patch: its version, release date and place in the chain."""

    version: str
    page: str
    release: Optional[str] = None
    previous: Optional[str] = None
    next: Optional[str] = None
    changes: List["HeroChange"] = field(default_factory=list)


@dataclass
class HeroChange:
    """One hero touched by one patch."""

    patch: str
    hero: str
    kind: str
    note: Optional[str] = None


def _clean(value: Optional[str]) -> Optional[str]:
    """Strip wiki markup down to plain text, or None if nothing is left."""
    if value is None:
        return None
    text = re.sub(r"\[\[([^\]|]*\|)?([^\]]*)\]\]", r"\2", value)
    text = re.sub(r"\{\{[^{}]*\}\}", " ", text)
    text = re.sub(r"'''?", "", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


_RELEASE_PATTERNS = (
    "%Y-%m-%d",
    "%B %d, %Y",
    "%B %d,%Y",
    "%d %B %Y",
)


def _parse_release(value: Optional[str]) -> Optional[str]:
    """Normalise a release date to ISO, or None when it is not a date."""
    from datetime import datetime

    text = _clean(value)
    if not text:
        return None
    for pattern in _RELEASE_PATTERNS:
        try:
            return datetime.strptime(text, pattern).strftime("%Y-%m-%d")
        except ValueError:
            continue
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return match.group(0)
    logger.warning("unparsed patch release date: %r", text)
    return None


def _version_from_title(title: str) -> str:
    """'Patch Notes 1.5.24B' and 'Patch 1.5.24B' both name version 1.5.24B."""
    return re.sub(r"^Patch(\s+Notes)?\s+", "", title).strip()


class PatchClient:
    """Rate-limited reader for the patch namespace."""

    def __init__(self, query_delay: float = QUERY_DELAY_SECONDS):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": USER_AGENT(),
            "Accept-Encoding": "gzip",
        })
        self.query_delay = query_delay
        self._last_request = 0.0
        self.request_count = 0

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.query_delay:
            time.sleep(self.query_delay - elapsed)
        self._last_request = time.monotonic()

    def _get(self, params: Dict[str, str]) -> Dict:
        self._throttle()
        params = dict(params, format="json", formatversion="2")
        response = self.session.get(API_URL, params=params, timeout=60)
        response.raise_for_status()
        self.request_count += 1
        return response.json()

    def list_patch_pages(self) -> List[str]:
        """Every page whose title starts with 'Patch '."""
        titles: List[str] = []
        cont: Optional[str] = None
        while True:
            params = {
                "action": "query",
                "list": "allpages",
                "apprefix": "Patch ",
                "apnamespace": "0",
                "aplimit": "500",
            }
            if cont:
                params["apcontinue"] = cont
            payload = self._get(params)
            titles.extend(p["title"] for p in payload["query"]["allpages"])
            cont = payload.get("continue", {}).get("apcontinue")
            if not cont:
                return titles

    def fetch_contents(self, titles: List[str]) -> Iterator[Dict[str, str]]:
        """Yield {'title', 'content'} in batches, skipping missing pages."""
        for start in range(0, len(titles), TITLES_PER_REQUEST):
            batch = titles[start:start + TITLES_PER_REQUEST]
            payload = self._get({
                "action": "query",
                "prop": "revisions",
                "rvprop": "content",
                "rvslots": "main",
                "titles": "|".join(batch),
            })
            for page in payload.get("query", {}).get("pages", []):
                revisions = page.get("revisions")
                if not revisions:
                    continue
                content = revisions[0].get("slots", {}).get("main", {}).get("content")
                if content:
                    yield {"title": page["title"], "content": content}


def parse_patch_page(title: str, content: str, resolver: HeroResolver) -> Optional[Patch]:
    """
    Read one patch page into a Patch, or None when it carries no infobox.

    Redirect stubs and index pages match the title prefix but have no
    `{{Infobox patch}}`; they are skipped rather than stored as dateless
    patches that would then swallow games in the date lookup.
    """
    infobox = next(find_templates(content, "Infobox patch"), None)
    if infobox is None:
        return None

    params = parse_params(infobox[1])
    version = _clean(params.get("name")) or _version_from_title(title)
    version = _version_from_title(version)

    patch = Patch(
        version=version,
        page=title,
        release=_parse_release(params.get("release")),
        previous=_clean(params.get("previous")),
        next=_clean(params.get("next")),
    )

    seen_heroes = set()
    for template_name in ("Herobc", "Herobc/New"):
        for _, body in find_templates(content, template_name):
            fields = parse_params(body)
            raw_hero = _clean(fields.get("hero"))
            if not raw_hero:
                continue
            hero = resolver.resolve(raw_hero)
            if not hero:
                logger.warning("%s: unresolved hero in change block: %r", title, raw_hero)
                continue
            if hero in seen_heroes:
                continue
            seen_heroes.add(hero)
            raw_kind = (_clean(fields.get("type")) or "").lower()
            kind = raw_kind if raw_kind in CHANGE_KINDS else UNKNOWN_KIND
            patch.changes.append(
                HeroChange(patch=version, hero=hero, kind=kind, note=_clean(fields.get("note")))
            )

    _harvest_inline_heroes(patch, content, resolver)
    return patch


def _hero_adjustment_section(content: str) -> Optional[str]:
    """The 'Hero Adjustments' section body, or None when the page has none."""
    match = HERO_SECTION.search(content)
    if not match:
        return None
    # Start after the heading's own line, or the trailing '==' of the heading
    # itself is read as the start of the next section and the body comes back
    # empty.
    line_end = content.find("\n", match.end())
    if line_end == -1:
        return None
    rest = content[line_end + 1:]
    following = ANY_SECTION.search(rest)
    return rest[:following.start()] if following else rest


def _harvest_inline_heroes(patch: Patch, content: str, resolver: HeroResolver) -> None:
    """
    Add heroes named only by an inline {{Hic|hero=}} list.

    Older patch pages (and newer stubs whose detail is "To be added") record
    hero changes as a sentence of hero icons rather than {{Herobc}} blocks.
    Those still tell us which heroes were touched, which is what the model
    consumes; the direction is unavailable, so the kind stays 'unknown'.
    """
    section = _hero_adjustment_section(content)
    if not section:
        return

    already = {change.hero for change in patch.changes}
    for _, body in find_templates(section, "Hic"):
        raw_hero = _clean(parse_params(body).get("hero"))
        if not raw_hero:
            continue
        hero = resolver.resolve(raw_hero)
        if hero and hero not in already:
            already.add(hero)
            patch.changes.append(
                HeroChange(patch=patch.version, hero=hero, kind=UNKNOWN_KIND)
            )


def collect_patches(resolver: HeroResolver, client: Optional[PatchClient] = None) -> List[Patch]:
    """Fetch and parse every patch page, newest release last."""
    client = client or PatchClient()
    titles = client.list_patch_pages()
    logger.info("found %d candidate patch pages", len(titles))

    patches: Dict[str, Patch] = {}
    for page in client.fetch_contents(titles):
        parsed = parse_patch_page(page["title"], page["content"], resolver)
        if parsed is None:
            continue
        # 'Patch 1.5.24B' and 'Patch Notes 1.5.24B' describe one patch. Keep
        # whichever carries a release date, preferring the first seen.
        existing = patches.get(parsed.version)
        if existing is None or (existing.release is None and parsed.release):
            patches[parsed.version] = parsed

    ordered = sorted(patches.values(), key=lambda p: (p.release is None, p.release or ""))
    dated = sum(1 for p in ordered if p.release)
    logger.info(
        "parsed %d patches (%d dated), %d hero change records",
        len(ordered), dated, sum(len(p.changes) for p in ordered),
    )
    return ordered
