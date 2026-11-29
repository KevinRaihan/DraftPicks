---
title: ADR-0005 Monochrome palette, team colour reserved
tags: [adr, frontend, status/decided]
status: decided
date: 2026-08-30
phase: P4
---

# ADR-0005 · Monochrome UI, red and blue reserved for team identity

## Context
The inherited frontend is visually generic — the recognisable output of
unguided generation. It also uses colour decoratively, which competes with
hero portraits and dilutes the one colour distinction that carries meaning in
a draft: which side a hero is on.

## Decision
White on pure black. Greyscale for all structure and hierarchy. **Red and blue
are reserved semantics for team identity and appear nowhere else.** Hero
portraits are the only saturated colour on screen.

No green: positive and negative deltas are shown by sign, arrow and position.

## Rationale
- Team identity is the highest-value distinction on screen; giving it exclusive
  ownership of the only two hues makes it unmissable.
- Hero portraits become the visual anchor, which is what users actually scan.
- Removing green keeps red unambiguous and makes deltas colourblind-safe.
- A tool used under a draft timer should be dense and quiet, not decorated.

## Consequences
- Charts must encode series by shape, position and label rather than hue.
- Any future need for a third semantic colour requires a superseding ADR.

Detail: [[Design-System]].
