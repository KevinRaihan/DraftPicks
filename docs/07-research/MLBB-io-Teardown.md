---
title: MLBB.io Draft Master Teardown
tags: [research, status/decided]
status: decided
updated: 2026-08-30
source: https://mlbb.io/en/draft-master
---

# MLBB.io Draft Master — Teardown

The existing MLBB draft tool. Studied as an **anti-pattern**: it defines what
not to do, and its failures are precisely our differentiators.

The site returns HTTP 403 to automated fetching, so this is assembled from
their own public forum threads.

## The defining failure

From a user report on their own forum: the tool recommends Atlas at score 8.0
for countering Layla. Add Diggie to the enemy team — Atlas **stays at 8.0**.

The score does not respond to the draft state. It is a per-hero lookup table
dressed as a recommendation engine. There is no joint evaluation of a
composition, so it cannot express the one thing drafting is actually about:
that a pick's value depends on everything else already on the board.

## Consequent weaknesses

| Weakness | Our answer |
|---|---|
| Score does not update as the enemy comp fills in | Whole-draft rescoring on every state change — [[DraftGap-Teardown]] |
| Single opaque 0–10 score | Additive breakdown, every term inspectable |
| No sample size or confidence shown | Shrinkage surfaced as a risk control, sample counts displayed |
| No ban phase modelling | Bans are a first-class term; MLBB has 10 |
| Ranked only, no pro draft order | Explicit mode support — [[Draft-Format]] |
| Ad-heavy, cluttered | Monochrome, dense, tool-like — [[Design-System]] |

## The three things we do that they cannot

1. **State-dependent rescoring** — every suggestion re-evaluated against the
   full current draft.
2. **Visible reasoning** — the number decomposes into named contributions.
3. **Ban phase** — modelled, not ignored.

## Note on their trajectory

Their forum shows the team responding to user reports and shipping fixes, so
the specific Atlas/Diggie bug may since be addressed. The **architectural**
point stands regardless: a per-hero score table cannot represent draft
interactions, whatever its individual values are.

Related: [[DraftGap-Teardown]] · [[Design-System]]
