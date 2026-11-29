---
title: Backlog
tags: [moc, status/living]
status: living
updated: 2026-09-04
---

# Backlog

Everything known and not done, as of 2026-09-04. Ordered within each section
by what I would pick up first.

Items here are **open**; each says why it matters and what would close it,
because a backlog line without a reason gets re-litigated every time it is
read. What closed on 2026-09-01 is listed at the foot of this file, and the
wider history lives in [[Project-Status]].

**The theme of 2026-09-01.** Four separate items on this list turned out to be
justified by a number measured against the wrong thing, and measuring them
properly reversed three of them:

- the archetype-pair prior's z-scores double-counted games and its win rates
  were raw, so the hero term had already claimed most of the effect;
- composition's +0.0019 was scored against a logistic baseline *worse* than the
  engine's own calibrated output;
- "the tuner trades recommendations for log loss" was wrong — log loss is flat
  across the whole prior range;
- "~200 ms recomputing candidates server-side" was wrong — that path takes
  9.9 ms.

The habit worth keeping: **measure against the model you have, not against a
convenient stand-in**, and state the chance level for the set actually ranked.

---

## Priority order (set 2026-09-02)

Ranked on measured value per unit of work, not on section order. The numbers
in brackets are the item numbers below.

| # | What | Why it is here |
|---|---|---|
| ~~P1~~ | ~~Ban book move~~ | **Shipped 2026-09-02** — [[Ban-Book-Move]] |
| ~~P2~~ | ~~Threat list, and denial-based later bans~~ | **Shipped 2026-09-02** — [[Threat-Denial]] |
| ~~P3~~ | ~~Prior retune + tie-break~~ | **Shipped 2026-09-02** — 1500 chosen by tie-break; log loss unchanged, accuracy up, top-5 agreement 1.59× chance |
| ~~P4~~ | ~~Cross-team composition~~ | **Shipped 2026-09-02** — +0.00060 nats at four picks a side (p = 0.998); rolling origin 0.6862 → 0.6856 — [[Lineup-Composition]] |
| ~~P5~~ | ~~Vendor the portraits~~ | **Done 2026-09-02** — they were already vendored; added a coverage guard and the re-fetch drill |
| ~~P6~~ | ~~CI runs the evaluation suite~~ | **Partly done 2026-09-02** — invariants in CI, regression gate locally; CI still cannot evaluate without the corpus |
| ~~P7~~ | ~~Fate of the v1 endpoints~~ | **Deleted 2026-09-02** — four defects closed by removing the code that held them |
| ~~P9~~ | ~~Role table, measured~~ | **Done 2026-09-02** — false rejections 6.45% → 0.78% |
| ~~P10~~ | ~~Rank picks by popularity~~ | **Rejected 2026-09-02** on measurement — [[Pick-Ranking-Negative]] |
| **P11** | Tablet verification [5, 6] | Deprioritised by the owner 2026-09-02, and blocked on a `netsh portproxy` only the owner can run |

Everything else open is either blocked upstream (item 4), waiting on the tablet,
or a measurement nobody has taken yet (item 8). The decisions that remain are
listed in each item.

---

## Model

### 0. Ban book move — **shipped 2026-09-02**

Closed. Kept here rather than moved to the closed table because the second-order
use is still open. See [[Ban-Book-Move]].

Opening bans (sequence indices 0–5, phase `ban_1`) now rank by how often
professionals ban a hero before the first pick in the chosen patch window, not
by hero rating. The model returns for picks and for the later ban phase.

**Reading intent from an unbanned hero: closed, will not build** (owner,
2026-09-02). The asymmetry is the reason. A ban is an unambiguous statement —
they want that hero out of the game. *Not* banning is three different
statements wearing the same face: they want it, they cannot play it, or they
know how to counter it and left it as bait. The first is a signal; the other
two are noise, and one of them is a deliberate bluff. Nothing in the corpus
separates them, so the honest move is to show the book and let the drafter
read the room.

The **later ban phase** is now item [3] and priority P2.

### 1. The suggestion list barely depends on the draft — *partly answered*

