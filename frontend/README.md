# Console

The draft console. React 19 + Vite, no framework beyond that.

```bash
npm install
npm run dev      # :5173, expects the API on :8000
```

From the repository root, `./run-dev.sh` starts both.

## Scripts

| | |
|---|---|
| `npm run dev` | Vite dev server |
| `npm run build` | Production build |
| `npm run lint` | ESLint — blocking in CI |
| `npm run smoke` | Render the console with the API stubbed |

`smoke` exists because `vite build` proves the module graph resolves, not that
a component runs. It caught a panel losing its heading during a lint cleanup.

## Layout

```
src/console/
  Root.jsx            mount point, split out for fast-refresh compliance
  ConsoleApp.jsx      shell, mode switching, draft state wiring
  api.js              typed calls against /api/v2
  components/         TeamRail, SuggestionList, EvidenceSheet, SequenceTree,
                      CompositionPanel, MetaPanel, WinProbBar, HeroPortrait, ...
  state/              useDraft, formatting, portrait resolution
  tokens.css          design tokens
  console.css         everything else
```

## Conventions

Two modes, executive and expert
([ADR-0008](../docs/06-decisions/ADR-0008-Two-Visualization-Modes.md)).
Monochrome palette, colour reserved for meaning
([ADR-0005](../docs/06-decisions/ADR-0005-Monochrome-UI-Palette.md)).

Missing data renders as an explicit empty state — never a zero, a dash, or any
other plausible-looking substitute
([ADR-0007](../docs/06-decisions/ADR-0007-No-Fabricated-Data.md)). This is the
rule most likely to be broken by accident, because a fallback value is always
the easier thing to write.

The draft sequence is served by the backend at `/api/v2/spec` rather than
duplicated here, which is what ended the v1 sequence mismatch
([ADR-0006](../docs/06-decisions/ADR-0006-Draft-Sequence.md)).

Hero portraits are not checked into git (Moonton artwork). Run
`python backend/scripts/download_hero_images.py` locally to fetch them into
`public/heroes/`, or omit them to render monograms.
`backend/scripts/check_hero_images.py` guards local coverage.
