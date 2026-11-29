---
title: Model Manifest Contract
tags: [ml, status/decided]
status: decided
updated: 2026-08-30
---

# Model Manifest Contract

Landed in P0. `backend/app/services/model_manifest.py`.

## The failure it prevents

Hero IDs are assigned by `sorted(all_heroes)`. Insert one hero and **every ID
after it alphabetically shifts by one**. A model trained before the insertion
reads every subsequent ID as a different hero.

This is silent. There is no exception, no shape error — the feature vector is
still 34 floats of the right dtype. The model returns a confident probability
computed from the wrong heroes.

It happened: model trained 2025-12-11 against 129 heroes, `hero_stats.json`
rebuilt 2025-12-13 with 131. It went unnoticed for eight months.

## The contract

On save, `pipeline/app_manifest.py` writes `model_manifest.json` beside the
model artifact. (Before 2026-09-04 this was `compare_and_deploy.py`, deleted
with the v1 pipeline; the contract is unchanged, and `training_env` no longer
probes xgboost or lightgbm because no artifact contains them.)

```json
{
  "manifest_version": 1,
  "trained_at": "...",
  "model_sha256": "...",
  "hero_index_sha256": "15b48a16...",
  "n_heroes": 131,
  "n_features": 34,
  "feature_names": ["blue_hero_1", "..."],
  "training_env": { "scikit-learn": "...", "xgboost": "...", "...": "..." }
}
```

The hero-index fingerprint is order- and formatting-independent: the same
mapping always yields the same digest.

Deploy **refuses** if it cannot fingerprint the hero index.

## Enforcement at serve time

`model_service.load_model` verifies the manifest against the `hero_stats.json`
it is about to serve, yielding one of:

| Status | Meaning | Behaviour |
|---|---|---|
| `ok` | Fingerprints match | Serve normally |
| `skew` | Proven mismatch | **Refuse to predict** — return the 0.5 prior, log loudly |
| `unverified` | No manifest (pre-contract artifact) | Serve, warn |
| `no_model` | Nothing loaded | Prior |

Refusing rather than degrading quietly is deliberate: a wrong win probability
presented as a right one is worse than no number.

Library-version drift against `training_env` is reported as a warning, because
a sklearn `VotingClassifier` holding XGBoost and LightGBM estimators is only
reliably loadable by the versions that wrote it.

## Visibility

- `GET /health` — one-word verdict.
- `GET /health/model` — full report, reasons, remediation.

Verified in both directions during P0: a tampered manifest produced status
`skew`, `trustworthy: false`, and a refused prediction returning `0.5`.

## Extension in P5

Add `data_sha256` over the training corpus, and register every run in MLflow so
the manifest points at a reproducible experiment.

Related: [[Known-Model-Defects]] · [[Eval-Protocol]]
