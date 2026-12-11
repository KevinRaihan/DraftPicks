"""
Draft console API (v2).

Backed by the P3.5 rating engine, shaped around what the console actually
renders: a decomposition and its evidence, not a scalar.

Every response that could be empty says so explicitly rather than returning
zeroes, so the interface can render an empty state - see ADR-0007.
"""

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.schemas.console import DraftState, EvidenceRequest, StepRequest, SuggestRequest
from app.services.draft_spec import get_spec
from app.services.meta_service import get_meta_service
from app.services.rating_service import get_rating_service
from app.services.vod_service import get_vod_service

logger = logging.getLogger(__name__)
router = APIRouter()


def _engine():
    service = get_rating_service()
    if not service.ready:
        raise HTTPException(
            status_code=503,
            detail=f"Rating engine unavailable: {service.error}",
        )
    return service


def _phase(state: DraftState) -> dict:
    """
    Whose turn it is, derived from the counts rather than tracked separately.

    Kept server-side because the draft sequence is the one thing v1.x got
    wrong in two places at once - see ADR-0006 and docs/03-data/Side-Assignment-Bug.
    """
    try:
        spec = get_spec()
        index = spec.index_from_counts(
            len(state.blue_picks), len(state.red_picks),
            len(state.blue_bans), len(state.red_bans),
        )
        action = spec.action_at(index)
        return {
            "index": index,
            "team": action[0] if action else None,
            "kind": action[1] if action else None,
            "phase": spec.phase_at(index),
            "total": len(spec),
            "complete": action is None,
        }
    except Exception as exc:
        # An unreachable count combination is a real answer, not a crash: the
        # UI shows the state as off-sequence rather than inventing a turn.
        return {"index": None, "team": None, "kind": None, "error": str(exc)}


def _evaluate_state(state: DraftState) -> dict:
    service = _engine()
    result = service.evaluate(
        state.blue_picks, state.red_picks, state.blue_bans, state.red_bans
    )
    result["phase"] = _phase(state)
    return result


@router.post("/draft/evaluate")
def evaluate(state: DraftState):
    """Win probability, its decomposition, and whose turn it is."""
    return _evaluate_state(state)


BOOK_PHASE = "ban_1"
THREAT_PHASE = "ban_2"


def _phase_at(state) -> Optional[str]:
    definition = get_spec()
    try:
        index = definition.index_from_counts(
            len(state.blue_picks), len(state.red_picks),
            len(state.blue_bans), len(state.red_bans),
        )
    except ValueError:
        return None
    return definition.phase_at(index)


def _threat_for(state, team: str, patches: int) -> dict:
    """
    {hero: window row} for what the *opponent* of `team` could still field.

    Empty outside the second ban phase. The opening book covers the first one,
    and picks are the model's job.
    """
    from pipeline.rating.threat import threats

    service = _engine()
    window = _meta_window_rows(patches)
    if not window:
        return {}

    taken = set(state.blue_picks) | set(state.red_picks) | set(state.blue_bans) | set(state.red_bans)
    available = [h for h in service.engine.heroes_ if h not in taken]
    opponent_picks = state.red_picks if team == "blue" else state.blue_picks
    ranked = threats(available, opponent_picks, window, service.roles)
    return {row["hero"]: row for row in ranked}


def _meta_window_rows(patches: int) -> dict:
    payload = get_meta_service().window(patches)
    return {row["hero"]: row for row in payload.get("heroes", [])}


@router.post("/threats")
def threat_list(state: DraftState, team: str = Query(default="blue", pattern="^(blue|red)$"),
                patches: int = Query(default=3, ge=1, le=40)):
    """
    What the opponent of `team` can still field, strongest in this patch first.

    Reported, not modelled: presence in the window, restricted to heroes their
    lineup could still give a role to. See pipeline/rating/threat.py.
    """
    rows = list(_threat_for(state, team, patches).values())
    return {"team": team, "patches": patches, "threats": rows[:40],
            "candidates": len(rows)}


def _book_for(state, patches: int) -> dict:
    """
    {hero: book row} when the draft is in the opening ban phase.

    Empty at every other point, so the book cannot leak into the later ban
    phase - that one answers what has already been picked, and is a different
    question from the opening book.
    """
    definition = get_spec()
    try:
        index = definition.index_from_counts(
            len(state.blue_picks), len(state.red_picks),
            len(state.blue_bans), len(state.red_bans),
        )
    except ValueError:
        return {}
    if definition.phase_at(index) != BOOK_PHASE:
        return {}
    payload = get_meta_service().book(patches)
    if not payload.get("available"):
        return {}
    return {row["hero"]: row for row in payload["heroes"]}


