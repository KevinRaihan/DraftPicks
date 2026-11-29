---
title: Project Status
tags: [moc, status/living]
status: living
updated: 2026-09-04
---

# Project Status

Rewrite of a system built by agents in 2025 and untouched since. See
[[Audit-2026-08]] for why a rewrite rather than a patch.

## Phases

| Phase | Scope | State |
|---|---|---|
| P0 | Triage | **Done** — 2026-08-30 |
| P1 | Docs vault + canonical draft spec | **Done** — 2026-08-30 |
| P2 | Data layer rebuild | **Done** — 2026-08-30, see [[Corpus-2026-08]] |
| P3 | Rating engine | **Done** — 2026-08-30, see [[Rating-Engine]] |
| P3.5 | Patch-aware weighting | **Done** — 2026-08-30, see [[Patch-Aware-Weighting]] |
| P4a–P4c | Frontend revamp | **Done** — 2026-08-31, see [[Console-Implementation]] |
| P4d | Frontend polish | **Done** — 2026-09-02 |
| P5 | Tracking / MLOps | Partial — CI and a regression gate landed 2026-09-02; no experiment tracking or drift alarm |
| P6 | Hardening | Not started — logging, caching, Docker |

Baseline before the rewrite is tagged `v1.2-legacy`. Open work of every kind
is in [[Backlog]].

## Sprint close — 2026-08-31

What the sprint changed, in the order it mattered:

**The corpus.** 5,256 → 34,357 usable games, sides correct for the first time,
current to 2026-08. A tier-inheritance bug was then found dropping a further
6,054 games — tier is declared on a tournament's parent page and the games
live on subpages — taking the tier ≤ 3 corpus from 22,622 to **27,823**.
See [[Corpus-2026-08]], [[Tier-Inheritance-Bug]].

**The model.** P3 concluded that synergy, matchups and bans added nothing.
That was true of the model it tested and wrong in general: the interaction
terms were being fed stale evidence. Ageing evidence by **patch** rather than
by calendar day, and discounting a hero's history across its own balance
changes, makes them contribute +0.0018 to +0.0045 nats at every split size
tested. Hero terms and interaction terms want opposite decay, which is the
result that unlocked it. See [[Patch-Aware-Weighting]].

**The evaluation.** A single chronological split was measuring staleness and
being read as capability — its test fold began eight months after training
ended, over which hero win rates correlate 0.16. Rolling origin was added
alongside it. See [[Eval-Protocol]].

**The interface.** A fixed shell that never scrolls, with detail in overlays
and an Evidence Sheet behind every number on screen. See
[[Console-Implementation]], [[ADR-0009-Fixed-Shell-Overlay-Detail]].

**Two things tested and rejected**, both worth the time they cost: the Arena
API's ladder statistics (pick rate anti-correlated with professional play) and
Moonton's own designer synergy labels (assist duos win 49.31%). The
hand-written archetype table beat both. See [[Rone-Arena-API]],
[[Hero-Attributes-Evaluation]].

Shipped model: rolling-origin log loss **0.6873**, accuracy **0.5358**, ECE
**0.0044**, against a side-only baseline of 0.6932. A real and repeatable
edge, and still a weak predictor — [[ADR-0007-No-Fabricated-Data]] stands.

## Sprint close — 2026-09-02

Ten of the ten draft actions now rank differently as the draft proceeds, which
was the sprint's actual product defect: the deployed top-5 drew from **seven
distinct heroes across 600 decisions**. The cause was structural, not tuning —
the median hero pair has five games — so it was solved by asking a different
question at each phase rather than by pushing on the model.

- **Opening bans** rank by measured presence in the patch window, not by the
  model, for the same reason a chess engine does not search from move one. See
  [[Ban-Book-Move]].
- **Later bans** rank by value *to the opponent*, given their lineup. See
  [[Threat-Denial]].
