---
title: ADR-0006 Canonical draft sequence
tags: [adr, domain/draft, status/decided]
status: decided
date: 2026-08-30
phase: P2
---

# ADR-0006 · Canonical draft sequence

## Context
Three mutually inconsistent draft sequences shipped in v1.x — two in the
frontend, one in the backend with only **four** picks per team, because a
pick-count field in its phase table was never read. The backend also derived
its position by summing drafted heroes, which is not an index into a sequence
whose phases interleave bans and picks unevenly. Once the ends disagreed, MCTS
searched on behalf of the wrong team.

Evidence gathered from our own 5,470-match corpus rather than from articles,
which disagree and are explicitly versioned by season. Detail in
[[Draft-Format]].

## Decision

**Tournament mode only.** One sequence, 20 actions, matching official MLBB tournament lobby draft order (Blue opens Phase 1; Red opens Phase 2 and holds final counter-pick):

```
ban_1    ban    B B R R B R      3 each   ->  6 bans
pick_1   pick   B R R B B R      snake    ->  6 picks
ban_2    ban    R B R B          2 each   ->  4 bans
pick_2   pick   R B B R          snake    ->  4 picks
                                 total: 10 bans, 10 picks
```

Five picks and five bans per team. Blue opens Phase 1 (`B B R R B R` bans, `B R R B B R` picks); Red opens Phase 2 (`R B R B` bans, `R B B R` picks) and gets the 20th/final counter-pick.

Defined once in `shared/draft_spec.json` and imported by both
`backend/app/services/draft_spec.py` and `frontend/src/lib/draftSpec.js`.
No sequence is hardcoded anywhere else.

## Out of scope

| Excluded | Reason |
|---|---|
| **Ranked mode** | Blind simultaneous bans introduce hidden information the engine does not model, and we have no ranked training data. |
| **Brave Draft / global ban** | Series-level rules make drafting a series problem rather than a per-game one. Excluded by decision. |
| **China 6-ban format** | See below. |

## The 6-ban corpus is regional, not legacy

Initially described as a "legacy" format. That was wrong. Of the 180 six-ban
matches, **178 are MSC China Qualifiers** (2024 and 2025) — a live regional
format with three bans per team, not a historical one.

```
   80  MSC 2024 China Qualifier - Group Stage
   69  MSC 2025 China Qualifier - Group Stage
   29  MSC 2024 China Qualifier - Knockout Stage
    2  stragglers (MPL Singapore S8, MPL Cambodia S6)
```

Excluded from the corpus. A three-ban meta is a materially different game, and
mixing it in would corrupt the ban modelling that is a core P3 deliverable.

The 24 zero-ban matches (IESF World Esports Championship Europe, MSC China) are
**missing data**, not a zero-ban format — no tournament runs without bans.
Also excluded, but for a different reason, and tagged differently in the schema
so the distinction survives.

## Resulting training corpus

| Bucket | Matches | Share | Action |
|---|---|---|---|
| 10-ban tournament | 5,256 | 96.1% | **Keep** |
| 6-ban MSC China Qualifier | 180 | 3.3% | Drop — different format |
| 0-ban | 24 | 0.4% | Drop — missing data |
| Malformed | 10 | 0.2% | Drop — malformed |

## Consequences

- The backend state machine now completes a real 20-action draft. Verified:
  5 picks and 5 bans per team, terminal at 20.
- `index_from_counts` derives the turn from the draft state and **rejects
  unreachable states** rather than silently searching for the wrong team.
  A malformed request now returns a clear error.
- Ranked-mode UI in `DraftContext.jsx` is inert and is removed in the P4
  rebuild.
- Corpus drops to 5,256 usable matches. P2 backfill must more than replace the
  loss.

## Open detail

Within-phase alternation for `ban_2` and `pick_2` follows the same
alternate/snake pattern as phase 1, consistent with "blue always first". No
authoritative public source specifies it, and our data cannot recover
cross-team interleaving (picks and bans are stored as per-team arrays). If a
broadcast shows otherwise, the fix is one line in `shared/draft_spec.json`.