Across 250 role-filtered decisions the top five is drawn from **13–24 distinct
heroes**, and one hero appears in 100% of them at every prior above 750.

Structural, not a tuning fault. At prior=300 duo delta sd is 0.86 against a
hero-rating sd of 11.38, and the median pair has five games — no prior can make
a term informative on evidence that thin.

**Answered for bans, and now for picks.** [[Ban-Book-Move]] and
[[Threat-Denial]] fixed all ten bans. Ranking picks by *global* pick rate was
tried and failed ([[Pick-Ranking-Negative]]) — bans have no slot structure and
picks do. Grouping picks by open role and ranking within each group shipped on
2026-09-02, which is the form that measured five times better than the model,
with the drafter supplying the conditioning the console cannot infer.

**What is still true:** the *model's* own pick ranking is unchanged and still
near-constant. The Δ wp column shows it beside the role-grouped order, so the
disagreement is visible rather than hidden. Fixing the model's ranking itself
would need interaction evidence the corpus does not have.

### 2. Later bans and the opening book are two of three rankings — the third is untouched

Closed on 2026-09-02: the opening bans use [[Ban-Book-Move]], the later bans use
[[Threat-Denial]], and `tune_priors` now breaks ties on pick agreement, which
moved the interaction prior from 12000 to 1500 at no cost in log loss.

What remains is **picks**, which still rank by the model. Top-5 agreement is
0.1017 against a chance level of 0.0641 — 1.59× chance, real but not strong —
and the ranking is still dominated by a per-hero constant.

Cross-team composition shipped the same day and is the first thing that makes a
*pick* answer the opponent, but it is worth +0.0006 nats and only fires from
four picks a side. It does not move the top of the list. The underlying problem
is item 1, and nothing currently queued addresses it.

### 3. Ban term: leave it (decided 2026-09-02)

Bans contribute +3.92 win-probability points against +0.34 for heroes, and the
term partly encodes team strength rather than denial — a strong team's bans look
valuable because strong teams win.

**Decided: leave it.** It no longer ranks anything; book and threat rank all ten
bans now. It only contributes to the win-probability estimate, where it earns
its place — removing it drops the engine below the side baseline. The confound
is real and is recorded here, but nothing downstream acts on it any more.

---

## Data

### 4. Player rosters

Deferred by decision, still wanted. See [[Backlog-Player-Rosters]] — the
wikitext carries only `{{TeamOpponent|name}}`, and per-player data is an LPDB
(enterprise) field.

## Known and accepted · not open work

Recorded so they are not rediscovered as bugs. All four were deliberate
decisions; none is actionable. Closed as accepted on 2026-09-02.

| | Why it stays |
|---|---|
| 2,272 usable games carry no patch | They predate the first recorded patch release. NULL rather than pushed onto the earliest known patch, so they are excluded from per-patch views — [[Patch-Timeline]] |
| Three tournament pages have no resolvable tier | Their parent pages do not exist upstream; they stay untiered and excluded by `max_tier` — [[Tier-Inheritance-Bug]] |
| `Yuki` in Patch 1.5.08 matches no hero | Logged as a warning and skipped rather than invented. Likely scrapped or renamed |
| 28 duplicate games (0.1%) | Same draft and date on two tournament pages. Below the level that would affect anything, and checked rather than assumed |

---

---

## Frontend — P4d

Keyboard parity, uneven empty states and the flat Δ wp column were closed on
2026-09-01 and are no longer listed.

### 5. The console's ~200 ms per action is not server compute

Measured 2026-09-01, and this item's original premise was wrong. The endpoint
answers a *distinct* draft state in **9.9 ms** on average (min 2.8, max 79)
with a 3.9 KB body, and the 133 candidate evaluations inside it take **3.3 ms**.
Ranking candidates was never the cost.

An exact LRU cache on the full draft state was added anyway — it takes a
repeated state to 2.8 ms and cannot serve anything stale, because the key *is*
the input. But it does not address the number in the title: during a live draft
every action produces a new state, so the cache never hits on the critical
path. It helps undo, redo and mode toggles.

What remains is on the client: the console fires four requests per action
(evaluate, suggest, composition, paths) and re-renders the whole shell. That is
where the time is, and it has not been profiled.

