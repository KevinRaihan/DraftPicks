"""
Liquipedia MediaWiki source.

Liquipedia's v3 LiquipediaDB API is enterprise-only, and their terms forbid
automated access to generated HTML pages, so scraping is not an option. The
MediaWiki API is free and permitted; this reads tournament page wikitext and
parses the Match/Map templates that carry drafts.

Terms we are bound by (https://liquipedia.net/api-terms-of-use):
  - 1 request per 2 seconds for action=query, 1 per 30 seconds for action=parse
  - a User-Agent identifying the project with contact details
  - gzip support and connection reuse
  - CC-BY-SA 3.0 attribution wherever the data is shown

See docs/06-decisions/ADR-0003-Liquipedia-MediaWiki-Not-Scraping.md.
"""

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterator, List, Optional

import requests

from pipeline.sources.contact import user_agent
from pipeline.sources.wikitext import find_templates, parse_params
from pipeline.sources.heroes import HeroResolver, PLACEHOLDERS, normalise

logger = logging.getLogger(__name__)


def normalise_is_meaningful(raw: str) -> bool:
    """A slug worth reporting as unresolved - not a placeholder or blank."""
    key = normalise(raw)
    return bool(key) and key not in PLACEHOLDERS

API_URL = "https://liquipedia.net/mobilelegends/api.php"
# Built per-session rather than held as a module constant: the contact address
# is read from the environment, and importing this module must not fail just
# because someone without a Liquipedia contact wants to read the parser.
def USER_AGENT() -> str:
    return user_agent("MLBBDraftRecommender", "2.0")

QUERY_DELAY_SECONDS = 2.0
PARSE_DELAY_SECONDS = 30.0

ATTRIBUTION = (
    "Match data from Liquipedia, licensed CC-BY-SA 3.0. "
    "https://liquipedia.net/mobilelegends/"
)


@dataclass
class Game:
    """One game of a series, with sides resolved."""

    source: str
    source_page: str
    source_revid: int
    fetched_at: str

    tournament: str
    date: Optional[str]
    series_id: str
    game_number: int
    best_of: Optional[int]

    team1: Optional[str]
    team2: Optional[str]
    winner_team: Optional[int]          # 1 | 2 - always known when the game finished
    blue_team_index: Optional[int]      # 1 | 2 | None when the page records no side

    team1_picks: List[str] = field(default_factory=list)
    team2_picks: List[str] = field(default_factory=list)
    team1_bans: List[str] = field(default_factory=list)
    team2_bans: List[str] = field(default_factory=list)

    duration_seconds: Optional[int] = None
    mvp: Optional[str] = None
    draft_format: str = "unknown"
    tier: Optional[int] = None
    issues: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return asdict(self)


def _parse_duration(value: Optional[str]) -> Optional[int]:
    """'13:13' -> 793 seconds."""
    if not value:
        return None
    match = re.fullmatch(r"\s*(\d+):(\d{1,2})\s*", value)
    if not match:
        return None
    return int(match.group(1)) * 60 + int(match.group(2))


MONTHS = {
    m.lower(): i
    for i, m in enumerate(
        ["January", "February", "March", "April", "May", "June", "July",
         "August", "September", "October", "November", "December"], start=1
    )
}
# "March 8,2024 - 15:00", "March 8, 2024", "2024-03-08 15:00". Editors are
# inconsistent about the space after the comma, and requiring one silently
# dropped the date on 27% of games - which then sorted to the end of a
# chronological split and became the test set.
_TEXT_DATE = re.compile(
    r"([A-Za-z]+)\s+(\d{1,2})\s*,\s*(\d{4})"
    r"(?:\s*[-,]\s*(\d{1,2}):(\d{2}))?"
)
_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2}))?")


