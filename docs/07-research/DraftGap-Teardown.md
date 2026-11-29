---
title: DraftGap Teardown
tags: [research, ml, status/decided]
status: decided
updated: 2026-08-30
source: https://github.com/vigovlugt/draftgap
---

# DraftGap Teardown

League of Legends draft assistant, open source. The primary inspiration for
this project. Read from source, not marketing.

Files: `packages/core/src/rating/ratings.ts`, `draft/analysis.ts`,
`draft/suggestions.ts`, `risk/risk-level.ts`.

## The maths

Everything happens in Elo-style rating space — a logit on a 400-point scale:

```ts
ratingToWinrate(d) = 1 / (1 + 10^(-d/400))
winrateToRating(w) = -400 * log10(1/w - 1)
```

Ratings add; win rates do not. That is the whole trick: independent effects sum
linearly, then convert back to a probability once at the end.

```ts
totalRating = allyChampionRating
            + allyDuoRating
            + matchupRating
            - enemyChampionRating
            - enemyDuoRating

winrate = ratingToWinrate(totalRating)
```

## The four ideas worth stealing

### 1. Additive decomposition — the product, not just the model
Every hero, duo and matchup contributes a **signed, inspectable number**. The
UI can show exactly why a pick is good. This is the entire differentiator over
opaque competitors. See [[MLBB-io-Teardown]].

### 2. Bayesian shrinkage, exposed as a user control
`analyzeChampion` blends observed stats with a prior:

```ts
stats = addStats(observed, { wins: priorGames * priorWinrate, games: priorGames })
rating = winrateToRating(stats.wins / stats.games)
```

`priorGames` is surfaced as a **risk level**:

```ts
priorGamesByRiskLevel = {
  "very-low": 3000, low: 2000, medium: 1000, high: 500, "very-high": 250
}
```

Higher prior = more shrinkage = safer, more conventional suggestions. Making
the statistical prior a user-facing "how adventurous are you" control is
elegant and we should copy it directly.

**This matters more for us than for them.** With ~5k matches and ~8,500 hero
pairs, most pairs have almost no data. Unshrunk pair win rates are noise — and
the inherited pipeline used them raw.

### 3. Interaction as a delta from expected
```ts
expectedRating = rating(heroA) + rating(heroB)
duoRating      = actualRating - expectedRating
```
Synergy means *"better together than their individual strengths predict"*. A
raw pair win rate mostly restates that both heroes are strong, and adding it to
the solo ratings double-counts. The v1.x pipeline made exactly that mistake.

### 4. Symmetrised matchups
```ts
wins = (allyMatchupWins + enemyMatchupLosses) / 2
```
Both directions of the same encounter are the same evidence. Use both.

## Search: there isn't any

`getSuggestions` is brute force, greedy, one ply — for every unplayed champion
and every open role, insert it, rescore the whole draft, sort by resulting win
rate. No tree search.

It runs client-side in milliseconds. Compare with the inherited 200-simulation
MCTS, which is slow *and* incorrect ([[Known-Model-Defects]]).

## Architecture

Monorepo: SolidJS frontend + Tauri desktop, shared `core` package, `dataset`
build scripts. GitHub Actions collect from the Riot API and Lolalytics daily,
process and de-bias, publish versioned datasets to S3-compatible storage. The
**client fetches the dataset and does the analysis locally** — instant, and
near-zero hosting cost.

## Stated limitations

- No composition identity — no notion of engage, poke, dive.
- Damage composition not used.
- Greedy, so no lookahead into the opponent's response.
- A fixed snapshot; anything after it is out of sample.

## What we must add for MLBB

| Gap | Why |
|---|---|
| **Ban phase** | MLBB has 10 bans. LoL tools largely skip ban modelling; for us it is half the draft. |
| **Explicit side term** | Our corpus is 55.4% blue. Must be fit, not smeared into hero ratings. |
| **Recency weighting** | Applied to counts before shrinkage. |
| **Blind bans** | Ranked mode has hidden information; LoL's draft does not. See [[Draft-Format]]. |
| **Composition warnings** | As a separate advisory channel, never folded into the probability. |

Related: [[ADR-0002-Rating-Engine-Over-Neural-Net]] · [[Eval-Protocol]]
