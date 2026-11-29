---
title: Draft Format
tags: [domain/draft, status/decided]
status: decided
decided_in: P2
updated: 2026-08-30
---

# Draft Format

> [!success] Decided
> Locked in [[ADR-0006-Draft-Sequence]]: tournament mode only, 20 actions,
> blue first in every phase. Defined in `shared/draft_spec.json` and imported
> by both ends. This note keeps the evidence; the ADR holds the decision.

## Why this note exists

The inherited system had **three different, mutually inconsistent** draft
sequences live at the same time:

| Where | Actions | Picks/team | Bans/team |
|---|---|---|---|
| `frontend/.../DraftContext.jsx:9` (PRO) | 20 | 5 | 5 |
| `frontend/.../DraftContext.jsx:37` (RANKED) | 20 | 5 | 5 |
| `backend/.../mcts_service.py:50` | 18 | **4** | 5 |

The backend was wrong. Its sequence carried a third tuple field meant to be a
pick count (`('blue','pick',2)`), but `apply_action` ignored it and always
appended exactly one hero. So the backend state machine could never fill a
five-hero composition.

Worse, `get_recommendations` set `current_action_index = total_actions` — the
raw count of everything drafted so far. That index means nothing in a sequence
whose phases interleave bans and picks differently from the client's. Once the
two diverged, **MCTS produced recommendations for the wrong team**, and the
`current_team` argument the caller passed was ignored for turn logic.

One canonical spec, consumed by both ends, removes this whole class of bug.

## Evidence from our own data

Web sources disagree and change by season, so the format was derived from the
5,470 tournament matches already in `backend/data/mlbb.db`:

```
draft shape (blue_picks, red_picks, blue_bans, red_bans) -> matches
  (5, 5, 5, 5)   10 picks, 10 bans  -> 5256   96.1%
  (5, 5, 3, 3)   10 picks,  6 bans  ->  179    3.3%
  (5, 5, 0, 0)   10 picks,  0 bans  ->   24    0.4%
  (others)       malformed          ->   11    0.2%
```

By year, the 10-ban format dominates throughout:

```
2023: n=976   10 bans 99%
2024: n=2545  10 bans 95%,  6 bans 4%
2025: n=1949  10 bans 95%,  6 bans 3%,  0 bans 1%
```

**Settled: the modern tournament format is 10 bans and 10 picks, five of each
per team.** The 6-ban shape is a legacy/lower-tier variant and must be either
tagged and kept or filtered — a P2 decision. The 0-ban and malformed rows are
data-quality failures; see [[Match-Schema]].

## What the data cannot tell us

Picks and bans are stored as two per-team arrays, so the **interleaving between
teams is not recoverable from the data**. Array order gives within-team order
only. The cross-team sequence has to come from the rulebook or from observing
a broadcast.

## Candidate sequence — to be confirmed, not yet authoritative

Consistent with the community sources surveyed, and consistent with the 10/10
counts above:

```
Ban phase 1   B R B R B R          3 each   -> 6 bans
Pick phase 1  B  RR  BB  R         1-2-2-1  -> 6 picks
Ban phase 2   R B R B              2 each   -> 4 bans
Pick phase 2  R  BB  R             1-2-1    -> 4 picks
                                   total: 10 bans, 10 picks
```

Blue ends with 5 picks, red with 5.

Two points need confirming before this is locked:

1. **Which side bans first in phase 2.** The candidate has red opening phase 2;
   the current frontend has blue. Unverified either way.
2. **Whether phase-2 picks open with red.** Same uncertainty.

No authoritative public source was found; both official pages surveyed decline
to specify, noting the sequence changes between seasons and patches.

## Ranked mode is a different format

Ranked is not a re-skin of the tournament draft. It uses **blind, simultaneous**
bans — each side bans without seeing the other's choices, revealed together —
and a snake pick order. The current frontend models this as 3 blind bans each,
then 2 blind bans each, then a 1-2-2-2-2-1 snake.

Blind bans matter for the model, not just the UI: during a blind phase the
opponent's bans are genuinely unknown, so the engine must reason over a
*distribution* of enemy bans rather than a known set. The tournament format has
no such hidden information.

## Format variants to consider in P2

- **Global ban / Brave Draft.** Moonton has run series formats where a hero
  picked in one game of a series cannot be picked again later in that series.
  This makes the draft a *series-level* problem, not a game-level one, and
  would change both the state and the recommendation objective.
- **6-ban legacy format**, present in 3.3% of our corpus.

## Deliverable when decided

A single `shared/draft_spec.json` describing every supported mode as an ordered
action list, imported by the backend state machine and the frontend context so
they cannot drift again.

Related: [[Roles]] · [[Audit-2026-08]] · [[Match-Schema]]