def _parse_date(value: Optional[str]) -> Optional[str]:
    """
    Normalise a Liquipedia date to 'YYYY-MM-DD HH:MM'.

    Timezone abbreviations are stripped rather than applied: Liquipedia uses
    local tournament time, and day-level resolution is all that temporal splits
    and recency weighting need.
    """
    if not value:
        return None
    cleaned = re.sub(r"\{\{[^}]*\}\}", " ", value)
    cleaned = cleaned.replace("&nbsp;", " ").strip()

    match = _ISO_DATE.search(cleaned)
    if match:
        year, month, day, hour, minute = match.groups()
        return f"{year}-{month}-{day} {hour or '00':0>2}:{minute or '00'}"

    match = _TEXT_DATE.search(cleaned)
    if match:
        name, day, year, hour, minute = match.groups()
        month = MONTHS.get(name.lower())
        if month:
            return (f"{int(year):04d}-{month:02d}-{int(day):02d} "
                    f"{int(hour or 0):02d}:{int(minute or 0):02d}")
    return None


def _page_tier(content: str) -> Optional[int]:
    """
    Liquipedia tier declared on this page, if any.

    1 is S-Tier (M-series, MSC), 2 A-Tier (MPL), rising numbers for lower
    tiers. Recorded rather than filtered on: low-tier games are a different
    meta, but they are also evidence, so the decision of what to train on
    belongs to the model, not the ingest.

    Most pages carrying draft data do **not** declare it - see TierResolver.
    """
    match = re.search(r"\|\s*liquipediatier\s*=\s*(\d+)", content)
    return int(match.group(1)) if match else None


class TierResolver:
    """
    Tier for a page, falling back to its ancestors.

    Games live on subpages - "MSC/2026/Group Stage", "MPL/Indonesia/Season
    17/Playoffs" - and those subpages declare no tier. It is set once on the
    parent tournament page ("MSC/2026" is tier 1, "MPL/Indonesia/Season 17" is
    tier 2) and inherited through the tab templates, which are expanded at
    render time and so are invisible to a wikitext reader.

    Reading only the page in front of us therefore lost the tier for the
    largest tournaments in the game. 6,054 usable games - MSC, MPL, MDL, MCT,
    the 2026 season almost in its entirety - were stored with a NULL tier, and
    every `max_tier` filter silently dropped them.

    Ancestors are walked nearest-first and cached, including negative results,
    so a backfill of 193 subpages costs about five requests.
    """

    def __init__(self, client: "LiquipediaMediaWikiClient"):
        self.client = client
        self._cache: Dict[str, Optional[int]] = {}

    @staticmethod
    def ancestors(title: str) -> List[str]:
        """Ancestor titles, nearest first: A/B/C -> ['A/B', 'A']."""
        parts = title.split("/")
        return ["/".join(parts[:i]) for i in range(len(parts) - 1, 0, -1)]

    def resolve(self, title: str, content: Optional[str] = None) -> Optional[int]:
        """The page's own tier, else the nearest ancestor's, else None."""
        if content is not None:
            own = _page_tier(content)
            if own is not None:
                return own

        for ancestor in self.ancestors(title):
            if ancestor in self._cache:
                tier = self._cache[ancestor]
            else:
                page = self.client.fetch_page(ancestor)
                tier = _page_tier(page["content"]) if page else None
                self._cache[ancestor] = tier
            if tier is not None:
                return tier

        return None


def _team_name(raw: Optional[str]) -> Optional[str]:
    """'{{TeamOpponent|rrq hoshi}}' -> 'rrq hoshi'."""
    if not raw:
        return None
    for _, body in find_templates(raw, "TeamOpponent"):
        params = parse_params(body)
        name = params.get("1") or params.get("template")
        if name:
            return name.strip()
    stripped = re.sub(r"\{\{|\}\}", "", raw).strip()
    return stripped or None


