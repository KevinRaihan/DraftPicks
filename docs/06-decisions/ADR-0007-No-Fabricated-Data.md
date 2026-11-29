---
title: ADR-0007 Never render fabricated data
tags: [adr, frontend, status/decided]
status: decided
date: 2026-08-30
phase: P4
---

# ADR-0007 · A visualization never invents a value

## Context
The v1.x frontend used `Math.random()` as the **fallback for missing backend
data**, then drew the result as analysis:

```js
// TeamRadarChart.jsx:49-50, 61-62
const blueDamage = analysis.blue_damage_balance ?? 60 + Math.random() * 20;
const blueMeta   = analysis.blue_meta_score     ?? 65 + Math.random() * 20;

// HeroSelectionModal.jsx:172-179  "Generate mock relationship data"
win_rate: 0.45 + Math.random() * 0.2,
matches:  Math.floor(100 + Math.random() * 500)
```

The team radar has six axes and real data for roughly one. The rest were
invented, and changed on every re-render.

This is the same failure class as the train/serve skew in
[[ADR-0004-Train-Serve-Manifest-Contract]]: a confident, plausible number that
is not connected to reality. It is also why the interface reads as generated —
the visual vocabulary was chosen before anyone checked whether the data
existed.

## Decision
No component renders a value the backend did not supply.

- No `??` or `||` fallback to a literal, a random number, or a "reasonable"
  default for a **measured quantity**. Layout defaults are fine; data defaults
  are not.
- Missing data renders as **visibly missing** — an empty state, a dash, a
  greyed axis — never as a number.
- Low-sample data renders as low-confidence: sample counts shown, uncertainty
  widened. See [[Visualization-Modes]].
- A chart axis exists only if every series on it has real data. An axis we
  cannot populate is removed, not filled.

## Rationale
The product's only output is a number a human will trust under a draft timer.
Fabricated inputs make every downstream judgement worthless, and unlike a crash
they are invisible. Showing nothing is recoverable; showing a plausible lie is
not.

## Consequences
- The six-axis team radar cannot be rebuilt as specified — five of its axes
  need telemetry we do not have. Replaced with draft-derived axes in
  [[Visualization-Modes]].
- The player view's five box plots are dropped for the same reason.
- P4 needs an explicit empty state for every data-bound component.
- A lint rule or review check should flag `Math.random` in rendering code.
