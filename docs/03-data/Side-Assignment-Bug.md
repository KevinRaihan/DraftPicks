---
title: Side Assignment Bug
tags: [data, status/decided]
status: decided
updated: 2026-08-30
---

# Side Assignment Bug (v1.x)

Found 2026-08-30 while building the P2 ingest. Fixed by re-ingestion.

## What was wrong

`pipeline/refresh_data.py:259-262` assigned sides by opponent order:

```python
"blue_team_name": team_1,      # opponents[0] — always "blue"
"red_team_name":  team_2,      # opponents[1] — always "red"
"winner": "Blue" if float(winner) == 1 else "Red",
blue_pick = extradata.get(f"team1champion{pick_num}")
```

`team1side` and `team2side` were never read.

## Why that is wrong

Sides swap between games of a series. On the MPL ID Season 15 regular season
page, `team1side` is **blue in 109 maps and red in 72**. Team order in
Liquipedia reflects seeding or listing convention, not which side played blue.

So roughly **40% of the v1.x corpus has blue and red inverted**.

## Consequences

- The "55.4% blue-side win rate" was a **team1** win rate — a seeding artifact.
  Correctly parsed, the same data gives about **53%**, which is a plausible
  real first-pick advantage.
- Every side-dependent quantity computed from that corpus is unreliable.
- A model could not learn the genuine blue-side advantage even in principle,
  since the label was noise on 40% of rows.
- [[Eval-Protocol]]'s baseline had to be corrected.

## Why it could not be repaired in place

The side information was never stored — only the (incorrect) blue/red
assignment. There is nothing in the old `match` table to recover the truth
from. The only fix is re-ingestion from Liquipedia, which P2 does.

## The fix

`sources/liquipedia_mw.py` reads `team1side`/`team2side` per map, resolves
picks, bans and the winner through it, and **refuses** a game whose side data
is missing or contradictory rather than falling back to team order. Those games
are stored with `usable=0` and an issue recorded.

About 275 games in the 40-page sample have no side data at all — older and
smaller tournaments simply do not record it. Their drafts are valid but their
sides are unknowable, so they are excluded from side-aware training rather than
being assigned a plausible default.

Related: [[Match-Schema]] · [[Eval-Protocol]] · [[Audit-2026-08]]