@router.get("/book")
def book(patches: int = Query(default=3, ge=1, le=40)):
    """
    What professionals ban before the first pick, in the last N patches.

    Reported rather than modelled. See pipeline/meta.py:book_move for why the
    model cannot answer this question at all.
    """
    return get_meta_service().book(patches)


@router.get("/book/signals")
def book_signals(patches: int = Query(default=8, ge=1, le=40)):
    """Within-patch opening-ban tells: which picks banning hero X historically signals."""
    return get_meta_service().ban_signals(patches)


def _suggest_for(
    state: DraftState,
    team: str,
    kind: str,
    limit: int,
    book_patches: int,
    phase_name: Optional[str] = None,
) -> dict:
    service = _engine()
    book_order, threat_order = {}, {}
    phase = phase_name
    if kind == "ban":
        if phase is None:
            phase = _phase_at(state)
        if phase == BOOK_PHASE:
            book_order = _book_for(state, book_patches)
        elif phase == THREAT_PHASE:
            threat_order = _threat_for(state, team, book_patches)
    rates = (
        get_meta_service().role_rates(book_patches)
        if kind == "pick" else None
    )
    out = service.suggest(
        state.blue_picks, state.red_picks, state.blue_bans, state.red_bans,
        team=team, kind=kind, limit=limit,
        book=book_order or None, threat=threat_order or None,
        role_rates=rates or None,
    )
    if kind == "ban" and phase == BOOK_PHASE:
        from pipeline.meta import signaled_threats

        sig_payload = get_meta_service().ban_signals(book_patches)
        taken = (
            set(state.blue_picks) | set(state.red_picks)
            | set(state.blue_bans) | set(state.red_bans)
        )
        available = {h for h in service.engine.heroes_ if h not in taken}
        opp_bans = state.red_bans if team == "blue" else state.blue_bans
        opp_threats = signaled_threats(opp_bans, available, sig_payload)
        by_ban = sig_payload.get("by_ban") or {}
        enriched_rows = [
            {**row, "telegraph": by_ban[row["hero"]][0]}
            if row["hero"] in by_ban else row
            for row in out.get("suggestions", [])
        ]
        return {
            **out,
            "suggestions": enriched_rows,
            "signals": {
                "available": sig_payload.get("available", False),
                "games": sig_payload.get("games", 0),
                "patch_from": sig_payload.get("patch_from"),
                "patch_to": sig_payload.get("patch_to"),
                "opponent_threats": opp_threats,
            },
        }
    return out


@router.post("/draft/suggest")
def suggest(request: SuggestRequest):
    """Legal heroes ranked by the win probability that follows from taking one."""
    return _suggest_for(
        request,
        team=request.team,
        kind=request.kind,
        limit=request.limit,
        book_patches=request.book_patches,
    )


@router.post("/draft/step")
def step(request: StepRequest):
    """Evaluation, next-turn suggestions, and lineup composition in one round-trip."""
    evaluation = _evaluate_state(request)
    phase = evaluation.get("phase") or {}
    suggestions = (
        _suggest_for(
            request,
            team=phase["team"],
            kind=phase["kind"],
            limit=request.limit,
            book_patches=request.book_patches,
            phase_name=phase.get("phase"),
        )
        if phase.get("team") and phase.get("kind")
        else None
    )
    comp = (
        get_meta_service().composition(
            request.blue_picks, request.red_picks, request.composition_patches
        )
        if request.blue_picks or request.red_picks
        else None
    )
    return {
        "evaluation": evaluation,
        "suggestions": suggestions,
        "composition": comp,
    }


