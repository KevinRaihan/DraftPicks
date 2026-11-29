---
title: Meta Statistics
tags: [ml, data, status/decided]
status: decided
updated: 2026-08-30
---

# Meta Statistics

**Module:** `pipeline/meta.py` · **Status:** built 2026-08-30

The descriptive layer the draft assistant stands on. Counting, not modelling:
how often a hero is picked, banned and won with over a window of patches. No
model fit, no interaction terms, nothing that has to survive an evaluation.

## Why it earns its place

The meta moves violently, and no model is needed to see it. Hero presence
(picked **or** banned), 2024H1 vs 2025-06 onward:

| hero | 2024H1 | 2025-06+ | Δ |
|---|---|---|---|
| Mathilda | 0.91 | 0.25 | −0.66 |
| Minotaur | 0.77 | 0.06 | −0.71 |
| Barats | 0.64 | 0.03 | −0.61 |
| Zhuxin | 0.00 | 0.82 | +0.82 |
| Kalea | 0.00 | 0.66 | +0.66 |
| Phoveus | 0.07 | 0.58 | +0.51 |

A statistic pooled over the whole corpus describes no patch that was ever
played. This is also the strongest and most reliable signal in the dataset —
presence is a count, so it carries none of the outcome variance that makes win
rates fragile.

## What the data can and cannot support

Counts in the last 365 days, tier ≤ 3 (1,141 games):

| statistic | needs | reality | verdict |
|---|---|---|---|
| pick / ban / presence rate | counts | 123 heroes, median 45 picks each | solid |
| first-ban rate | counts + slot | same | solid |
| hero win rate | outcomes | n = 45 → ±7.5pp | needs shrinkage and a visible interval |
| **duo synergy** | outcomes per pair | median **3** games/duo, **zero** duos ≥ 100 | not estimable |
| counter matchup | outcomes per cross-pair | worse than duos | not estimable |

All-time it is a median of 22 games per duo. Narrowing to a patch window makes
it 3. **Patch windowing rescues the descriptive layer and makes pairwise
estimates strictly harder** — both are true at once, and it is why synergy is
handled by the pooled, shrunk model in [[Patch-Aware-Weighting]] rather than by
counting here.

## Window sizing

`recent_patches(n)` skips patches with no games, so asking for five patches
does not silently return three empty ones.

| window | games | heroes with ≥30 picks |
|---|---|---|
| last 3 patches | 55 | 0 |
| last 5 | 137 | 13 |
| **last 10** | **571** | **51** |
| last 20 | 3,486 | 96 |

Ten played patches is the practical floor. Below it, nothing is quotable.

## Every number carries its evidence

`HeroMeta` reports `picks`, `wins`, a **Wilson** interval on the win rate, and
a `reliable` flag at 30 picks. Wilson rather than the normal approximation
because it stays inside [0, 1]: a hero with four games quoted a normal interval
runs past 100%.

The interface is expected to render both. `+1.2% (n=3, ±11%)` and
`−4.1% (n=340, ±1.2%)` must not look the same — see
[[ADR-0007-No-Fabricated-Data]] and [[Visualization-Modes]].

## A data smell that was checked and cleared

Gatotkaca, Kimmy and Yi Sun-shin each showed **0.00** presence across 3,092
games in 2024H1, and Granger 0.01. Granger absent from professional play is
implausible, and Gatotkaca had previously broken the resolver's prefix
matching, so this looked like a parsing gap.

It was not. All 123 heroes resolve in that window; the counts are genuinely
Granger 23, Gatotkaca 4, Yi Sun-shin 4, Kimmy 1. They were real low picks,
rounded to two decimals. **No bug.** Recorded because the next person to see
those zeroes will have the same suspicion.

Related: [[Patch-Timeline]] · [[Patch-Aware-Weighting]] · [[Corpus-2026-08]] · [[Visualization-Modes]]