- **Picks** are grouped by the role slots still open, filtered by bipartite
  matching so a suggestion is only offered if five distinct roles can still be
  filled. See [[Role-Feasibility]].
- **Composition** entered the model as per-side archetype balance plus a
  cross-team term, so a pick can answer the opponent. See [[Lineup-Composition]].

Guard rails landed with it: CI on every push (nine invariants, portrait
coverage, blocking lint, build, render smoke) and `check_regression.py` gating
retrains locally against `metrics/baseline.json`.

One measured negative: ranking picks by popularity scored 0.0005 agreement
against the model's 0.0087. Written up so it is not re-proposed —
[[Pick-Ranking-Negative]].

## Public release — 2026-09-04

Repository prepared for publication. MIT licence on the code, with the
Liquipedia-derived match data left under CC-BY-SA 3.0 and the Moonton
trademark position stated. README, `CONTRIBUTING.md` and the backend and
frontend READMEs rewritten against the system as it now is — the root README
had still been describing v1's MCTS and ensemble, including its unreal 79.8%
accuracy.

The remaining v1 code was deleted in the same pass: the ensemble and neural
training path, the feature engineering that leaked the target, the dead v3
Liquipedia client, the SQLAlchemy ORM layer, the v1 backend scripts and test
files. Nothing imported any of it. `requirements.txt` had also drifted well
behind the working environment, so CI was installing fastapi 0.109 while
development ran 0.141; the pins now match what the reported numbers were
produced on.

## P0 — done

| Item | Result |
|---|---|
| Liquipedia key rotation | **Not needed.** Scanned all blobs in all 4 commits: the key never entered history. Earlier assumption was wrong. |
| Train/serve skew | Found live, fixed, guarded. See [[Model-Manifest-Contract]]. |
| Phantom hero 0 | Fixed. MCTS drafted from `range(n_heroes)`, inventing a hero 0. |
| Frontend API URL | `VITE_API_URL`, was hardcoded. |
| Legacy freeze | Tag `v1.2-legacy`. |
| Line-ending churn | `.gitattributes`. Every diff was previously 100% noise. |
| `requirements.txt` | Could not build a working backend. Fixed. |

## P1 — done

Vault of 25 notes, plus `shared/draft_spec.json` as the single draft sequence
imported by both ends. Tournament mode only; ranked, Brave Draft and the MSC
China 6-ban format are out of scope. See [[ADR-0006-Draft-Sequence]].

Backend state machine now completes a real 20-action draft (5 picks and 5 bans
per team; it previously produced 4 picks). Unreachable draft states are
rejected with a clear error instead of silently searching for the wrong team.

## P2 — done

Corpus rebuilt from Liquipedia's MediaWiki API: **34,357 usable games** across
907 tournaments, current to 2026-08-30. 6.5x the previous corpus, with sides
correct for the first time. Full numbers in [[Corpus-2026-08]].

Three bugs found and fixed along the way: [[Side-Assignment-Bug]], a stale hero
table (129 vs Liquipedia's 133), and hero shorthand that was being guessed
rather than read from the wiki's own Module:HeroNames.

## Open questions

- Liquipedia educational tier — application not yet sent. See [[Data-Sources]].
- Pro-only vs blended ranked data — see [[Eval-Protocol]].

## Known-broken — resolved by deletion

Two defects were confirmed live during P0 smoke tests and deliberately left
unfixed, because P3 replaced the code they lived in:

- `/api/v1/draft/recommend` always returned `win_rate_estimate: 0.5` —
  `draft.py:84` read a `win_rate` key that `get_recommendations` never set.
- MCTS returned near-alphabetical recommendations (`Aamon, Alpha, Angela, …`),
  confirming the biased rollout at `mcts_service.py:310`.

Both were closed on 2026-09-02 by deleting the v1 API and its services. Fixing
a value function nothing invoked would have bought nothing. The code remains in
git history at tag `v1.2-legacy`. See [[Known-Model-Defects]].
