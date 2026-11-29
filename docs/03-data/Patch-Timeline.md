---
title: Patch Timeline
tags: [data, status/decided]
status: decided
updated: 2026-08-30
---

# Patch Timeline

**Ingested:** 2026-08-30 · `pipeline/sources/patches.py`, `pipeline/ingest_patches.py`

Match wikitext records no patch, so the patch a game was played on is
recovered from its date. Liquipedia keeps one page per patch, and those pages
turned out to carry more than expected.

## What the source gives us

```
{{Infobox patch
|name=Patch 2.1.90
|release=2026-07-02          <- ISO date, present on every page we parsed
|previous=2.1.88 |next=2.1.95
}}
{{Herobc |hero=Akai |type=nerf |note=Reduced Akai's jungling speed... }}
```

- **113 dated patches**, 2019-06-27 → 2026-08-26, one roughly every 19 days.
- **1,526 hero change records** across 104 of them.
- `date → patch` is therefore exact, not an arbitrary time bin.

Cost is about five API requests for the entire history, so the ingest is cheap
enough to re-run on every refresh.

## Direction is only partly available

| kind | n |
|---|---|
| unknown | 1,253 |
| buff | 134 |
| nerf | 82 |
| adjust | 34 |
| revamp | 9 |
| new | 6 |

Roughly a third of `{{Herobc}}` blocks carry no `type`, and pages before ~1.9
use different templates entirely (`{{Hic|hero=}}` inline lists, harvested from
the "Hero Adjustments" section only). Those are recorded as **`unknown`**,
never as `adjust` — claiming the wiki called something an adjustment when it
said nothing would be fabricated data, per [[ADR-0007-No-Fabricated-Data]].

This costs less than it appears. The field the model consumes is *"this hero
was touched on this patch"*, which is available throughout; the direction is
only needed for display.

## Coverage

- **32,085** of 34,357 usable games carry a patch label.
- **2,272** do not: they predate the first recorded patch release, or have no
  date. They stay `NULL` rather than being pushed onto the earliest known
  patch, which would distort every per-patch statistic.
- `patch_ordinal` (release order, oldest = 0) is attached by
  `pipeline/corpus.py` so models can measure *distance* in patches.

## Games per patch is small

Median **104** games per patch at tier ≤ 3 (p25 = 17, p75 = 245). Two
consequences that shape the product:

- Per-patch **synergy** is hopeless — see [[Meta-Statistics]] for the counts.
- Meta windows must span several patches. Ten played patches gives ~570 games
  and 51 heroes with enough picks to quote a win rate.

## Known gap

2026 coverage is thin — 546 tier ≤ 3 games this year against ~1,800 per
quarter in 2024. Either recent tournaments are not yet on Liquipedia or page
discovery is missing them. **Unresolved**; it limits how current the meta
layer can claim to be.

Related: [[Corpus-2026-08]] · [[Meta-Statistics]] · [[Patch-Aware-Weighting]] · [[Data-Sources]]
