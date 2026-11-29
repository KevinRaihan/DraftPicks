---
title: ADR-0008 Executive and Expert visualization modes
tags: [adr, frontend, status/decided]
status: decided
date: 2026-08-30
phase: P4
---

# ADR-0008 · Two visualization modes

## Context
Two audiences with incompatible needs. Someone drafting under a timer wants one
number and a ranked list. An analyst preparing for a series wants the whole
evidence surface.

Serving both from one layout produces something that is dense enough to be
intimidating and shallow enough to be useless — roughly what v1.x was.

## Decision
Two modes, one engine.

**Executive mode** — the [[DraftGap-Teardown]] shape. Win probability with a
confidence band, ranked suggestions with resulting win rate and delta, the
risk/shrinkage control, sample counts. Nothing else. Default mode.

**Expert mode** — the [[bpcoach]] surface, restricted to what our data honestly
supports, plus views the rating engine newly enables.

Both ship in **P4**.

## Scope of expert mode

Kept from the paper: drafting sequence tree with alternatives, path comparison,
hero glyph, patch-change view.

Replaced, because the originals need telemetry we do not have: team tendency
instead of the player box plots; draft-derived composition radar instead of the
six telemetry axes. See [[ADR-0007-No-Fabricated-Data]].

Added, because the additive rating engine makes them possible: attribution
waterfall, ban denied-value, explicit uncertainty. BPCoach could not show these
— its MCTS value was opaque.

Full inventory: [[Visualization-Modes]].

## Amended 2026-08-30 — the Evidence Sheet

Both modes gain one shared component: **every number on screen is tappable and
opens the same overlay**, reporting the figure's interval, its sample size, the
patch window, the shrinkage applied, and the matches behind it. See
[[ADR-0009-Fixed-Shell-Overlay-Detail]].

This changes the engine's obligation. It must return
`{value, interval, n, window, prior, shrinkage, sources}` per term, not a
decomposed scalar. Land that before writing components.

Two components in the inventory below are absorbed by it. **Ban denied-value**
becomes the evidence view of the ban term, which the waterfall already carries.
**Uncertainty surface** stops being a panel and becomes a property of every
figure everywhere.

Two are cut. The **composition radar** rests on role metadata that four heroes
still lack, and radars encode magnitude poorly. **Team tendency** is series
preparation rather than in-draft, and belongs in its own view later.

The reasoning: screen area should follow evidence strength. BPCoach gave two of
six views to player telemetry, which we do not have at all, while our strongest
data — presence and ban rates over a patch window, n in the thousands — is
something it barely showed. Copying its layout would give the most space to
what we know least. Copy its rules, invert its proportions.

## Consequences
- Player rosters must be ingested in P2 to support the reduced player view;
  decided yes. See [[Match-Schema]].
- The engine must return **decomposed** contributions, not a scalar. This binds
  P3's output shape to P4's requirements.
- Expert mode roughly triples P4's surface area. Accepted.
