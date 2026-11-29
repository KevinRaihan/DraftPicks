---
title: System Overview
tags: [architecture, status/living]
status: living
updated: 2026-09-04
---

# System Overview

How the system fits together after the P0–P4 rewrite. For what it replaced,
see [[Audit-2026-08]]; for the phase plan, [[Rewrite-Plan]].

## As it stands

```
Liquipedia MediaWiki API          1 action=parse / 30 s, contact User-Agent
        │                         [[ADR-0003-Liquipedia-MediaWiki-Not-Scraping]]
        ▼
pipeline/sources/                 liquipedia_mw.py, wikitext.py, heroes.py,
                                  patches.py, store.py
        │
pipeline/ingest.py                tournament pages   → game table
pipeline/ingest_patches.py        patch pages        → patch, hero_change
pipeline/backfill_hero_roles.py   operator-supplied hero attributes
        │
        ▼
backend/data/mlbb.db              66,952 games, 1,806 tournaments, 133 heroes,
                                  113 patches. Untracked.
        │
pipeline/corpus.py                usable games → training frames, temporal and
                                  rolling-origin splits, observed role slots
pipeline/meta.py                  patch-window presence, ban priority,
                                  book move, threat table, role pick rates
pipeline/tempo.py                 early/late strength from game duration
        │
        ▼
pipeline/train_rating.py          fit → tune priors → calibrate → evaluate
  pipeline/rating/engine.py         the additive model
  pipeline/rating/composition.py    lineup and cross-team archetype terms
  pipeline/rating/roles.py          bipartite role feasibility
  pipeline/rating/threat.py         value-to-opponent ranking
  pipeline/rating/tune.py           priors, tie-broken on pick agreement
  pipeline/rating/calibrate.py      temperature
  pipeline/rating/evaluate.py       antisymmetry and the metric suite
        │
        ├──→ models/rating_engine.joblib  + model_manifest.json  (untracked)
        └──→ metrics/rating_metrics.json
        │
        ▼
FastAPI  backend/app
  services/rating_service.py      evaluate, suggest, threats, paths
  services/meta_service.py        patch-window statistics, book, role rates
  services/draft_spec.py          canonical sequence, served to the frontend
  services/model_manifest.py      train/serve consistency guard
  api/endpoints/console.py        13 routes under /api/v2
  api/endpoints/health.py         liveness, model staleness, env drift
        │
        ▼
React 19 + Vite  frontend/src/console
  ConsoleApp.jsx                  shell, executive/expert modes
  state/useDraft.js               draft state, driven by /api/v2/spec
  components/                     rails, suggestions, evidence, sequence tree,
                                  composition, meta, attribution
```

## Guard rails

| Guard | Runs | Catches |
|---|---|---|
| `pipeline/verify.py` | CI, every push | Nine invariants that hold by construction — antisymmetry, composition centring, role matching, sequence round-trip. No corpus needed. |
| `pipeline/check_regression.py` | Locally, after a retrain | Rolling log loss, rolling accuracy and pick-ranking margin against `metrics/baseline.json`. |
| `backend/scripts/check_hero_images.py` | CI | Portrait coverage; skips itself when the corpus is absent. |
| `frontend` lint · build · smoke | CI, blocking | Lint violations, unresolved modules, and components that build but do not render. |
| `services/model_manifest.py` | Every model load | An artifact whose hero index does not match the data it serves. See [[Model-Manifest-Contract]]. |

CI cannot run the evaluation suite: the corpus is untracked, so there are no
games on the runner. That is why the regression gate is a local step.

## What survives from v1

The FastAPI shell, the SQLite store, and `model_manifest.py`. Nothing else.

The v1 model path — `extract_data.py`, `feature_engineering.py` (leaked the
target), `train_ensemble.py` and `train_neural.py` (random split),
`compare_and_deploy.py`, `refresh_data.py` (LiquipediaDB v3, now
enterprise-only) — was deleted on 2026-09-04, along with the v1 API,
the MCTS and Markov services, the SQLAlchemy ORM layer and the v1 test files.
All of it remains in git history at tag `v1.2-legacy`.

Deleting rather than keeping was the right call for one specific reason: those
files were the only thing in the repository that still described the system as
an ensemble over engineered features, and a reader browsing `pipeline/` had no
way to tell which half was live.

## Structural decisions this shape encodes

- **One draft spec**, served by the backend and consumed by the frontend, which
  ended the v1 sequence mismatch. See [[Draft-Format]] and
  [[ADR-0006-Draft-Sequence]].
- **An additive model, not a neural net** — every contribution must be
  nameable, because explanation is the product. See
  [[ADR-0002-Rating-Engine-Over-Neural-Net]].
- **Patch-indexed evidence, not calendar-indexed.** See [[Patch-Aware-Weighting]].
- **Temporal splits only.** A random split leaks the future; see
  [[Known-Model-Defects]].
- **No fabricated data** anywhere in the UI. See [[ADR-0007-No-Fabricated-Data]].

Related: [[Audit-2026-08]] · [[Rewrite-Plan]] · [[Project-Status]] · [[Rating-Engine]]