class LiquipediaMediaWikiClient:
    """Rate-limited, disk-cached MediaWiki reader."""

    def __init__(
        self,
        cache_dir: Optional[Path] = None,
        query_delay: float = QUERY_DELAY_SECONDS,
        session: Optional[requests.Session] = None,
    ):
        if session is not None:
            self.session = session
        else:
            self.session = requests.Session()
            self.session.headers.update({
                "User-Agent": USER_AGENT(),
                "Accept-Encoding": "gzip",
            })
        self.query_delay = query_delay
        self.cache_dir = cache_dir
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._last_request = 0.0
        self.request_count = 0

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.query_delay:
            time.sleep(self.query_delay - elapsed)
        self._last_request = time.monotonic()

    def _cache_path(self, title: str) -> Optional[Path]:
        if not self.cache_dir:
            return None
        digest = hashlib.sha256(title.encode("utf-8")).hexdigest()[:16]
        return self.cache_dir / f"{digest}.json"

    def discover_draft_pages(self, limit: Optional[int] = None) -> List[str]:
        """
        Every page whose wikitext contains draft data.

        Searching for the `t1h1` parameter finds exactly the pages carrying
        hero picks, which is far more precise than walking tournament
        categories: it skips tournaments with no draft records and picks up
        subpages (group stages, playoffs) that the category listing misses.
        """
        titles: List[str] = []
        offset = 0

        while True:
            self._throttle()
            response = self.session.get(
                API_URL,
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": 'insource:"t1h1"',
                    "srlimit": 500,
                    "sroffset": offset,
                    "srprop": "",
                    "srnamespace": 0,
                    "format": "json",
                    "formatversion": "2",
                },
                timeout=60,
            )
            response.raise_for_status()
            self.request_count += 1
            payload = response.json()

            batch = [hit["title"] for hit in payload.get("query", {}).get("search", [])]
            titles.extend(batch)
            logger.info("discovered %d draft pages so far", len(titles))

            if limit and len(titles) >= limit:
                return titles[:limit]

            continuation = payload.get("continue", {}).get("sroffset")
            if continuation is None or not batch:
                return titles
            offset = continuation

    def fetch_revids(
        self, titles: List[str], batch_size: int = 50
    ) -> Dict[str, Optional[int]]:
        """Batch-query current revision ids via action=query&prop=info."""
        revids: Dict[str, Optional[int]] = {}
        for start in range(0, len(titles), batch_size):
            chunk = titles[start:start + batch_size]
            if not chunk:
                continue
            self._throttle()
            response = self.session.get(
                API_URL,
                params={
                    "action": "query",
                    "prop": "info",
                    "titles": "|".join(chunk),
                    "format": "json",
                    "formatversion": "2",
                },
                timeout=60,
            )
            response.raise_for_status()
            self.request_count += 1
            query = response.json().get("query", {})
            normalized = {
                entry["to"]: entry["from"]
                for entry in query.get("normalized", [])
            }
            for page in query.get("pages", []):
                title = page["title"]
                revid = None if page.get("missing") else page.get("lastrevid")
                revids[title] = revid
                original = normalized.get(title)
                if original:
                    revids[original] = revid
        return revids

    def fetch_page(self, title: str, use_cache: bool = True) -> Optional[Dict]:
        """
        Return {'title', 'revid', 'content'} for a page, or None if missing.

        Cached by page title and keyed on revid, so re-runs cost nothing and a
        backfill can be resumed without re-fetching.
        """
        cache_path = self._cache_path(title)
        if use_cache and cache_path and cache_path.exists():
            with cache_path.open(encoding="utf-8") as handle:
                return json.load(handle)

        self._throttle()
        response = self.session.get(
            API_URL,
            params={
                "action": "query",
                "prop": "revisions",
                "rvprop": "content|ids|timestamp",
                "rvslots": "main",
                "titles": title,
                "format": "json",
                "formatversion": "2",
            },
            timeout=60,
        )
        response.raise_for_status()
        self.request_count += 1

        pages = response.json().get("query", {}).get("pages", [])
        if not pages or pages[0].get("missing"):
            logger.warning("page not found: %s", title)
            return None

        page = pages[0]
        revision = page["revisions"][0]
        record = {
            "title": page["title"],
            "revid": revision["revid"],
            "content": revision["slots"]["main"]["content"],
        }

        if cache_path:
            with cache_path.open("w", encoding="utf-8") as handle:
                json.dump(record, handle)

        return record

    def fetch_pages(
        self, titles: List[str], use_cache: bool = True, batch_size: int = 20
    ) -> Dict[str, Optional[Dict]]:
        """Batch-fetch page revisions via action=query&prop=revisions."""
        results: Dict[str, Optional[Dict]] = {}
        missing_from_cache: List[str] = []

        for title in titles:
            cache_path = self._cache_path(title)
            if use_cache and cache_path and cache_path.exists():
                with cache_path.open(encoding="utf-8") as handle:
                    results[title] = json.load(handle)
            else:
                missing_from_cache.append(title)

        for start in range(0, len(missing_from_cache), batch_size):
            chunk = missing_from_cache[start:start + batch_size]
            if not chunk:
                continue
            pending_chunk = list(chunk)
            while pending_chunk:
                self._throttle()
                response = self.session.get(
                    API_URL,
                    params={
                        "action": "query",
                        "prop": "revisions",
                        "rvprop": "content|ids|timestamp",
                        "rvslots": "main",
                        "titles": "|".join(pending_chunk),
                        "format": "json",
                        "formatversion": "2",
                    },
                    timeout=60,
                )
                response.raise_for_status()
                self.request_count += 1
                query = response.json().get("query", {})
                normalized = {
                    entry["to"]: entry["from"]
                    for entry in query.get("normalized", [])
                }
                resolved_now = set()
                for page in query.get("pages", []):
                    title = page["title"]
                    orig = normalized.get(title, title)
                    if page.get("missing"):
                        results[title] = None
                        results[orig] = None
                        resolved_now.add(orig)
                        resolved_now.add(title)
                        continue
                    revisions = page.get("revisions")
                    if not revisions:
                        continue
                    revision = revisions[0]
                    content = revision.get("slots", {}).get("main", {}).get("content")
                    if content is None:
                        continue
                    record = {
                        "title": title,
                        "revid": revision["revid"],
                        "content": content,
                    }
                    for key in {title, orig}:
                        results[key] = record
                        resolved_now.add(key)
                        cpath = self._cache_path(key)
                        if cpath:
                            with cpath.open("w", encoding="utf-8") as handle:
                                json.dump(record, handle)

                remaining = [t for t in pending_chunk if t not in resolved_now]
                if len(remaining) == len(pending_chunk):
                    # Avoid infinite loop on pages that return no revisions; fall back singly.
                    for t in remaining:
                        results[t] = self.fetch_page(t, use_cache=False)
                    break
                pending_chunk = remaining

        return results


