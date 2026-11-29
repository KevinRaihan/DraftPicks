# Contributing

## The one rule that matters

**Do not report a number you have not measured against the right baseline.**

Four items on this project's backlog turned out to rest on numbers compared to
the wrong thing. Measuring them properly reversed three of them. The composition
term's apparent +0.0019 was scored against a logistic baseline worse than the
engine's own calibrated output; its true value is +0.00107. A tuning change that
looked free cost 0.0015 nats. A "200 ms" hot path measured 9.9 ms.

So: state the baseline, state the sample size, and prefer a recorded negative
result to a quiet retraction. `docs/04-ml/Pick-Ranking-Negative.md` exists
because ranking picks by popularity failed, and writing that down is what stops
it being proposed again.

## Setup

```bash
python -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cd frontend && npm install
```

You will also need a corpus and a fitted engine — see [Quick start](README.md#quick-start).
Neither is tracked.

## Before you open a pull request

```bash
.venv/bin/python -m pipeline.verify              # nine invariants; no corpus needed
.venv/bin/python backend/scripts/check_hero_images.py
cd frontend && npm run lint && npm run build && npm run smoke
```

If you retrained the model, also run the regression gate:

```bash
.venv/bin/python -m pipeline.train_rating --save
.venv/bin/python -m pipeline.check_regression
```

It compares rolling log loss, rolling accuracy and pick-ranking margin against
`metrics/baseline.json`. A retrain that loses on any of them needs a stated
reason, not a new baseline.

CI runs everything except the regression gate, which cannot run on a runner:
the corpus is untracked, so there are no games there to evaluate against.

## Changing the model

Anything that alters `pipeline/rating/` must keep the invariants passing.
`pipeline/verify.py` runs them on a synthetic corpus, so it is fast and needs no
data. The one that catches the most is antisymmetry: with the side term
removed, `f(A, B)` must equal `1 − f(B, A)`. A violation raises nothing — it
just quietly makes the engine prefer blue.

A new term in the decomposition must be *nameable*. Every contribution the model
makes is surfaced in the UI as rating points attributed to a cause, so a term
that cannot be explained in one line does not belong in an additive model whose
entire purpose is explanation. See
[ADR-0002](docs/06-decisions/ADR-0002-Rating-Engine-Over-Neural-Net.md).

## Changing the data layer

Liquipedia's API Terms of Use prohibit automated access to generated HTML
pages. Use the MediaWiki API only, with a contact User-Agent and the documented
rate limits — one `action=parse` request per 30 seconds. See
[ADR-0003](docs/06-decisions/ADR-0003-Liquipedia-MediaWiki-Not-Scraping.md).

Splits are temporal, never random. A random split over draft data leaks the
future into the past; that is what produced v1's unreal 79.8% accuracy.

## Changing the UI

Missing data renders as an explicit empty state. Never substitute a plausible
value, a zero, or a dash that reads like a measurement
([ADR-0007](docs/06-decisions/ADR-0007-No-Fabricated-Data.md)).

`npm run smoke` renders the console with the API stubbed. It exists because
`vite build` proves the module graph resolves but not that a component runs —
the smoke test is what caught a panel silently losing its heading.

## Documentation

`docs/` is an Obsidian vault and the project's memory: code says *what*, the
vault says *why*. A change with a reason worth keeping gets a note. Decisions
get an ADR — numbered, dated, and immutable once decided; supersede rather than
edit. Templates are in `docs/99-meta/templates/`.

## Commits

Conventional-commit prefixes (`feat:`, `fix:`, `docs:`, `refactor:`, `ci:`,
`test:`). The subject says what changed; the body says why it was worth
changing.
