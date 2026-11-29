---
title: Backlog — Player Rosters
tags: [data, status/open]
status: open
updated: 2026-08-30
---

# Backlog · Player-level data

> [!note] Deferred, not rejected
> Decided 2026-08-30: not needed now. Hero picks are sufficient for the model.
> Revisit if player-level expert views become worth the cost.

## What was assumed, and what is actually true

Planning assumed player rosters were recoverable from Liquipedia's
`match2players`. **They are not, on the free path.** `match2players` is a
**LiquipediaDB** field, and LPDB is the enterprise API we do not have.

The MediaWiki wikitext carries only a team name:

```
|opponent1={{TeamOpponent|natus vincere}}
```

Verified against the MPL ID Season 15 regular season page: zero occurrences of
`p1=`, `players=`, `t1p1`, `player1` or `match2players`.

## What is available

| Field | Available | Note |
|---|---|---|
| Team names | yes | per series |
| **MVP** | partly | `mvp=` on 72 of 181 maps, series-level |
| **Game duration** | yes | `length=13:13`, per map |
| Per-game lineups | **no** | LPDB only |
| KDA, gold, damage, participation | **no** | not in Liquipedia at all; would need Bayes Esports or an official API |

## Paths, if this is picked up later

1. **Team squad pages** (`/mobilelegends/ONIC`) — roster membership with join
   and leave dates. Yields *who was on the team that month*, not *who played
   this game*; misses substitutions and role swaps. Would have to be labelled
   inferred, per [[ADR-0007-No-Fabricated-Data]]. About 130 extra page fetches.
2. **Liquipedia educational tier** — the only route to real per-game lineups.
   Free for non-commercial use, by application. See [[Data-Sources]].

## Consequence while deferred

Expert mode ships without player views. The team tendency view covers the
paper's DR5 at team level. See [[Visualization-Modes]].

The schema should still reserve `mvp` and `duration_seconds`, which we do get
and which cost nothing to store.

Related: [[Match-Schema]] · [[Data-Sources]] · [[Visualization-Modes]]
