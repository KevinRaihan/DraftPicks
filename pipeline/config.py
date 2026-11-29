"""
Pipeline paths.

Everything the pipeline reads or writes hangs off PROJECT_ROOT, so the stages
can be run from any working directory:

    python -m pipeline.ingest --discover
    python -m pipeline.train_rating --save

The v1 configuration objects (DataConfig, ModelConfig, FeatureConfig,
get_device) were deleted along with the ensemble pipeline on 2026-09-04. They
described a model that no longer exists; the rating engine's hyper-parameters
live in RatingConfig, next to the engine that uses them.
"""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent

DATA_DIR = PROJECT_ROOT / "data"
MODELS_DIR = Path(os.environ.get("DRAFTPICKS_MODELS_DIR") or (PROJECT_ROOT / "models"))
METRICS_DIR = PROJECT_ROOT / "metrics"
BACKEND_DATA_DIR = Path(
    os.environ.get("DRAFTPICKS_DATA_DIR") or (PROJECT_ROOT / "backend" / "data")
)

# Created on import so a fresh clone can train and report without mkdir steps.
# DATA_DIR and BACKEND_DATA_DIR are deliberately not created here: an absent
# corpus should fail loudly at the point of use, not present as an empty
# directory that looks provisioned.
for _dir in (MODELS_DIR, METRICS_DIR):
    _dir.mkdir(parents=True, exist_ok=True)
