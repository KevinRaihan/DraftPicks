---
title: ADR-0009 Fixed shell, bounded scroll, overlay detail
tags: [adr, frontend, status/decided]
status: decided
date: 2026-08-30
phase: P4
---

# ADR-0009 · Fixed shell, bounded scroll, overlay detail

## Context

The tool is used on a tablet, under a draft timer, with roughly fifty seconds
per decision. Two failure modes follow directly:

- **Scrolling loses data.** If the page scrolls, the number you needed may be
  off-screen at the moment you need it, and you will not know it was there.
- **Navigation loses state.** Opening a detail *page* discards the draft
  context you were reasoning about.

The v1.x layout did both. [[Design-System]] as first written also assumed a
desktop pointer: a browsable hero grid and inline expansion of recommendation
rows. Inline expansion reflows the layout, which on a fixed-height screen
pushes something else out of view — the scrolling problem wearing a different
hat. Hover-driven detail is worse: on a tablet there is no hover at all.

## Decision

**Three interaction layers, one of which never moves.**

| Layer | Behaviour |
|---|---|
| **L0 — Overview** | Fixed shell. Fills the viewport, never scrolls, never reflows. |
| **L1 — Selection** | Tapping a hero repaints context panels **in place**. Fixed boxes, no growth. |
| **L2 — Evidence** | Tapping a number opens an overlay. Modal, dismissible, never a route change. |

Long content lives in **bounded scroll wells** — the suggestion list, the
contributing-games list, the tree canvas. A well scrolls inside its own box.
The page does not.

Nothing expands inline. Anything that would have expanded becomes either an
in-place repaint (L1) or an overlay (L2).

## The Evidence Sheet

Every number rendered anywhere is tappable and opens the **same** overlay
component, which reports where the number came from: its interval, the games
behind it, the patch window, how hard the prior shrank it, and the matches
that contributed.

This makes [[ADR-0007-No-Fabricated-Data]] structural rather than
aspirational. A figure that rests on three games is *required* to say so at
the moment a user would otherwise trust it, which matters because the median
duo in a patch window has exactly three games — see [[Meta-Statistics]].

It also resolves the density problem: the overview no longer has to explain
itself, so it can be dense and quiet, and explanation moves to L2.

**Consequence for the backend.** Every metric must emit
`{value, interval, n, window, prior, shrinkage, sources}`, not a scalar. The
rating engine holds all of this internally but does not currently expose it.
This is a P4a task and must land *before* any component is written against a
shape that would otherwise have to change.

## Aspect ratio

Target the **shortest** supported aspect, not 16:9.

| Device | Landscape | Aspect |
|---|---|---|
| iPad 11" | 1194 × 834 | **1.43** |
| Android 16:10 | 1280 × 800 | 1.60 |
| Desktop 16:9 | 1920 × 1080 | 1.78 |

A layout tuned to 1.78 overflows at 1.43 by roughly a quarter of its height.
Designing at 1.43 and letting taller screens gain slack is the only direction
that degrades safely.

```css
grid-template-rows: 52px 1fr 148px;   /* header · main · suggestions */
```

Fixed chrome, one flexible middle. Everything inside `1fr` flexes or scrolls,
which is what lets one layout span 1.43 → 1.78 without a media query per
device.

## Touch

- **44px minimum** hit target, including around tappable numbers. This, not
  pixel density, is the binding constraint on how much fits.
- **No hover-only affordance.** Selection is by tap and is persistently marked.
- **Two-step commit.** Tap previews; a separate button commits. Under a timer,
  a mis-tap that locks a hero is unacceptable.

## Consequences

- The browsable hero grid is replaced by a ranked, searchable, internally
  scrolling list. All 133 heroes stay reachable; none are browsable as a wall
  of portraits.
- The BPCoach sequence tree survives in three states — well, focus overlay,
  node-tap evidence — rather than being cut for space. See
  [[Visualization-Modes]].
- Overlays need focus traps, escape-to-dismiss and restored focus. Folded into
  P4d.
- [[Design-System]]'s layout section is superseded by this ADR.

## Alternatives rejected

**Allow page scroll.** Simplest, and the reason v1.x was unusable under a
timer. Rejected on the brief.

**Inline expansion.** Reflows a fixed-height layout, evicting other data.
Rejected as scrolling by another name.

**Detail pages.** Discards draft context and costs a round trip. Rejected.

**Design at 16:9, media-query the tablet.** Two layouts to build and keep
honest. Rejected in favour of one flexible layout.

Related: [[ADR-0008-Two-Visualization-Modes]] · [[ADR-0007-No-Fabricated-Data]] · [[Design-System]] · [[Visualization-Modes]]