---

## Inherited defects — **deleted 2026-09-02**

All four are gone, along with the code that held them. The v1 API had four
known defects, the console called none of it, and its own frontend had already
been unmounted — so fixing a value function nothing invoked would have bought
nothing.

Removed: the `draft`, `heroes` and `recommendations` routers; `mcts_service`,
`model_service`, `prediction_service`, `draft_context_engine` and `validators`;
three verification scripts; and the entire unmounted v1 frontend
(`App.jsx`, `api/`, `features/`, `components/`, `contexts/`, `lib/`,
`services/`, `assets/`).

`/health` and `/health/model` were rewritten rather than deleted. They had been
reporting on `model_service` — the v1 model the console never called — which is
worse than having no health endpoint: it answered "ok" while the thing actually
serving requests went unexamined. They now report the rating engine, its hero
and role counts, which terms it carries, and the window it was fitted on.

That last one closes the reason `run-dev.sh` had to start the API from
`backend/`: `mcts_service` opened the database at import time on a relative
path, and `mcts_service` no longer exists.

---

## Tracking / MLOps — **partly done 2026-09-02**

Two gates now exist, split by what each can actually reach.

**`python -m pipeline.verify`** — nine invariants on a synthetic corpus, no
database needed, so it runs in CI on every push. These are the failures that are
silent: an antisymmetry violation does not raise, it just quietly makes the
engine prefer blue. It covers elo round-trips, engine antisymmetry with and
without the cross term, composition centring, cross-term antisymmetry and its
four-pick gate, role feasibility (including that absent evidence never
disqualifies while an empty option list does), the draft sequence round-trip,
the book refusing a thin window, and the threat list dropping heroes with no
evidence.

**`python -m pipeline.check_regression`** — compares
`metrics/rating_metrics.json` against a committed baseline and fails on a
regression beyond tolerance. Runs locally after training, because it needs the
corpus. It gates **pick agreement as well as log loss**, because the two come
apart: every interaction prior from 300 to 12000 sits within 0.0005 nats while
top-5 agreement moves 15%, so a gate on loss alone would have waved through
exactly the regression that motivated building it.

`.github/workflows/ci.yml` runs the invariants, the portrait coverage guard, and
the frontend lint and build.

### Still open

- **CI cannot run the evaluation suite**, and will not while the corpus is
  untracked. `check_regression` is a local discipline that depends on someone
  running it.
- ~~Frontend lint does not block.~~ Fixed 2026-09-02: all eight violations
  resolved rather than silenced, so CI now enforces lint and runs the render
  smoke test.
- **No experiment tracking, no prediction logging, no drift alarm** on the meta
  window. Untouched.

---

## Hardening · not started

Structured logging, response caching, Docker, and golden tests on the draft
sequence and the engine's decomposition.

"Split the oversized v1 services" was the largest item here and is gone: those
services were deleted on 2026-09-02. `pipeline/verify.py` also covers part of
what "golden tests" meant — the draft sequence round-trip and the engine's
invariants are checked on every push — so what is left is narrower than the
heading suggests.

---

## Closed on 2026-09-04 — public release

The repository was prepared for publication as an open-source project. Logged
here because two of these were long-standing items nobody had written down.

