# Backend

FastAPI service fronting the rating engine. The console API lives at
`/api/v2`; interactive docs at `http://localhost:8000/docs`.

## Run

From the repository root, `./run-dev.sh` starts this alongside the frontend.
To run it alone:

```bash
cd backend
../.venv/bin/python -m uvicorn app.main:app --reload --port 8000
```

It must be started from `backend/`, because `app.core.config` and the model
loader resolve paths relative to it.

Two things must exist first, and neither is tracked:

- `backend/data/mlbb.db` — build with `python -m pipeline.ingest --discover`
- `models/rating_engine.joblib` — build with `python -m pipeline.train_rating --save`

`/health/model` reports whether the loaded artifact is stale and whether the
runtime's library versions have drifted from the ones that fitted it.

## Layout

```
app/
  main.py                 app, CORS, router mounting
  core/config.py          settings
  api/endpoints/
    console.py            the 13 console routes
    health.py             liveness, model staleness
  services/
    rating_service.py     loads the engine; evaluate, suggest, threats, paths
    meta_service.py       patch-window statistics, book move, role rates
    draft_spec.py         canonical pick/ban sequence, shared with the frontend
    model_manifest.py     train/serve consistency guard
  schemas/                request and response models
scripts/
  check_hero_images.py    portrait coverage guard (run by CI)
  download_hero_images.py refetch portraits from the Arena API
data/                     corpus and hero reference (mlbb.db untracked)
```

## Notes

The v1 API — `/api/v1/*`, the MCTS service, the Markov predictor, the
VotingClassifier model service and the SQLAlchemy ORM layer — was deleted on
2026-09-02 and 2026-09-04. It had four known defects, the console called none
of it, and its own frontend had already been unmounted. It remains in git
history at tag `v1.2-legacy`.

The `/api/v2` prefix is kept because renaming a working URL is a cost with no
benefit.
