---
title: Tier Inheritance Bug
tags: [data, bug, status/fixed]
status: fixed
updated: 2026-08-30
---

# Tier Inheritance Bug

**Found:** 2026-08-30, chasing an apparent gap in 2026 coverage
**Fixed:** `TierResolver` in `pipeline/sources/liquipedia_mw.py`, backfilled by
`pipeline/backfill_tiers.py`

## Symptom

2026 appeared to have almost no data: 546 usable games at tier ≤ 3, against
~1,800 per quarter in 2024. The obvious readings were that Liquipedia had not
caught up, or that page discovery was missing tournaments.

Both wrong. 2026 had **4,211 usable games** all along. Only 546 of them
carried a tier, so every `max_tier` filter dropped the rest.

## Cause

Games live on **subpages**. Tier is declared on the **parent**.

```
MSC/2026                          |liquipediatier=1     <- declared here
MSC/2026/Group Stage              (no tier field)       <- games are here
MPL/Indonesia/Season 17           |liquipediatier=2
MPL/Indonesia/Season 17/Playoffs  (no tier field)
```

The subpage inherits tier through tab and infobox templates that MediaWiki
expands at render time. A wikitext reader never sees them, and `_page_tier`
read only the page in front of it.

The damage grew over time as Liquipedia moved to more granular subpages:

| year | usable | tier ≤ 3 before | after |
|---|---|---|---|
| 2024 | 7,320 | 6,114 | 6,114 |
| 2025 | 6,166 | 3,532 | **5,352** |
| 2026 | 4,211 | 546 | **3,905** |

**6,054 usable games** were affected — MSC, MPL, MDL, MCT, essentially the
whole 2026 season. Corpus at tier ≤ 3: 22,622 → **27,823** (+23%).

## Fix

`TierResolver` walks ancestor titles nearest-first (`A/B/C` → `A/B` → `A`),
caching results including negatives. 193 subpages cost 102 requests on the
first pass and 4 on a re-run. 190 of 193 resolved; the 3 that did not have
genuinely missing parent pages on the wiki.

Wired into `pipeline.ingest`, so new ingests resolve tiers as they go.

## What it changed

The meta layer, enormously — window sizes at tier ≤ 3:

| window | games before | after | heroes with ≥30 picks |
|---|---|---|---|
| last 3 patches | 55 | **641** | 0 → **54** |
| last 5 patches | 137 | **1,587** | 13 → **78** |
| last 10 patches | 571 | **4,232** | 51 → **93** |

A three-patch window went from unusable to quotable. See [[Meta-Statistics]].

The model's headline barely moved, and finding out why exposed a second
problem — see [[Eval-Protocol]] on rolling origin.

## Lesson

A filter that silently drops rows failing a condition will hide a parsing bug
for as long as nobody counts what it dropped. `max_tier` looked like a
modelling choice and was acting as a data-quality filter. Related in kind to
[[Side-Assignment-Bug]]: both were invisible because nothing asserted on the
shape of what came out.

Related: [[Corpus-2026-08]] · [[Meta-Statistics]] · [[Data-Sources]] · [[Eval-Protocol]]