| Was | Outcome |
|---|---|
| README described a system that no longer existed | **Rewritten.** It had documented v1's MCTS, the RF + neural ensemble, `run_pipeline.py`, the deleted `/api/v1/*` routes, and the **79.8% accuracy that a random split produced**. Anyone arriving at the repository was reading the defects, not the system. Replaced with the measured numbers and a section on why they are as small as they are |
| No licence | **MIT** on the code, chosen by the owner. Match data carved out explicitly: Liquipedia-derived records stay CC-BY-SA 3.0, and the Moonton trademark position is stated. Hero portraits are fetched locally via `download_hero_images.py` and not redistributed in git |
| No contributor guidance | **`CONTRIBUTING.md`.** Leads with the rule this project learned the hard way — do not report a number you have not measured against the right baseline — and names the four backlog items that failed it |
| `backend/README.md` and `frontend/README.md` stale | **Rewritten.** The backend one instructed readers to run `init_db.py`, `sync_data.py` and `test_api.py`, all three deleted. The frontend one was the unmodified Vite template |
| v1 code still in the tree | **Deleted.** Seven pipeline modules (ensemble and neural training, the target-leaking feature engineering, `compare_and_deploy.py`, the dead v3 client `refresh_data.py`), the SQLAlchemy ORM layer, three v1 backend scripts, three v1 test files and `TESTING_GUIDE.md`. Nothing imported any of it; `test_phase0.py` had been an immediate `ImportError` since 2026-09-02. Also 21 MB of tracked v1 pickles and four stale metrics files |
| `pipeline/config.py` carried v1 configuration | **Trimmed** to the four paths anything imports. `ModelConfig`, `FeatureConfig`, `DataConfig` and `get_device()` described a model that no longer exists |
| Seven vault notes unreachable from [[Home]] | **Linked.** The five ML notes written during the 2026-09-02 sprint, [[System-Overview]] and [[ADR-0009-Fixed-Shell-Overlay-Detail]]. An Architecture section was added; the MOC had never had one |
| [[System-Overview]] described the pre-rewrite system as current | **Rewritten** around the shipped pipeline, with a guard-rail table and what survives from v1 |

### Found while doing it

**The Liquipedia credit line was never built.** [[Data-Sources]] recorded it as
a product requirement — CC-BY-SA 3.0 obliges attribution wherever the data is
surfaced — and P4 shipped without it. The reason it went unnoticed is worth
keeping: the component called `AttributionStrip` is the *model's* term
breakdown, so a search for "attribution" in the frontend returned a confident
hit that had nothing to do with the licence.

Now in the console shell header as a `rel="license"` link, with a `npm run
smoke` assertion so a layout change cannot drop it. Publishing the repository
is what made this urgent rather than merely owed.

**`requirements.txt` had drifted badly behind the working environment.** CI was
installing `fastapi==0.109.0`, `pydantic==2.6.0` and `uvicorn==0.27.0` while
development ran 0.141.1, 2.13.5 and 0.52.4. Every CI pass was therefore
exercising a stack nobody runs, and the numbers in `metrics/` were produced on
neither. Pins now match the environment the results come from.

`xgboost`, `lightgbm`, `sqlalchemy`, `jinja2` and `python-multipart` were
dropped with the code that needed them. `model_manifest.training_env` no longer
probes the first two; manifests written before this date still carry the keys,
and `env_drift` skips any library the runtime lacks, so old manifests report no
false drift.

**A personal email was hard-coded into two source files.**
`liquipedia_mw.py` and `patches.py` carried the owner's personal address in
their User-Agent strings. Liquipedia's terms *require* contact details, so it could
not simply be removed; it now comes from `LIQUIPEDIA_CONTACT` via
`pipeline/sources/contact.py`, and the clients raise rather than send a
placeholder. A placeholder would be worse than nothing — it looks like
compliance while being unreachable.

> [!note] History scrubbed for public release
> Prior commits containing the work/personal email and vendored portraits were
> squashed into a clean public release commit on `main` using a GitHub noreply
> address before making the repository public.

**`pipeline/rating/logistic.py` is orphaned but was kept.** It is the
jointly-fitted alternative model, not v1 debris, and the reasoning in its
docstring — why fitting team strength and draft terms together separates them —
is worth more than the file costs.

---

## Closed on 2026-09-01

Kept here rather than only in git, because several of these closed by
*disproving* the item, and the disproof is the useful part.

