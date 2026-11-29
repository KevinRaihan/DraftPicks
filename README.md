# MLBB Draft Recommender

A draft assistant for competitive Mobile Legends: Bang Bang. It estimates the
win probability of a draft state, recommends the next pick or ban, and shows
the evidence behind every number it prints.

Built on 31,965 professional games parsed from Liquipedia, spanning 117 game
patches and 1,876 tournaments (through 2026-11-28).

> **How well does it work?** On held-out future games it predicts the winner
> **55.8%** of the time, against a **50.6%** side-only baseline. That gap is
> small, and it is real — measured on games played after every game it was
> trained on, pooled over six rolling origins (`n = 5,818`). Anyone claiming
> much more than this from pro draft data alone is measuring something wrong;
> the section on [honest numbers](#honest-numbers) explains why.

## What it does

**Predicts.** Given the heroes on each side at any point in the draft, it
returns a win probability with a breakdown: how much came from each hero, from
duo synergies, from matchups against the opposing lineup, from what the bans
denied, and from lineup composition.

**Recommends.** The next action is ranked differently depending on where the
draft is, because the useful question changes:

| Phase | Ranking | Question it answers |
|---|---|---|
| Opening 6 bans | **Book move** | What does everyone ban here, this patch? |
| Later bans | **Threat denial** | What is worth most *to the opponent*, given their lineup? |
| Picks | **Role-grouped rating** | Best hero for each role slot still open? |

The opening-ban book comes from measured presence in the current patch window
rather than from the model, for the same reason chess engines do not search
from move one: with no information on the board, the model's ranking is nearly
constant, and the meta's own answer is better. After six bans the board carries
information, and the model takes over. During pick phases, candidates are
grouped by open role and default to per-role patch pick rate, with a clickable
`Δ wp` column header to sort within each role group by the model's board view.

**Shows its work.** Every recommendation opens into the games behind it — the
sample size, the patch window, the win rate, and what the model actually did
with them. Missing data renders as an explicit empty state, never as a
plausible-looking substitute
([ADR-0007](docs/06-decisions/ADR-0007-No-Fabricated-Data.md)).

## Modes

The console runs in two modes
([ADR-0008](docs/06-decisions/ADR-0008-Two-Visualization-Modes.md)): an
executive mode showing the decision, and an expert mode showing the depth-3
draft sequence tree, path comparison, attribution waterfall, and meta
sparklines.

## Quick start

Requires Python 3.12+ and Node 20+.

### Fast local demo (no Liquipedia ingest)

Neither the corpus (`backend/data/mlbb.db`) nor the fitted engine
(`models/rating_engine.joblib`) is tracked. To boot the full console in seconds
with a synthetic demo corpus (`source='synthetic_demo'`, never mixed with real
pro statistics):

```bash
git clone https://github.com/KevinRaihan/DraftPicks.git
cd DraftPicks

python3.12 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt

.venv/bin/python -m pipeline.seed_demo
./run-dev.sh
```

### Full Liquipedia corpus

Liquipedia's API Terms of Use require a contact address in the `User-Agent`.
Copy `.env.example` to `.env` and set `LIQUIPEDIA_CONTACT`:

```bash
cp .env.example .env
# Edit .env and set LIQUIPEDIA_CONTACT=you@example.com

# Sync hero roster & aliases, ingest drafts (~5 min batched via action=query),
# parse patch balance changes, and verify hero roles
.venv/bin/python -m pipeline.sync_heroes --fetch-aliases
.venv/bin/python -m pipeline.ingest --discover
.venv/bin/python -m pipeline.ingest_patches
.venv/bin/python -m pipeline.backfill_hero_roles

# Optional: fetch hero portraits locally (monogram fallback is used otherwise)
.venv/bin/python backend/scripts/download_hero_images.py
.venv/bin/python backend/scripts/check_hero_images.py --strict

# Fit the rating engine and verify no regression
.venv/bin/python -m pipeline.train_rating --save
.venv/bin/python -m pipeline.check_regression

./run-dev.sh
```

For later tournament refreshes, run `python -m pipeline.ingest --discover --incremental`
to batch-check revision IDs and refetch only new or updated tournament pages.

`run-dev.sh` starts the API on `:8000` (docs at `/docs`) and the console on
`:5173`, and stops both on Ctrl-C.

## How the model works

An **additive rating model** in log-odds space, not a neural network. The
choice was deliberate
([ADR-0002](docs/06-decisions/ADR-0002-Rating-Engine-Over-Neural-Net.md)): with
133 heroes the median hero *pair* appears in about five games, so there is not
enough data to learn interactions freely, and a model that cannot explain
itself is useless for a tool whose entire job is explaining a draft.

Win probability decomposes into named terms that sum:

```
logit(p_blue) = side
              + Σ hero strength        (per picked hero, patch-weighted)
              + Σ duo synergy          (shrunk toward zero on thin samples)
              + Σ matchup              (blue hero vs red hero)
              + ban denial             (what each side removed from the other)
              + composition            (archetype balance of each lineup)
              + cross-composition      (how the lineups answer each other)
```

Every term is a rating-point contribution the UI can name, so a recommendation
is never a bare score. Details in
[Rating-Engine](docs/04-ml/Rating-Engine.md).

Supporting pieces:

- **Patch-aware weighting** — evidence decays by patches elapsed and by how
  much the hero was actually changed, not by calendar time. This reversed the
  model's first, negative result
  ([Patch-Aware-Weighting](docs/04-ml/Patch-Aware-Weighting.md)).
- **Role feasibility** — candidates are filtered by bipartite matching over the
  five role slots, so a suggestion is only offered if the resulting five heroes
  can actually be assigned to five distinct roles
  ([Role-Feasibility](docs/04-ml/Role-Feasibility.md)).
- **Temperature calibration** — the raw model is overconfident; a fitted
  temperature (`1.10`) cuts test expected calibration error from `0.0191` to
  `0.0043`.

### Invariants

Some failures are silent. An antisymmetry violation does not raise an
exception; it just quietly makes the engine prefer blue. Fifteen invariants
that hold by construction are checked on every push against synthetic data, so
they need no corpus to run:

```bash
.venv/bin/python -m pipeline.verify
```

The sharpest is antisymmetry: `f(A, B) = 1 − f(B, A)` once the side term is
removed. Measured max violation is `1.4e-13` over 2,000 test drafts.

## Honest numbers

All figures are from [metrics/rating_metrics.json](metrics/rating_metrics.json),
on games played strictly after every game used to fit the model (six-fold
rolling origin, `n = 5,818`).

| Model | Log loss | Accuracy | ECE |
|---|---|---|---|
| Always-blue baseline | 0.6931 | 50.6% | 0.0045 |
| Hero ratings only | 0.6955 | 52.6% | 0.0392 |
| **Full engine** | **0.6850** | **55.8%** | **0.0138** |

Ranking quality, over 997 real held-out draft decisions with a mean of 103
legal candidates each:

| | Model | Chance |
|---|---|---|
| Pro's actual pick in top 5 | 11.4% | 5.2% |
| Pro's actual pick in top 10 | 19.6% | 10.4% |

Better than chance, and not by much. Three things limit it, all documented
rather than papered over:

1. **The corpus carries no draft order.** Liquipedia records picks by role
   slot, not by the sequence they were made in. So "what did they pick third"
   is not answerable from this data, and the model cannot learn a pick policy
   from it.
2. **Interactions are data-starved.** The median hero pair has five games. Duo
   and matchup terms are shrunk hard toward zero, which is correct and also
   means they carry little.
3. **Pro drafts are close to balanced by construction.** Both teams are good at
   this. A large exploitable edge in the draft would be a finding about the
   competitive scene, not about the model.

Two things that seemed like they should work, were tried, and did not:

- **Archetype-pooled synergy priors** — the raw rates turned out to be hero
  strength that the hero term had already claimed. Residual 0.22 pp
  ([Hero-Attributes-Evaluation](docs/04-ml/Hero-Attributes-Evaluation.md)).
- **Ranking picks by global popularity** — scored 0.0005 agreement against the
  model's 0.0087
  ([Pick-Ranking-Negative](docs/04-ml/Pick-Ranking-Negative.md)).

Both are written up, so neither gets proposed again.

## Data

| | |
|---|---|
| Source | Liquipedia MediaWiki API (`action=query`) |
| Tournament pages | 1,876 |
| Games parsed | 69,296 |
| Games usable (full 10-ban draft) | 36,778 |
| **Games used for training** (tier ≤ 3, side known) | **31,965** |
| Span | 2020-08-28 → 2026-11-28 |
| Heroes | 133 |
| Patches | 117 dated, with 1,701 balance changes |

Split temporally, never randomly: 20,943 train / 4,488 validation / 4,488 test,
plus a six-fold rolling origin. A random split over draft data leaks the future
into the past, which is what the inherited v1 system did and why its reported
79.8% accuracy was not real
([Known-Model-Defects](docs/04-ml/Known-Model-Defects.md)).

**Liquipedia terms.** HTML scraping is prohibited by their API Terms of Use, so
this project uses only the MediaWiki API (`action=query`), with a contact
User-Agent and the documented rate limits
([ADR-0003](docs/06-decisions/ADR-0003-Liquipedia-MediaWiki-Not-Scraping.md)).
Their data is CC-BY-SA 3.0. The console carries the required credit line in
its shell header, and `npm run smoke` asserts it is there. If you fork this,
keep it.

## Layout

```
pipeline/            data in, model out
  sources/           Liquipedia MediaWiki client, wikitext parsing, hero/patch sync
  rating/            engine, composition, role feasibility, threat, tuning, evaluation
  experiments/       one-off studies; each one backs a document in docs/04-ml
  sync_heroes.py     hero table bootstrap and Module:HeroNames sync
  ingest.py          tournament pages   → game table (batched + --incremental)
  ingest_patches.py  patch pages        → patch, hero_change, game.patch
  corpus.py          game table         → training frames, temporal splits
  meta.py            patch-window presence, ban priority, book move
  seed_demo.py       synthetic local corpus and model for UI development
  train_rating.py    fit, tune, evaluate, save
  verify.py          15 invariants, no corpus required
  e2e_suite.py       live HTTP user-story and draft-permutation E2E suite
backend/app/         FastAPI; the console API at /api/v2
frontend/src/console/  React 19 + Vite; the draft console
docs/                design notes, evaluation records, and ADRs
metrics/             evaluation output and regression baseline
```

## API

Thirteen console routes under `/api/v2`, plus health. Interactive docs at
`http://localhost:8000/docs`.

| Endpoint | Purpose |
|---|---|
| `POST /draft/evaluate` | Win probability for a draft state, with term breakdown |
| `POST /draft/suggest` | Ranked next actions — book, threat, or role-grouped |
| `POST /draft/paths` | Compare candidate continuations |
| `POST /threats` | What the opponent most wants, for denial bans |
| `GET  /book` | Opening-ban book for a patch window |
| `POST /composition` | Early/late game tempo of a lineup |
| `POST /evidence` | The games, CI, and shrinkage behind a number |
| `GET  /meta`, `/meta/trend`, `/meta/tempo`, `/meta/changes` | Patch-window statistics |
| `GET  /heroes`, `/spec` | Hero table; canonical draft sequence |
| `GET  /health`, `/health/model` | Liveness, manifest verification, staleness, and env drift |

## Documentation

`docs/` is the reasoning record of the project — why each decision was taken,
what was measured, and what failed. It reads as plain Markdown on GitHub or as
an Obsidian vault.

- [Home](docs/00-index/Home.md) — map of everything
- [Project-Status](docs/00-index/Project-Status.md) — rewrite history
- [Backlog](docs/00-index/Backlog.md) — open items and rejected ideas
- [System-Overview](docs/02-architecture/System-Overview.md) — how it fits together
- [Eval-Protocol](docs/04-ml/Eval-Protocol.md) — what a model must show before it may claim to be good
- [Audit-2026-08](docs/02-architecture/Audit-2026-08.md) — what was wrong with the inherited v1 system

Decisions are ADRs, numbered and dated, in `docs/06-decisions/`.

## Development

```bash
.venv/bin/python -m pipeline.verify              # 15 corpus-free invariants
.venv/bin/python -m pipeline.e2e_suite --games 400  # live HTTP user stories + permutation audit
.venv/bin/python -m pipeline.check_regression    # gate a retrain against metrics/baseline.json
.venv/bin/python backend/scripts/check_hero_images.py

cd frontend && npm run lint && npm run build && npm run smoke
```

CI runs the invariants, the live HTTP E2E and permutation suite, the portrait
guard, lint, build, and render smoke tests on every push. It cannot run the
Liquipedia evaluation suite because the corpus is untracked; `check_regression.py`
runs locally after training.

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

Code is [MIT](LICENSE).

Match data derives from Liquipedia and stays CC-BY-SA 3.0 — attribution and
share-alike apply if you redistribute it.

Mobile Legends: Bang Bang, its heroes, and its artwork are trademarks of
Moonton. This project is unaffiliated with and unendorsed by Moonton. Hero
portraits are not redistributed in this repository; run
`backend/scripts/download_hero_images.py` locally to fetch them, or omit them
to use the built-in monogram fallback.
