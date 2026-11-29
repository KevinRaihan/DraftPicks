"""
Model manifest: train/serve consistency contract.

A model is only valid for the hero index it was trained against. Hero IDs are
assigned by `sorted(all_heroes)` in the feature pipeline, so adding a single
hero shifts the ID of every hero after it alphabetically. When that happens and
the model is not retrained, the backend silently feeds hero IDs from the new
index into a model that learned the old one, and every prediction is wrong
while still looking plausible.

That is exactly what happened between 2025-12-11 (model trained, n_heroes=129)
and 2025-12-13 (hero_stats.json rebuilt, n_heroes=131).

This module makes that failure loud instead of silent: the training pipeline
records a fingerprint of the hero index it trained on, and the backend refuses
to trust a model whose fingerprint does not match the stats it is serving.
"""

import hashlib
import json
import logging
import os
from typing import Dict, Optional

logger = logging.getLogger(__name__)

MANIFEST_FILENAME = "model_manifest.json"

# Status values
STATUS_OK = "ok"
STATUS_SKEW = "skew"
STATUS_UNVERIFIED = "unverified"
STATUS_NO_MODEL = "no_model"


def hero_index_fingerprint(hero_id_map: Dict[str, int]) -> str:
    """
    Stable fingerprint of a hero name -> id mapping.

    Order-independent and formatting-independent: the same mapping always
    produces the same digest regardless of dict insertion order or JSON
    whitespace.
    """
    canonical = json.dumps(
        {str(k): int(v) for k, v in hero_id_map.items()},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def file_sha256(path: str) -> Optional[str]:
    """SHA-256 of a file, or None if it does not exist."""
    if not os.path.exists(path):
        return None
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def training_env() -> Dict[str, str]:
    """
    Versions of the libraries that produce and consume the model artifact.

    A joblib-pickled estimator is only reliably loadable by the versions that
    wrote it, so training records them and the backend reports any drift.

    xgboost and lightgbm were dropped from this probe on 2026-09-04 with the
    v1 VotingClassifier that needed them. Manifests written before that date
    still carry the two keys; env_drift skips any library the runtime does not
    have, so an old manifest reports no false drift against a runtime without
    them.
    """
    versions = {}
    for name, module in (
        ("scikit-learn", "sklearn"),
        ("joblib", "joblib"),
        ("numpy", "numpy"),
        ("scipy", "scipy"),
    ):
        try:
            versions[name] = __import__(module).__version__
        except Exception:  # pragma: no cover - library simply absent
            versions[name] = None
    return versions


def env_drift(manifest: Optional[Dict]) -> list:
    """Library versions that differ from the ones that built the model."""
    if not manifest:
        return []
    recorded = manifest.get("training_env") or {}
    current = training_env()
    return [
        f"{lib}: model built with {recorded[lib]}, runtime has {current.get(lib)}"
        for lib in recorded
        if recorded[lib] and current.get(lib) and recorded[lib] != current.get(lib)
    ]


def build_manifest(
    model_path: str,
    hero_id_map: Dict[str, int],
    feature_names: list,
    trained_at: str,
    extra: Optional[Dict] = None,
) -> Dict:
    """Build the manifest a training run should write next to its model."""
    manifest = {
        "manifest_version": 1,
        "trained_at": trained_at,
        "model_sha256": file_sha256(model_path),
        "hero_index_sha256": hero_index_fingerprint(hero_id_map),
        "n_heroes": len(hero_id_map),
        "n_features": len(feature_names),
        "feature_names": list(feature_names),
        "training_env": training_env(),
    }
    if extra:
        manifest.update(extra)
    return manifest


def verify(
    manifest: Optional[Dict],
    hero_id_map: Dict[str, int],
    model_n_features: Optional[int],
) -> Dict:
    """
    Check a loaded model against the hero stats the backend is about to serve.

    Returns a status dict: {status, reasons[], details{}}. Never raises — the
    caller decides how to degrade.
    """
    reasons = []
    serving_fp = hero_index_fingerprint(hero_id_map)
    details = {
        "serving_hero_index_sha256": serving_fp,
        "serving_n_heroes": len(hero_id_map),
        "model_n_features": model_n_features,
    }

    if manifest is None:
        return {
            "status": STATUS_UNVERIFIED,
            "reasons": [
                "No model_manifest.json found next to the model. This model "
                "predates the train/serve consistency contract and cannot be "
                "verified against the current hero index."
            ],
            "details": details,
        }

    details["manifest_hero_index_sha256"] = manifest.get("hero_index_sha256")
    details["manifest_n_heroes"] = manifest.get("n_heroes")
    details["manifest_n_features"] = manifest.get("n_features")
    details["trained_at"] = manifest.get("trained_at")

    if manifest.get("hero_index_sha256") != serving_fp:
        reasons.append(
            "Hero index mismatch: model was trained on a hero index with "
            f"{manifest.get('n_heroes')} heroes "
            f"(sha {str(manifest.get('hero_index_sha256'))[:12]}...), but "
            f"the served hero index has {len(hero_id_map)} heroes "
            f"(sha {serving_fp[:12]}...). Hero IDs no longer mean the same "
            "hero. Retrain and redeploy."
        )

    expected_features = manifest.get("n_features")
    if (
        expected_features is not None
        and model_n_features is not None
        and expected_features != model_n_features
    ):
        reasons.append(
            f"Feature count mismatch: manifest says {expected_features}, "
            f"loaded model expects {model_n_features}."
        )

    return {
        "status": STATUS_SKEW if reasons else STATUS_OK,
        "reasons": reasons,
        "details": details,
    }


def load_manifest(directory: str) -> Optional[Dict]:
    """Load a manifest from a directory, or None if absent/unreadable."""
    path = os.path.join(directory, MANIFEST_FILENAME)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        logger.error("Could not read model manifest at %s: %s", path, exc)
        return None