| Was | Outcome |
|---|---|
| Archetype-pair synergy prior — "largest validated win available" | **Rejected.** Every variant worse than doing nothing, p = 0.37. Not a power failure: it moves a draft 13 rating points against a 65-point spread and buys nothing |
| Composition features into the model | **Shipped.** +0.00107 nats, 95% CI [+0.0002, +0.0020], p = 0.990. Signal is `magic_spread`, not the archetype tags |
| Two attribute gaps (Aulus, Marcel) | **Closed.** 133/133 heroes now carry an archetype and a class |
| Role-aware candidates | **Shipped.** Top-5 agreement 0.0670 → 0.0872 against chance 0.0434 → 0.0634 |
| Pick agreement absent from the training report | **Closed.** Reported beside log loss, with the chance level and a warning when the ranking is at or below it |
| Keyboard parity on the suggestion row | **Closed.** Rebuilt as an ARIA grid with roving tabindex; arrow keys, Home/End, Enter/Space, and the games count is a real button |
| Uneven empty states | **Closed.** `MetaPanel`, `HeroContext` and `CompositionPanel` distinguish their failure modes. `HeroContext` deliberately does *not* claim "never appeared" — it only sees the meta window |
| Δ wp reads +0.00 on an empty draft | **Closed.** The panel says why instead of looking broken |
| Composition weights not held out | **Closed by rejection.** The held-out alternative is worse than dropping the term entirely — see the table below |
| Suggestions recompute every action | **Closed, premise wrong.** 9.9 ms per distinct state, 3.3 ms of it evaluation. Cache added anyway; it helps undo/redo, never the live path |

---

## Operational notes

Small things that cost time once and would cost it again.

- **Never `pkill -f uvicorn`.** `-f` matches the invoking shell's own command
  line and kills the terminal. Use `lsof -ti:8000,5173 | xargs kill`.
- **Vite serves stale transforms.** After editing a component, the dev server
  can keep serving the previous module even though HMR reported no error.
  `rm -rf frontend/node_modules/.vite` and restart. Confirm with
  `curl -s http://127.0.0.1:5173/src/<path>.jsx` and read what comes back.
- **`models/rating_engine.joblib` is gitignored.** A fresh clone needs
  `python -m pipeline.train_rating --save` before `run-dev.sh` will start.
- **The corpus is gitignored too**, so a fresh clone also needs
  `python -m pipeline.ingest --discover`. At one `action=parse` per 30 seconds
  that is slow by obligation, not by design. This is the single biggest barrier
  to anyone else running the project, and there is no way around it that does
  not breach Liquipedia's terms.
- **CI cannot evaluate the model.** No corpus on the runner means no games to
  evaluate against, which is why `check_regression.py` is a local step. Do not
  "fix" this by committing the database.
- ~~The API must start from `backend/`~~ — that was `mcts_service` opening the
  database at import time on a relative path. Deleted 2026-09-02 along with the
  rest of v1, so the constraint is gone.

---

## Explicitly rejected

Kept so they are not re-proposed.

| Idea | Why not |
|---|---|
| Arena API ladder statistics | pick rate **anti-correlated** (r = −0.16) with professional play — [[Rone-Arena-API]] |
| Moonton designer `assist` / counter labels | assist duos win **49.31%**, z = −2.07 — wrong direction |
| Team-strength term in the model | helps validation, hurts test; 2,245 parameters that do not generalise |
| Tier 4–5 games in the corpus | amateur play is a different meta, measured twice |
| 365-day recency half-life | meta moves faster than a year |
| Composition radar in the UI | radars encode magnitude poorly; rests on the weakest metadata |
| Per-hero 0–10 indices from tags | presents a binary label as a measurement |
| Broadcast-style damage / survivability / control / push bars | need telemetry no public feed carries — [[Game-Tempo]] |
| Tablet as a target device | dropped by the owner 2026-09-02. The console is desktop-only; the 1.43-aspect layout and 44px touch targets stay because they cost nothing, but no tablet verification is planned and the sequence tree's visual check goes with it |
| Held-out composition weights | tried standardised + L2 on validation alone at C = 1, 0.1, 0.01; **all three are worse than no composition at all** (−0.0125, −0.0103, −0.0036) against +0.0011 for the shipped train+val fit. A 175-game fold cannot carry twelve features at any penalty — [[Lineup-Composition]] |
| Archetype-pooled duo synergy prior | built and tested 2026-09-01; **every variant worse than doing nothing**, p = 0.37. The raw cell rates were hero strength already claimed by the hero term — residual synergy is 0.22pp — [[Hero-Attributes-Evaluation]] §4 |

Related: [[Project-Status]] · [[Known-Model-Defects]] · [[Console-Implementation]]
