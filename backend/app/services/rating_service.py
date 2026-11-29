"""
Serves the rating engine to the draft console.

Separate from the v1.x model_service, which fronts the legacy VotingClassifier
and carries defects recorded in docs/04-ml/Known-Model-Defects.md. This one
speaks the P3.5 engine only, and its job is to expose the *decomposition* -
not just a scalar - because the console's Evidence Sheet is built on it.

Everything is loaded once and held. The engine is ~130x130 float matrices,
which is small; the meta corpus is 30k rows, which is not, so it is loaded
lazily and only when a meta view is actually requested.
"""

import logging
import sys
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np

from app.services import model_manifest

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]

# The artifact pickles classes from pipeline.rating.engine, so that package has
# to be importable to unpickle it. The API is normally started with the backend
# directory as its working directory, which leaves the repo root off sys.path;
# putting it there here keeps the fix next to the thing that needs it rather
# than in a launch script that is easy to bypass.
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Imported below that, not at the top of the file: from backend/ the repo root
# is not on sys.path until the line above runs.
from pipeline.config import MODELS_DIR  # noqa: E402
from pipeline.rating import roles  # noqa: E402

ARTIFACT = MODELS_DIR / "rating_engine.joblib"

# A suggestion needs the candidate pool ranked; below this many games behind a
# hero the figure is reported but flagged, matching pipeline/meta.py and
# pipeline/rating/engine.py so one number is never "reliable" in one view and
# "thin" in another.
MIN_RELIABLE = 30