class TournamentPageParser:
    """Turns one tournament page's wikitext into Game records."""

    def __init__(self, resolver: HeroResolver, tiers: Optional[TierResolver] = None):
        self.resolver = resolver
        # Optional so the parser stays usable offline; without it, subpages
        # keep the NULL tier they declare.
        self.tiers = tiers

    def parse(self, page: Dict, tournament: Optional[str] = None) -> List[Game]:
        title = page["title"]
        tournament = tournament or title
        fetched_at = datetime.now().isoformat(timespec="seconds")
        tier = (
            self.tiers.resolve(title, page["content"]) if self.tiers
            else _page_tier(page["content"])
        )
        games: List[Game] = []

        for series_index, (match_text, match_body) in enumerate(
            find_templates(page["content"], "Match"), start=1
        ):
            match_params = parse_params(match_body)
            team1 = _team_name(match_params.get("opponent1"))
            team2 = _team_name(match_params.get("opponent2"))
            date = _parse_date(match_params.get("date"))
            best_of = match_params.get("bestof")
            series_id = f"{title}#M{series_index}"

            for game_number, (_, map_body) in enumerate(
                find_templates(match_text, "Map"), start=1
            ):
                game = self._parse_map(
                    map_params=parse_params(map_body),
                    title=title,
                    revid=page["revid"],
                    fetched_at=fetched_at,
                    tournament=tournament,
                    date=date,
                    series_id=series_id,
                    game_number=game_number,
                    best_of=int(best_of) if best_of and best_of.isdigit() else None,
                    team1=team1,
                    team2=team2,
                    mvp=match_params.get("mvp"),
                    tier=tier,
                )
                if game is not None:
                    games.append(game)

        return games

    def _parse_map(
        self,
        map_params: Dict[str, str],
        title: str,
        revid: int,
        fetched_at: str,
        tournament: str,
        date: Optional[str],
        series_id: str,
        game_number: int,
        best_of: Optional[int],
        team1: Optional[str],
        team2: Optional[str],
        mvp: Optional[str],
        tier: Optional[int],
    ) -> Optional[Game]:
        # Unplayed games in a best-of series.
        if map_params.get("finished", "").lower() in {"skip", "false"}:
            return None
        if not any(f"t{t}h{i}" in map_params for t in (1, 2) for i in range(1, 6)):
            return None

        issues: List[str] = []

        def heroes(team_index: int, kind: str) -> List[str]:
            resolved = []
            for slot in range(1, 6):
                raw = map_params.get(f"t{team_index}{kind}{slot}")
                name = self.resolver.resolve(raw)
                if raw and name is None and normalise_is_meaningful(raw):
                    issues.append(f"unresolved hero {raw!r}")
                if name:
                    resolved.append(name)
            return resolved

        team1_picks = heroes(1, "h")
        team2_picks = heroes(2, "h")
        team1_bans = heroes(1, "b")
        team2_bans = heroes(2, "b")

        # Sides swap between games of a series, so they must be read rather
        # than inferred from opponent order - that was the v1.x bug. When the
        # page records no side at all (common on older and smaller tournaments)
        # the draft is still perfectly good evidence for hero strength, synergy
        # and counters; only the side term is unknowable. Keep the game, record
        # the side as unknown, and let the loader decide.
        side1 = (map_params.get("team1side") or "").strip().lower()
        side2 = (map_params.get("team2side") or "").strip().lower()
        if side1 in {"blue", "red"} and side2 in {"blue", "red"} and side1 != side2:
            blue_team_index = 1 if side1 == "blue" else 2
        else:
            blue_team_index = None
            if side1 or side2:
                issues.append(f"contradictory sides ({side1!r}, {side2!r})")

        winner_raw = (map_params.get("winner") or "").strip()
        winner_team = int(winner_raw) if winner_raw in {"1", "2"} else None
        if winner_team is None:
            issues.append(f"unusable winner {winner_raw!r}")

        if len(team1_bans) == 5 and len(team2_bans) == 5:
            draft_format = "tournament_10ban"
        elif len(team1_bans) == 3 and len(team2_bans) == 3:
            draft_format = "regional_6ban"
        elif not team1_bans and not team2_bans:
            draft_format = "no_ban_data"
        else:
            draft_format = "partial_ban_data"

        if len(team1_picks) != 5 or len(team2_picks) != 5:
            issues.append(
                f"incomplete picks ({len(team1_picks)}, {len(team2_picks)})"
            )

        return Game(
            source="liquipedia_mediawiki",
            source_page=title,
            source_revid=revid,
            fetched_at=fetched_at,
            tournament=tournament,
            date=date,
            series_id=series_id,
            game_number=game_number,
            best_of=best_of,
            team1=team1,
            team2=team2,
            winner_team=winner_team,
            blue_team_index=blue_team_index,
            team1_picks=team1_picks,
            team2_picks=team2_picks,
            team1_bans=team1_bans,
            team2_bans=team2_bans,
            duration_seconds=_parse_duration(map_params.get("length")),
            mvp=(mvp or None) if game_number == 1 else None,
            draft_format=draft_format,
            tier=tier,
            issues=issues,
        )
