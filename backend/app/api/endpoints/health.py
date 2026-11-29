"""
Health and model-integrity endpoints.

`/health/model` reports whether the served rating engine is loaded and what it
was fitted on. This is the difference between "the API is up" and "the API's
advice is worth anything", so it is reported separately.

Before 2026-09-02 this described `model_service` - the v1 sklearn model, which
the console never called and which was deleted along with the rest of v1. A
health endpoint reporting on a model nobody uses is worse than none: it answers
"ok" while the thing actually serving requests is unexamined.
"""

from fastapi import APIRouter

from app.services.rating_service import get_rating_service

router = APIRouter()


@router.get("/health")
def health():
    """Liveness plus a one-word verdict on the engine."""
    service = get_rating_service()
    model_status = service.manifest_status["status"] if service.ready else "no_model"
    return {
        "status": "ok",
        "model_status": model_status,
        "model_trustworthy": service.trustworthy,
    }


@router.get("/health/model")
def model_health():
    """
    What is loaded, and what it knows.

    status:
      ok         - engine loaded and verified against model_manifest.json
      unverified - engine loaded, but no model_manifest.json beside it
      skew       - manifest disagrees with the loaded engine artifact
      no_model   - no artifact, or it failed to load; the reason is reported
    """
    service = get_rating_service()
    engine = service.engine
    terms = ["side", "hero", "duo", "matchup", "ban"]
    if engine is not None:
        if getattr(engine, "composition_weights_", None) is not None:
            terms.append("composition")
        if getattr(engine, "cross_weights_", None) is not None:
            terms.append("cross")

    status = service.manifest_status["status"] if service.ready else "no_model"
    return {
        "status": status,
        "trustworthy": service.trustworthy,
        # The reason a model is absent is the whole content of the answer when
        # one is absent, so it is never swallowed.
        "error": service.error,
        "manifest_reasons": service.manifest_status.get("reasons", []),
        "trained_at": service.manifest.get("trained_at") if service.manifest else None,
        "env_drift": service.env_drift,
        "heroes": len(engine.heroes_) if engine is not None else 0,
        "roles_known": len(service.roles),
        "terms": terms if engine is not None else [],
        # What the deployed engine was fitted on, so "stale model" is visible
        # rather than inferred.
        "window": getattr(engine, "window_", None) if engine is not None else None,
        "remediation": (
            None if service.trustworthy
            else "Fit and save an engine: python -m pipeline.train_rating --save"
        ),
    }
