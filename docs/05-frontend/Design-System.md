---
title: Design System
tags: [frontend, status/decided]
status: decided
updated: 2026-08-30
---

# Design System

Governs the P4 rebuild. Decision recorded in
[[ADR-0005-Monochrome-UI-Palette]].

## Principle

Monochrome by default. **Red and blue are reserved semantics — team identity,
nothing else.** Hero portraits are the only saturated colour on screen, so the
eye goes to the heroes.

The tool is used under a draft timer. Density and legibility beat decoration.

## Tokens

```css
:root {
  --bg:        #000000;                     /* pure black */
  --bg-raised: #0a0a0a;                     /* panels */
  --fg:        #ffffff;                     /* primary text */
  --fg-dim:    rgba(255, 255, 255, 0.55);   /* secondary */
  --fg-faint:  rgba(255, 255, 255, 0.30);   /* tertiary, axis labels */
  --line:      rgba(255, 255, 255, 0.10);   /* hairlines, dividers */
  --line-loud: rgba(255, 255, 255, 0.20);   /* focus, active borders */

  --blue:      #3b82f6;   /* BLUE TEAM ONLY */
  --red:       #ef4444;   /* RED TEAM ONLY */
}
```

## Rules

1. **Blue and red never decorate.** Not buttons, not links, not chart accents,
   not "good/bad". If it is not identifying a team, it is greyscale.
2. **No green.** Positive and negative are shown by sign, arrow and position —
   never by hue. This keeps red exclusively meaning "red team", and makes
   deltas readable for colourblind users.
3. **Hierarchy from type and space**, not colour. One typeface. Weight, size
   and spacing carry structure.
4. **Tabular numerals everywhere** a number can change, so digits do not jitter.
5. **No gradients, no glassmorphism, no glow, no drop shadows.** Flat surfaces,
   hairline borders.
6. **Restrained radii.** 2–4px, or square. Not pill-shaped everything.
7. **Motion is functional only** — state transitions, never ambience. Respect
   `prefers-reduced-motion`.

## Layout

Superseded by [[ADR-0009-Fixed-Shell-Overlay-Detail]]. The earlier version of
this section assumed a desktop pointer, a browsable hero grid and inline
expansion of recommendation rows; all three fail on a tablet under a timer.

**Fixed shell, bounded scroll wells, overlay detail.**

```
grid-template-rows: 52px 1fr 148px;   /* header · main · suggestions */
```

Target aspect is **1.43** (iPad landscape), not 1.78. A layout tuned to 16:9
overflows the tablet by about a quarter of its height. Fixed chrome plus one
flexible middle spans 1.43 → 1.78 without per-device media queries.

```
┌─ header ─────────────────────────────────────────────── 52px ┐
├───────┬──────────────────────────────────────────┬───────────┤
│ BLUE  │  mode content                            │ RED       │
│ rail  │  (executive: win prob + attribution)     │ rail      │  1fr
│       │  (expert: tree · attribution · context)  │           │
├───────┴──────────────────────────────────────────┴───────────┤
│ suggestions — searchable, scrolls internally           148px │
└──────────────────────────────────────────────────────────────┘
```

Nothing expands inline. Detail is either an in-place repaint of a fixed panel
(selection) or an overlay (evidence). Long content scrolls **inside its own
box**; the page never does.

### Touch

- **44px minimum** hit target, including the padding around tappable numbers.
  This is the binding constraint on density — more than pixels are.
- No hover-only affordance. Selection is by tap and persistently marked.
- Two-step commit: tap previews, a separate button locks the pick.

## Components to build

`AppShell` · `DraftBoard` · `TeamRail` · `HeroTile` · `BanTrack` ·
`PhaseIndicator` · `SuggestionList` (searchable, scroll well) ·
`SuggestionRow` · `WinProbBar` · `ConfidenceBand` · `AttributionStrip` ·
`RiskSlider` · **`EvidenceSheet`** · `SequenceTree` (well + focus overlay) ·
`PathComparison` · `HeroContext` · `MetaPanel` · `Overlay` (focus trap)

`WinProbBar` shows a **confidence band that widens early in the draft**. At
pick one the model genuinely does not know; the UI must say so rather than
present a precise-looking number.

**`EvidenceSheet` is the load-bearing one.** Every number on screen is
tappable and opens it. It reports the interval, the games behind the figure,
the patch window, how hard the prior shrank it, and the contributing matches.
Panels stay dumb; they emit a metric and the sheet explains it. See
[[ADR-0009-Fixed-Shell-Overlay-Detail]].

### Visual language

Beyond the tokens: **instrument panel, not dashboard.**

- **No cards.** Content sits on black, separated by hairlines. Cards are what
  make dashboards look generic; they add chrome carrying no information.
- **Numbers are the typography.** Large tabular figures, small uppercase
  letterspaced labels. The number is the headline, the label the footnote.
- **Uncertainty is texture, never hue.** Solid fill = well evidenced; hatched
  = thin sample. An `n=3` figure must render visibly unfinished. This keeps
  red and blue reserved and follows directly from what the corpus supports.
- **Inactive hero portraits desaturate.** They are the only colour on screen,
  so greying the inactive ones gives free hierarchy with no new hue.
- **The win bar is a track with a marker, not a gradient fill.** Blue and red
  appear as end-caps labelling the ends; they never fill.
- **Bars share one baseline and grow one direction**, sign always printed.

## Accessibility

- Contrast: white on black passes AA at every size in use.
- Never colour alone — team identity also carries a label and position.
- Keyboard-first: hero search, arrow navigation, enter to confirm.
- Visible focus rings using `--line-loud`.

## Replacing

`HeroSelectionModal.jsx` (39 KB) and `DraftingSequenceView.jsx` (32 KB) are
rebuilt, not refactored.

Related: [[ADR-0005-Monochrome-UI-Palette]] · [[ADR-0009-Fixed-Shell-Overlay-Detail]] · [[Rewrite-Plan]]
