---
title: Console Implementation
tags: [frontend, status/in-progress]
status: in-progress
updated: 2026-08-30
---

# Console Implementation

Where the P4 build stands. Design in [[Design-System]], interaction rules in
[[ADR-0009-Fixed-Shell-Overlay-Detail]], mockup in [[Visualization-Modes]].

## Shipped — P4a and P4b

```
frontend/src/console/
  ConsoleApp.jsx          fixed shell, mode switch, data orchestration
  api.js                  v2 client; every call returns {data, error}
  tokens.css              the committed palette, single theme by decision
  console.css             layout in container-query units
  index.css               page reset - html/body never scroll
  state/useDraft.js       draft state; turn order is never tracked separately
  components/
    TeamRail.jsx          picks and bans; the only place blue/red appear
    WinProbBar.jsx        probability with a band that widens early
    AttributionStrip.jsx  five term groups, in win-probability points
    SuggestionList.jsx    ranked candidates, searchable, scroll well
    EvidenceSheet.jsx     the load-bearing overlay
    Overlay.jsx           focus trap, escape to dismiss, focus restored
    format.js             one place that decides how a number reads
```

Backend: `backend/app/api/endpoints/console.py` on `/api/v2`, served by
`rating_service.py` and `meta_service.py`.

## Decisions worth remembering

**Attribution is shown in win-probability points, not rating points.** Rating
space is log-odds. A hero whose banning side wins 53% of the time earns +22
rating points and sits next to a +36 hero term looking comparable, when it is
worth about 2.6 points of win probability. Each term carries `delta_wp`, its
marginal effect on the displayed number. Group marginals are recomputed
jointly rather than summed, so the parts do **not** sum exactly to the whole —
the logistic is not linear — and the interface must never imply they do.

**There is no hero grid.** 133 portraits cannot share a fixed-height screen
with anything else. The ranked list is the picker; search reaches every hero.
This one decision is what makes the fixed shell possible.

**Turn order is derived, never tracked.** The server computes it from the pick
and ban counts through `shared/draft_spec.json`. v1.x kept a client-side index
beside the lists and they drifted, which is how the backend came to search for
the wrong team's move — see [[ADR-0006-Draft-Sequence]].

**Two-step commit.** Tap selects and previews; a separate button locks it. A
mis-tap under a draft timer must not commit a pick.

**Four heroes render "no role data".** Aulus, Hirara, Marcel and Sora have no
recorded role. The interface says so rather than guessing a lane, per
[[ADR-0007-No-Fabricated-Data]].

## Testing

`npm run build` proves the module graph resolves. `npm run smoke` renders the
console to a string with the API stubbed, which catches undefined references
and bad JSX that a build cannot. Neither is a substitute for opening it on a
tablet.

## Shipped — P4c

`SequenceTree` (greedy beam, depth 3, first level branches), `PathComparison`,
`MetaPanel` (presence sparklines and balance-change tags), `HeroContext`, and
`CompositionPanel`.

The context pane **swaps in place**: it shows the meta window by default and
repaints to a single hero when one is tapped anywhere — tree node, path row,
meta row. Nothing expands, nothing resizes, per [[ADR-0009-Fixed-Shell-Overlay-Detail]].

Backend gained `/draft/paths` (greedy beam over the spec's turn order),
`/composition` and `/meta/tempo`. `MetaService` warms its cache in a daemon
thread at startup: the first corpus read costs about nine seconds and every
later one costs two milliseconds, and paying that on the user's first draft
action would hang the interface the first time it is touched.

Three states that look alike are now distinguished in the tree panes: draft
complete, off-sequence counts, and no projection. The paths request is skipped
entirely for an unreachable position rather than firing and 400-ing.

## Design revisions after first use

- **Team colour is a filled block, not an edge accent.** The rail label reads
  `BLUE 3/5` on a solid ground, and the same block marks the acting side in
  the suggestion header, so "whose turn" is one shape everywhere. Shades were
  deepened to `#1d4ed8` and `#b91c1c` — both clear AA against white.
- **The acting side colours the draft controls**: the empty slot awaiting a
  pick, the selected row marker and the confirm button.
- **The suggestion grid was rebuilt.** The hero name held the flexible column
  and pushed every figure to the far right of a 1920px screen, leaving a third
  of the row empty and the numbers unreadable as a group. The evidence bar now
  takes the flexible column, so the middle is filled by something that means
  something, and the header shares the grid exactly.

## P4d

Keyboard parity for the numbers embedded in suggestion rows (currently
click-only), empty states for every panel, reduced-motion audit beyond the
blanket rule already in `console.css`.

Related: [[Design-System]] · [[ADR-0009-Fixed-Shell-Overlay-Detail]] · [[Visualization-Modes]]
