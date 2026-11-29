"""
Serves patch-window meta statistics to the console.

Thin wrapper over pipeline.meta. Held separately from the rating service
because it has a different cost profile: the engine is small matrices held
permanently, while this reads ~30k rows and is only touched when a meta view
is open. Windows are cached by patch count, since the console asks for the
same one repeatedly.
"""

import logging
import sys
import threading
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# pipeline.meta lives at the repo root; see the note in rating_service.
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

DEFAULT_PATCHES = 8
MIN_GAMES_PER_PATCH = 20


class MetaService:
    def __init__(self, warm: bool = True, db_path: Optional[Path] = None):
        self._lock = threading.Lock()
        self._cache: Dict[tuple, Dict] = {}
        self.db_path = db_path
        self.error: Optional[str] = None
        if warm:
            self.warm()

    def _db_kwargs(self) -> Dict:
        return {"db_path": self.db_path} if self.db_path is not None else {}

    def warm(self) -> None:
        """
        Load the corpus in the background at startup.

        The first call costs about nine seconds - 30k rows read and sides
        derived - and every later one costs two milliseconds. Paying that on
        the user's first draft action means the interface hangs the first time
        it is touched, which is the worst possible moment. A daemon thread
        pays it while nobody is waiting, and any request that arrives first
        simply blocks on the same lock it would have anyway.
        """

        def _load():
            try:
                self.window(DEFAULT_PATCHES)
                self.tempo(DEFAULT_PATCHES)
                logger.info("meta cache warm")
            except Exception as exc:
                logger.warning("meta warm-up failed, will load on demand: %s", exc)

        threading.Thread(target=_load, name="meta-warm", daemon=True).start()

    def window(self, patches: int = DEFAULT_PATCHES) -> Dict:
        """
        Per-hero presence, pick, ban and win rate over the last N played patches.

        Patches with no games are skipped when counting, so asking for eight
        does not silently return three empty ones - see pipeline/meta.py.
        """
        key = ("window", patches)
        if key in self._cache:
            return self._cache[key]

        with self._lock:
            if key in self._cache:
                return self._cache[key]
            try:
                from pipeline.meta import hero_meta, recent_patches, window_games

                db_kw = self._db_kwargs()
                versions = recent_patches(patches, min_games=MIN_GAMES_PER_PATCH, **db_kw)
                games = window_games(patches=versions, **db_kw)
                rows = [h.as_dict() for h in hero_meta(games)]
                payload = {
                    "patches": versions,
                    "patch_from": versions[0] if versions else None,
                    "patch_to": versions[-1] if versions else None,
                    "games": len(games),
                    "heroes": rows,
                }
                self._cache[key] = payload
                return payload
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {exc}"
                logger.error("meta window failed: %s", exc)
                # An empty window renders as an empty state rather than as
                # fabricated zeroes; see ADR-0007.
                return {"patches": [], "games": 0, "heroes": [], "error": self.error}

    def book(self, patches: int = DEFAULT_PATCHES) -> Dict:
        """
        The opening book for the current window: what gets banned first.

        Cached like every other window query. The window is the owner's to
        choose - a three-patch book is the current meta and a twenty-patch book
        is the season, and they disagree about most of the list.
        """
        key = ("book", patches)
        if key in self._cache:
            return self._cache[key]

        with self._lock:
            if key in self._cache:
                return self._cache[key]
            try:
                from pipeline.meta import book_move, recent_patches, window_games

                db_kw = self._db_kwargs()
                versions = recent_patches(patches, min_games=MIN_GAMES_PER_PATCH, **db_kw)
                payload = book_move(window_games(patches=versions, **db_kw))
                payload["patches"] = versions
                payload["patch_from"] = versions[0] if versions else None
                payload["patch_to"] = versions[-1] if versions else None
                self._cache[key] = payload
                return payload
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {exc}"
                logger.error("book failed: %s", exc)
                return {"available": False, "games": 0, "heroes": [],
                        "patches": [], "error": self.error}

    def ban_signals(self, patches: int = DEFAULT_PATCHES) -> Dict:
        """
        Within-patch opening-ban tells: which picks a team's ban_1 hero
        historically signals, cached by patch window.
        """
        window_n = max(patches, DEFAULT_PATCHES)
        key = ("ban_signals", window_n)
        if key in self._cache:
            return self._cache[key]

        with self._lock:
            if key in self._cache:
                return self._cache[key]
            try:
                from pipeline.meta import ban_signals, recent_patches, window_games

                db_kw = self._db_kwargs()
                versions = recent_patches(window_n, min_games=MIN_GAMES_PER_PATCH, **db_kw)
                payload = ban_signals(window_games(patches=versions, **db_kw))
                payload["patches"] = versions
                payload["patch_from"] = versions[0] if versions else None
                payload["patch_to"] = versions[-1] if versions else None
                self._cache[key] = payload
                return payload
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {exc}"
                logger.error("ban signals failed: %s", exc)
                return {"available": False, "games": 0, "by_ban": {},
                        "patches": [], "error": self.error}

    def role_rates(self, patches: int = DEFAULT_PATCHES) -> Dict:
        """{role: {hero: share of that role's picks}} over the window."""
        key = ("role_rates", patches)
        if key in self._cache:
            return self._cache[key]
        with self._lock:
            if key in self._cache:
                return self._cache[key]
            try:
                from pipeline.meta import recent_patches, role_pick_rates, window_games

                db_kw = self._db_kwargs()
                versions = recent_patches(patches, min_games=MIN_GAMES_PER_PATCH, **db_kw)
                rates = role_pick_rates(window_games(patches=versions, **db_kw))
                self._cache[key] = rates
                return rates
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {exc}"
                logger.error("role rates failed: %s", exc)
                return {}

    def trend(self, heroes: List[str], patches: int = DEFAULT_PATCHES) -> Dict:
        """Presence per patch for named heroes, oldest first, for sparklines."""
        try:
            from pipeline.meta import recent_patches, window_games

            db_kw = self._db_kwargs()
            versions = recent_patches(patches, min_games=MIN_GAMES_PER_PATCH, **db_kw)
            games = window_games(patches=versions, **db_kw)
            wanted = set(heroes)
            series: Dict[str, List[Optional[float]]] = {h: [] for h in heroes}

            for version in versions:
                subset = games[games["patch"] == version]
                total = len(subset)
                if total < 10:
                    # Too few games to quote a rate. None, not zero - a gap in
                    # the record is not an absence from the meta.
                    for hero in heroes:
                        series[hero].append(None)
                    continue

                counts = {h: 0 for h in heroes}
                for row in subset.itertuples(index=False):
                    present = (
                        set(row.team1_picks) | set(row.team2_picks)
                        | set(row.team1_bans) | set(row.team2_bans)
                    ) & wanted
                    for hero in present:
                        counts[hero] += 1
                for hero in heroes:
                    series[hero].append(round(counts[hero] / total, 4))

            return {"patches": versions, "series": series}
        except Exception as exc:
            logger.error("meta trend failed: %s", exc)
            return {"patches": [], "series": {}, "error": str(exc)}

    def tempo(self, patches: int = DEFAULT_PATCHES) -> Dict:
        """
        Per-hero win rate in short versus long games.

        The honest half of the composition bars a broadcast shows. Their
        numbers are a vendor lookup - instant, clean 0-10, no public feed
        carries what they would need. This is measured: 99.5% of games record
        a duration, so short-game and long-game win rates are directly
        observable.
        """
        key = ("tempo", patches)
        if key in self._cache:
            return self._cache[key]

        with self._lock:
            if key in self._cache:
                return self._cache[key]
            try:
                from pipeline.meta import recent_patches, window_games
                from pipeline.tempo import tempo_table

                db_kw = self._db_kwargs()
                versions = recent_patches(patches, min_games=MIN_GAMES_PER_PATCH, **db_kw)
                table = tempo_table(window_games(patches=versions, **db_kw))
                table["patches"] = versions
                self._cache[key] = table
                return table
            except Exception as exc:
                logger.error("tempo failed: %s", exc)
                return {"heroes": [], "games": 0, "error": str(exc)}

    def composition(self, blue: List[str], red: List[str],
                    patches: int = DEFAULT_PATCHES) -> Dict:
        """Both lineups' early and late standing, with coverage stated."""
        from pipeline.tempo import lineup_tempo

        table = self.tempo(patches)
        if not table.get("heroes"):
            return {"blue": None, "red": None, "error": table.get("error")}

        return {
            "blue": lineup_tempo(table, blue),
            "red": lineup_tempo(table, red),
            "short_max": table.get("short_max"),
            "long_min": table.get("long_min"),
            "window_games": table.get("games"),
        }

    def changes(self, patches: int = DEFAULT_PATCHES) -> Dict:
        """Balance changes recorded in the window, newest patch first."""
        try:
            from pipeline.meta import hero_changes, recent_patches

            db_kw = self._db_kwargs()
            versions = recent_patches(patches, min_games=MIN_GAMES_PER_PATCH, **db_kw)
            frame = hero_changes(**db_kw)
            frame = frame[frame["patch"].isin(versions)].sort_values(
                "release", ascending=False
            )
            return {
                "changes": [
                    {"hero": r.hero, "kind": r.kind, "patch": r.patch, "release": r.release}
                    for r in frame.itertuples()
                ]
            }
        except Exception as exc:
            logger.error("meta changes failed: %s", exc)
            return {"changes": [], "error": str(exc)}


_service: Optional[MetaService] = None
_lock = threading.Lock()


def get_meta_service() -> MetaService:
    global _service
    if _service is None:
        with _lock:
            if _service is None:
                _service = MetaService()
    return _service