@router.post("/draft/paths")
def paths(state: DraftState, depth: int = Query(default=3, ge=1, le=4),
          book_patches: int = Query(default=3, ge=1, le=40)):
    """
    The next few actions, assuming both sides keep taking their best move.

    Not a solved line. It is a greedy beam, and the tree in expert mode says
    so - a deeper search would buy precision the value function cannot
    support.
    """
    service = _engine()
    definition = get_spec()
    try:
        index = definition.index_from_counts(
            len(state.blue_picks), len(state.red_picks),
            len(state.blue_bans), len(state.red_bans),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    sequence = [
        {"team": team, "kind": kind, "phase": definition.phase_at(position)}
        for position, (team, kind) in enumerate(definition.sequence)
    ]
    payload = get_meta_service().book(book_patches)
    book_order = (
        {row["hero"]: row for row in payload["heroes"]}
        if payload.get("available") else None
    )
    window_rows = _meta_window_rows(book_patches)
    return service.paths(
        state.blue_picks, state.red_picks, state.blue_bans, state.red_bans,
        sequence=sequence, start_index=index, depth=depth,
        book=book_order, book_phase=BOOK_PHASE,
        window=window_rows or None, threat_phase=THREAT_PHASE,
    )


@router.post("/evidence")
def evidence(request: EvidenceRequest):
    """
    Everything behind one number: interval, sample size, prior, shrinkage.

    404 when the term does not apply - an unknown hero or a pair never seen -
    so the sheet renders "no evidence" instead of a confident zero.
    """
    service = _engine()
    found = service.evidence(request.kind, request.a, request.b)
    if found is None:
        raise HTTPException(status_code=404, detail="No evidence for that term")
    return found


@router.get("/meta")
def meta(patches: int = Query(default=8, ge=1, le=40)):
    """Presence, pick, ban and win rates over the last N played patches."""
    return get_meta_service().window(patches)


@router.get("/meta/trend")
def meta_trend(
    heroes: str = Query(..., description="Comma-separated hero names"),
    patches: int = Query(default=8, ge=2, le=40),
):
    """Presence per patch for sparklines. Missing patches return null, not zero."""
    names = [h.strip() for h in heroes.split(",") if h.strip()]
    if not names:
        raise HTTPException(status_code=400, detail="No heroes given")
    return get_meta_service().trend(names[:12], patches)


@router.post("/composition")
def composition(state: DraftState, patches: int = Query(default=8, ge=2, le=40)):
    """
    Both lineups' early- and late-game standing, measured from game duration.

    Deliberately narrower than the equivalent broadcast graphic. Early and
    late are measurable here because 99.5% of games record a duration; damage
    potential, survivability, controllability and push ability are not,
    because nothing in the corpus carries damage, deaths, crowd control or
    objectives. Those axes are omitted rather than estimated - see ADR-0007.
    """
    return get_meta_service().composition(state.blue_picks, state.red_picks, patches)


@router.get("/meta/tempo")
def meta_tempo(patches: int = Query(default=8, ge=2, le=40)):
    """Per-hero short-game and long-game win rates over the window."""
    return get_meta_service().tempo(patches)


@router.get("/meta/changes")
def meta_changes(patches: int = Query(default=8, ge=1, le=40)):
    """Balance changes recorded in the window."""
    return get_meta_service().changes(patches)


@router.get("/heroes")
def heroes():
    """
    Hero names the engine knows, with primary role where it is recorded.

    Role is None for heroes whose metadata was never filled in - four of them
    at the time of writing, Marcel among them. The client renders that as an
    explicit "no role data" rather than guessing a lane, per ADR-0007.
    """
    service = _engine()
    known = service.heroes
    primary = {
        name: role_list[0]
        for name, role_list in service.roles.items()
        if role_list
    }
    return {
        "heroes": [{"name": name, "role": primary.get(name)} for name in known],
        "count": len(known),
        "with_role": sum(1 for name in known if primary.get(name)),
    }


@router.get("/spec")
def spec():
    """The draft sequence, so the client never hard-codes it."""
    definition = get_spec()
    return {
        "mode": definition.mode,
        "label": definition.label,
        "picks_per_team": definition.picks_per_team,
        "bans_per_team": definition.bans_per_team,
        "total_actions": len(definition),
        "sequence": [
            {"index": i, "team": team, "kind": kind,
             "phase": definition.phase_of_action[i]}
            for i, (team, kind) in enumerate(definition.sequence)
        ],
    }


@router.get("/vod/catalog")
def vod_catalog(min_team_games: int = Query(default=1, ge=1, le=500)):
    """Teams and players present in DraftVision's standalone vod.db (read-only)."""
    return get_vod_service().catalog(min_team_games=min_team_games)


@router.get("/vod/players/{player}/hero-pool")
def vod_player_hero_pool(player: str):
    """One player's VOD hero pool (hero, games, wins, K/D/A, last_seen, sample_size).

    Returns an explicit empty state when vod.db is missing or the player has no games (ADR-0007).
    """
    return get_vod_service().player_hero_pool(player)


@router.get("/vod/teams/{team}/hero-pools")
def vod_team_hero_pools(team: str, limit_players: int = Query(default=8, ge=1, le=20)):
    """Hero pools for players on a team in vod.db, with an explicit empty state when absent."""
    return get_vod_service().team_hero_pools(team, limit_players=limit_players)