class RatingService:
    """Loads the engine once and answers console questions."""

    def __init__(
        self,
        artifact: Path = ARTIFACT,
        engine=None,
        calibrator=None,
        hero_roles: Optional[Dict[str, List[str]]] = None,
    ):
        self.artifact = artifact
        self.engine = engine
        self.calibrator = calibrator
        self.error: Optional[str] = None
        self.manifest: Optional[Dict] = None
        self.manifest_status: Dict = {
            "status": model_manifest.STATUS_NO_MODEL,
            "reasons": [],
            "details": {},
        }
        self.env_drift: List[str] = []
        self._lock = threading.Lock()
        self._meta_cache: Dict = {}
        # {hero: [roles]}. Loaded beside the engine rather than pickled into
        # it: it is draft legality, not a fitted quantity, and it should track
        # the database without a retrain. An empty table disables the filter.
        self.roles: Dict[str, List[str]] = dict(hero_roles) if hero_roles else {}
        # Suggestions are pure in the draft state, and the console refetches
        # every candidate on every action - ~133 evaluations, ~200ms. Undo,
        # redo and re-selecting the same hero all revisit states already
        # computed, and a draft only ever has a few dozen distinct states, so
        # a small exact cache removes most of the work without approximating
        # anything. Keyed on the full state; nothing stale can be served
        # because the key IS the input.
        self._suggest_cache: "OrderedDict[tuple, Dict]" = OrderedDict()
        if self.engine is None:
            self._load()

    _CACHE_LIMIT = 256

    def _cached(self, key: tuple):
        with self._lock:
            hit = self._suggest_cache.get(key)
            if hit is not None:
                self._suggest_cache.move_to_end(key)
            return hit

    def _remember(self, key: tuple, value: Dict) -> Dict:
        with self._lock:
            self._suggest_cache[key] = value
            self._suggest_cache.move_to_end(key)
            if len(self._suggest_cache) > self._CACHE_LIMIT:
                self._suggest_cache.popitem(last=False)
            return value

    def _load(self) -> None:
        try:
            import joblib

            payload = joblib.load(self.artifact)
            self.engine = payload["engine"]
            self.calibrator = payload.get("calibrator")
            self.manifest = model_manifest.load_manifest(str(self.artifact.parent))
            n_features = (
                5
                + int(getattr(self.engine, "composition_weights_", None) is not None)
                + int(getattr(self.engine, "cross_weights_", None) is not None)
            )
            status = model_manifest.verify(self.manifest, self.engine.index_, n_features)
            if self.manifest and self.manifest.get("model_sha256"):
                actual_sha = model_manifest.file_sha256(str(self.artifact))
                if actual_sha != self.manifest.get("model_sha256"):
                    status["reasons"].append(
                        "Artifact digest mismatch: rating_engine.joblib does not "
                        "match model_manifest.json. Retrain and redeploy."
                    )
                    status["status"] = model_manifest.STATUS_SKEW
            self.manifest_status = status
            self.env_drift = model_manifest.env_drift(self.manifest)
            from pipeline.corpus import hero_roles

            self.roles = hero_roles()
            logger.info(
                "rating engine loaded: %d heroes, %d with roles, manifest %s, window %s",
                len(self.engine.heroes_), len(self.roles),
                self.manifest_status["status"],
                getattr(self.engine, "window_", None),
            )
        except Exception as exc:  # a missing model must not take the API down
            self.error = f"{type(exc).__name__}: {exc}"
            logger.error("could not load rating engine from %s: %s", self.artifact, exc)

    @property
    def ready(self) -> bool:
        return self.engine is not None

    @property
    def trustworthy(self) -> bool:
        return self.ready and self.manifest_status.get("status") == model_manifest.STATUS_OK

    @property
    def heroes(self) -> List[str]:
        return list(self.engine.heroes_) if self.ready else []

    @property
    def window(self) -> Optional[Dict]:
        return getattr(self.engine, "window_", None) if self.ready else None

    # ------------------------------------------------------------- predicting

    def _probability(self, rating: float) -> float:
        """Calibrated win probability. Uncalibrated ratings are overconfident."""
        if self.calibrator is not None:
            return float(self.calibrator.transform(np.array([rating]))[0])
        from pipeline.rating.elo import rating_to_winrate

        return float(rating_to_winrate(rating))

    def evaluate(
        self,
        blue_picks: Sequence[str],
        red_picks: Sequence[str],
        blue_bans: Sequence[str] = (),
        red_bans: Sequence[str] = (),
    ) -> Dict:
        """Win probability plus every named term that produced it."""
        detail = self.engine.explain(blue_picks, red_picks, blue_bans, red_bans)
        rating = detail["total"]
        probability = self._probability(rating)

        # Rating points are a log-odds scale, and reading them as if they were
        # win-rate points badly overstates small effects: a hero banned by the
        # winning side 53% of the time earns +22 rating points, which sits
        # beside a +36 hero term and looks comparable. It is not - in
        # probability terms it is worth about three points.
        #
        # So every term also carries its marginal effect on the displayed
        # number: what the win probability would lose if this one term were
        # removed. That is the quantity the interface shows, and the quantity
        # a person means when they ask how much a pick is worth. It is a
        # leave-one-out marginal, so the parts do not sum exactly to the whole
        # - the logistic is not linear - and the interface must not present
        # them as an exact decomposition.
        terms = []
        for term in detail["terms"]:
            without = self._probability(rating - term["points"])
            terms.append(dict(term, delta_wp=float(probability - without)))

        groups: Dict[str, Dict[str, float]] = {}
        for term in terms:
            bucket = groups.setdefault(term["kind"], {"points": 0.0, "delta_wp": 0.0})
            bucket["points"] += term["points"]
            bucket["delta_wp"] += term["delta_wp"]

        # Group marginals recomputed jointly rather than summed, for the same
        # reason: removing five hero terms at once is not five separate
        # removals.
        for kind, bucket in groups.items():
            total_points = bucket["points"]
            bucket["delta_wp"] = float(probability - self._probability(rating - total_points))

        return {
            "win_probability": probability,
            "rating": float(rating),
            "terms": terms,
            "groups": groups,
            "window": detail.get("window"),
            "confidence": self._confidence(blue_picks, red_picks),
        }

    @staticmethod
    def _confidence(blue_picks: Sequence[str], red_picks: Sequence[str]) -> Dict:
        """
        How wide the displayed band should be.

        Widest before any pick and narrowing as the draft is revealed, which
        follows the measured by-stage log loss: the model genuinely knows less
        at pick one, and the interface must say so rather than present a
        precise-looking number. Values are half-widths in probability points.
        """
        revealed = len(blue_picks or []) + len(red_picks or [])
        # 0 picks -> +/-10 points, 10 picks -> +/-5. Linear between.
        half_width = 0.10 - 0.005 * revealed
        return {"revealed": revealed, "half_width": max(0.05, half_width)}

    # ------------------------------------------------------------ suggesting

    def _legal_candidates(
        self,
        blue_picks: Sequence[str],
        red_picks: Sequence[str],
        blue_bans: Sequence[str],
        red_bans: Sequence[str],
        team: str,
        kind: str,
    ) -> List[str]:
        taken = set(blue_picks) | set(red_picks) | set(blue_bans) | set(red_bans)
        available = [h for h in self.engine.heroes_ if h not in taken]
        if kind == "ban":
            return available
        acting = blue_picks if team == "blue" else red_picks
        return roles.feasible_candidates(acting, available, self.roles)

    def suggest(
        self,
        blue_picks: Sequence[str],
        red_picks: Sequence[str],
        blue_bans: Sequence[str] = (),
        red_bans: Sequence[str] = (),
        team: str = "blue",
        kind: str = "pick",
        limit: int = 40,
        book: Optional[Dict[str, Dict]] = None,
        threat: Optional[Dict[str, Dict]] = None,
        role_rates: Optional[Dict[str, Dict[str, float]]] = None,
    ) -> Dict:
        """
        Rank every legal hero by the win probability that follows from taking it.

        Greedy one-ply, as DraftGap does. A deeper search is only worth its
        cost when the value function is strong, and ours is honestly weak - see
        docs/04-ml/Patch-Aware-Weighting.md.

        `book` overrides that ranking entirely for the opening ban phase:
        {hero: opening-ban rate} from the current patch window. The model
        cannot rank opening bans at all - ban_delta_ adds the same constant to
        every candidate, so it can never reorder them, and the list it produces
        is the same every game regardless of patch. What professionals ban
        before the first pick is measured, patch-specific, and not something a
        weak value function improves on. See pipeline/meta.py:book_move.

        `threat` does the same for the *second* ban phase, which the book does
        not cover: {hero: window row} for heroes the opponent could still
        field, ranked by presence in the current patch. A denial ban is worth
        what it removes from them, and the rating term cannot express that
        either. See pipeline/rating/threat.py.

        `role_rates` groups picks by the roles the side still has to field, and
        ranks within each group by that role's pick rate this patch. Ranking
        picks by *global* pick rate does not work - it degenerates to "suggest
        the most popular hero" and agrees with professionals worse than the
        model. Conditioned on the role it agrees five times better, and the
        drafter supplies the conditioning by reading the group they care about,
        because the console cannot know which role the next pick is for.
        See docs/04-ml/Pick-Ranking-Negative.md.
        """
        key = (
            tuple(blue_picks), tuple(red_picks),
            tuple(blue_bans), tuple(red_bans), team, kind, limit,
            None if book is None else tuple(
                (h, book[h]["first_ban_rate"], book[h].get("pick_rate"))
                for h in sorted(book)
            ),
            None if threat is None else tuple(
                (h, threat[h]["presence"], threat[h].get("win_rate"))
                for h in sorted(threat)
            ),
            None if role_rates is None else tuple(
                (role, tuple(sorted(rates.items())))
                for role, rates in sorted(role_rates.items())
            ),
        )
        hit = self._cached(key)
        if hit is not None:
            return hit

        current = self.engine.rating(blue_picks, red_picks, blue_bans, red_bans)
        base = self._probability(current)
        acting = list(blue_picks if team == "blue" else red_picks)
        candidates = self._legal_candidates(
            blue_picks, red_picks, blue_bans, red_bans, team, kind
        )

        rows: List[Dict] = []
        for hero in candidates:

            b, r, bb, rb = list(blue_picks), list(red_picks), list(blue_bans), list(red_bans)
            if kind == "ban":
                (bb if team == "blue" else rb).append(hero)
            else:
                (b if team == "blue" else r).append(hero)

            probability = self._probability(self.engine.rating(b, r, bb, rb))
            index = self.engine.index_[hero]
            n = int(self.engine.hero_n_[index])
            rows.append({
                "hero": hero,
                "after": probability,
                # Delta is always stated from the acting team's point of view,
                # so a red suggestion that lowers blue's win probability reads
                # as a gain rather than a loss.
                "delta": (probability - base) if team == "blue" else (base - probability),
                "n": n,
                "reliable": n >= MIN_RELIABLE,
            })

        if role_rates:
            # Each candidate is credited to the open role it is most played in,
            # so a flex hero appears once rather than in every group it could
            # fill. Roles keep their canonical draft order; within a role the
            # ranking is that role's pick rate.
            order = {role: index for index, role in enumerate(roles.ROLES)}
            open_now = set(roles.open_roles(acting, self.roles) or roles.ROLES)
            for row in rows:
                playable = [
                    role for role in (self.roles.get(row["hero"]) or roles.ROLES)
                    if role in open_now and role in role_rates
                ]
                best = max(
                    playable, key=lambda role: role_rates[role].get(row["hero"], 0.0),
                    default=None,
                )
                row["role"] = best
                row["role_pick_rate"] = (
                    None if best is None else role_rates[best].get(row["hero"], 0.0)
                )
            rows.sort(key=lambda row: (
                order.get(row["role"], len(order)),
                -(row["role_pick_rate"] or 0.0),
                -row["delta"],
            ))
        elif threat:
            # Ranked by what the ban takes away from the opponent, not by what
            # it does for us. Heroes with no games in the window are dropped
            # rather than ranked last: no evidence is not weak evidence.
            for row in rows:
                found = threat.get(row["hero"])
                if found:
                    row.update({
                        "presence": found["presence"],
                        "window_win_rate": found["win_rate"],
                        "window_reliable": found["reliable"],
                        "window_picks": found["picks"],
                    })
            rows = [row for row in rows if row["hero"] in threat]
            rows.sort(key=lambda row: -row["presence"])
        elif book:
            # Book order, and only heroes the book has actually seen banned.
            # A hero with no opening bans in the window is not "rated zero", it
            # is absent from the book, and padding the list with the model's
            # order would quietly reintroduce the ranking the book replaces.
            for row in rows:
                found = book.get(row["hero"])
                if found is not None:
                    row["book_rate"] = found["first_ban_rate"]
                    row["pick_rate"] = found.get("pick_rate")
            rows = [row for row in rows if row.get("book_rate") is not None]
            rows.sort(key=lambda row: -row["book_rate"])
        else:
            rows.sort(key=lambda row: -row["delta"])

        return self._remember(key, {
            "team": team,
            "kind": kind,
            "base_probability": base,
            # Which ranking produced this list. The interface must not present
            # an observed ban rate and a model delta as the same kind of thing.
            "source": (
                "threat" if threat else "book" if book
                else "role" if role_rates else "model"
            ),
            "suggestions": rows[:limit],
            "candidates": len(rows),
            # What the side still has to field, so the interface can say why
            # the list is short rather than leaving it unexplained.
            "open_roles": (
                roles.open_roles(acting, self.roles) if kind != "ban" else []
            ),
        })

    # ----------------------------------------------------------------- paths

    def paths(
        self,
        blue_picks: Sequence[str],
        red_picks: Sequence[str],
        blue_bans: Sequence[str],
        red_bans: Sequence[str],
        sequence: Sequence[Dict],
        start_index: int,
        depth: int = 3,
        branching: int = 3,
        book: Optional[Dict[str, Dict]] = None,
        book_phase: str = "ban_1",
        window: Optional[Dict[str, Dict]] = None,
        threat_phase: str = "ban_2",
    ) -> Dict:
        """
        A shallow beam over the next few actions, for the sequence tree.

        Both sides are assumed to take their own best available action, which
        is the same greedy one-ply rule the suggestion list uses at each step.
        It is not a solved line - it is "what happens if everyone keeps making
        the locally strongest move", which is what the tree claims to show and
        no more.

        Depth is capped hard. The value function is honestly weak, so a deeper
        search buys precision the model cannot support and costs time the
        drafter does not have.
        """
        from pipeline.rating.threat import threats

        depth = max(1, min(depth, 4))
        branching = max(1, min(branching, 4))

        roots: List[Dict] = []
        base_state = (list(blue_picks), list(red_picks), list(blue_bans), list(red_bans))

        def act(state, team, kind, hero):
            b, r, bb, rb = (list(x) for x in state)
            target = {("blue", "pick"): b, ("red", "pick"): r,
                      ("blue", "ban"): bb, ("red", "ban"): rb}[(team, kind)]
            target.append(hero)
            return (b, r, bb, rb)

        def best_moves(state, team, kind, count, phase=None):
            candidates = self._legal_candidates(*state, team=team, kind=kind)
            use_book = bool(book) and kind == "ban" and phase == book_phase
            use_threat = bool(window) and kind == "ban" and phase == threat_phase

            threat_scores: Dict[str, float] = {}
            if use_threat:
                opponent_picks = state[1] if team == "blue" else state[0]
                threat_scores = {
                    row["hero"]: row["presence"]
                    for row in threats(candidates, opponent_picks, window, self.roles)
                }
                candidates = [h for h in candidates if h in threat_scores]
            elif use_book:
                candidates = [h for h in candidates if h in book]

            scored = []
            for hero in candidates:
                nxt = act(state, team, kind, hero)
                probability = self._probability(self.engine.rating(*nxt))
                if use_book:
                    value = book[hero]["first_ban_rate"]
                elif use_threat:
                    value = threat_scores[hero]
                else:
                    # Each side is scored from its own point of view.
                    value = probability if team == "blue" else 1 - probability
                scored.append((value, probability, hero, nxt))
            scored.sort(key=lambda row: -row[0])
            return scored[:count]

        def walk(state, index, remaining, width):
            if remaining == 0 or index >= len(sequence):
                return []
            step = sequence[index]
            out = []
            for _, probability, hero, nxt in best_moves(
                state, step["team"], step["kind"], width, step.get("phase")
            ):
                out.append({
                    "hero": hero,
                    "team": step["team"],
                    "kind": step["kind"],
                    "index": index,
                    "win_probability": probability,
                    # Only the first level branches; below it the line is the
                    # single best continuation, which keeps the tree readable
                    # and the request cheap.
                    "children": walk(nxt, index + 1, remaining - 1, 1),
                })
            return out

        roots = walk(base_state, start_index, depth, branching)

        def flatten(node, trail):
            line = trail + [node]
            if not node["children"]:
                return [line]
            result = []
            for child in node["children"]:
                result.extend(flatten(child, line))
            return result

        lines = []
        for root in roots:
            for line in flatten(root, []):
                lines.append({
                    "steps": [{k: step[k] for k in
                               ("hero", "team", "kind", "win_probability")} for step in line],
                    "final": line[-1]["win_probability"],
                })

        return {
            "roots": roots,
            "lines": lines,
            "depth": depth,
            "start_index": start_index,
        }

    # -------------------------------------------------------------- evidence

    def evidence(self, kind: str, a: str, b: Optional[str] = None) -> Optional[Dict]:
        """The full justification for one term, or None when it does not apply."""
        return self.engine.evidence(kind, a, b)


_service: Optional[RatingService] = None
_service_lock = threading.Lock()


def get_rating_service() -> RatingService:
    """Process-wide singleton; the artifact is a few megabytes of matrices."""
    global _service
    if _service is None:
        with _service_lock:
            if _service is None:
                _service = RatingService()
    return _service
