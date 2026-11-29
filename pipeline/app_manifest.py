"""
Integrity manifest for the rating engine artifact.

Reuses the P0 train/serve contract so the same class of silent skew - a model
whose hero index no longer matches what the backend serves - cannot recur for
the new model either. See docs/04-ml/Model-Manifest-Contract.md.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))
from app.services import model_manifest  # noqa: E402

from pipeline.rating import composition  # noqa: E402


def write_rating_manifest(artifact: Path, engine, calibrator, payload: dict) -> Path:
    manifest = model_manifest.build_manifest(
        model_path=str(artifact),
        hero_id_map=engine.index_,
        feature_names=["side", "hero", "duo", "matchup", "ban"] + (
            ["composition"] if getattr(engine, "composition_weights_", None) is not None
            else []
        ) + (
            ["cross"] if getattr(engine, "cross_weights_", None) is not None else []
        ),
        trained_at=payload["timestamp"],
        extra={
            "model_type": "rating_engine",
            "calibration_temperature": calibrator.temperature_,
            # Named weights rather than a bare vector: a manifest is read by a
            # person deciding whether to trust a deployment.
            "cross_weights": (
                None if getattr(engine, "cross_weights_", None) is None
                else dict(zip(composition.CROSS_NAMES,
                              [float(v) for v in engine.cross_weights_]))
            ),
            "composition_weights": (
                None if getattr(engine, "composition_weights_", None) is None
                else dict(zip(composition.FEATURE_NAMES,
                              [float(v) for v in engine.composition_weights_]))
            ),
            "config": payload["config"],
            "corpus": payload["corpus"],
            "test_results": payload["results"],
        },
    )
    path = artifact.parent / model_manifest.MANIFEST_FILENAME
    with path.open("w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
    return path
