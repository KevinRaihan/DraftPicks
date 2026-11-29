---
title: ADR-0004 Manifest contract between training and serving
tags: [adr, ml, status/decided]
status: decided
date: 2026-08-30
phase: P0
---

# ADR-0004 · Every model artifact carries a manifest, verified at load

## Context
Hero IDs come from `sorted(all_heroes)`, so inserting one hero shifts every
subsequent ID. A model trained before the insertion reads later IDs as
different heroes — silently, with no error, returning a confident probability
computed from the wrong heroes.

This was live: model trained 2025-12-11 against 129 heroes, `hero_stats.json`
rebuilt 2025-12-13 with 131. Undetected for eight months.

## Decision
Deploy writes `model_manifest.json` beside every copy of the model, recording
an order-independent fingerprint of the hero index, the feature schema, and the
library versions that produced the pickle. Deploy **refuses** if it cannot
fingerprint.

The backend verifies on load. On proven skew it **refuses to predict**,
returning the 0.5 prior rather than a wrong number, and reports the verdict at
`GET /health/model`.

## Rationale
Silent correctness failures are the worst class of bug in a system whose whole
output is a number a human will trust. Refusing to answer is strictly better
than answering wrongly with confidence.

## Consequences
- Deploys can now fail; that is the point.
- Pre-contract artifacts report `unverified` and are served with a warning
  rather than blocked, to avoid bricking on upgrade.
- Extended in P5 with a corpus hash and MLflow run linkage.

Implementation: [[Model-Manifest-Contract]].
