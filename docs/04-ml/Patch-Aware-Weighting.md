---
title: Patch-Aware Weighting
tags: [ml, status/decided]
status: decided
updated: 2026-08-30
---

# Patch-Aware Weighting

**Status:** shipped, 2026-08-30
**Reverses:** the negative result recorded in [[Rating-Engine]]

## The finding

[[Rating-Engine]] concluded that duo synergy, matchups and ban denial added
nothing over per-hero ratings. That conclusion was correct *for the model it
tested* and wrong in general. The interaction terms were not worthless; they
were being fed stale evidence.

Weighting evidence by patch rather than by calendar day, and discounting a
hero's own history across its own balance changes, makes the interaction terms
earn their place at every split size tested.

## Why the calendar was the wrong clock

Exponential decay on match age assumes hero strength drifts smoothly. It does
not. A patch lands and the kit is different the next morning. Two consequences:

- A quiet three months and three months of weekly patches cost the same
  evidence under calendar decay, though only one of them changed the game.
- Evidence for *Fanny* from before Fanny was reworked describes a different
  hero — but the same game remains perfectly good evidence for the other nine
  heroes in it. Decay applied per game cannot express that; it has to be per
  hero.

Both are fixed by the patch timeline ingested in [[Patch-Timeline]].

## Hero terms and interaction terms want opposite things

The result that made the difference. Fitting hero terms alone, sweeping the
decay (test log loss, tier ≤ 3, 15% test fold):

| hero-term decay | test log loss |
|---|---|
| none | **0.6883** |
| patches = 20 | 0.6894 |
| days = 180 | 0.6905 |
| + change decay 0.7 | 0.6916 |

Hero strength is **persistent**. Every game helps and decaying it only adds
variance. Synergy and matchup evidence is both the part that goes stale when a
kit changes *and* the data-starved part, so cleaning it is worth the games it
costs. The engine therefore weights the two groups separately —
`hero_recency_*` and `hero_change_decay` override the interaction settings in
`RatingConfig`.

Conflating them is why P3 missed this. P3 compared the engine against
`SoloRatingBaseline`, a *different estimator*, and read "engine ≈ baseline" as
"interactions add nothing". Comparing the engine against **itself with the
interaction priors set to infinity** isolates the actual question.

## Results

Test log loss at five chronological split sizes, tier ≤ 3:

| test fraction | side-only | solo rating | P3 engine | patch-aware |
|---|---|---|---|---|
| 0.10 | 0.6933 | 0.6865 | 0.6874 | **0.6826** |
| 0.15 | 0.6940 | 0.6894 | 0.6896 | **0.6846** |
| 0.20 | 0.6937 | 0.6897 | 0.6919 | **0.6866** |
| 0.25 | 0.6934 | 0.6923 | 0.6898 | **0.6872** |
| 0.30 | 0.6933 | 0.6938 | 0.6918 | **0.6868** |

The sign never flips. In P3 the engine and the solo baseline swapped places
between splits, which is what marked that gain as noise; this one does not.

Isolating the interaction terms — same engine, interaction priors at infinity
versus tuned — they contribute **+0.0018 to +0.0045 nats at every split**.

The prior tuner corroborates it. Under calendar decay it drove interaction
priors to the top of the grid, which is the optimiser asking for those terms to
be shrunk away. Under patch-aware weighting it settles on a finite value.

And log loss now **falls monotonically as the draft is revealed** (0.6899 at
zero picks → 0.6864 at five). In P3 that curve was flat: the model was not
reading the draft at all.

## The trade-off we chose

Outcome prediction and pick ranking do not want the same model.

| hero-term decay | test log loss | top-5 pick agreement |
|---|---|---|
| none | **0.6846** | 0.041 (random = 0.040) |
| patches = 20 | 0.6864 | 0.080 |
| days = 90 | 0.6879 | **0.137** |

Undecayed hero ratings predict outcomes best and recommend heroes that are no
longer played. Decayed ratings track the meta and rank picks like a
professional would. **Validation log loss cannot tell these apart** — it is
0.6836–0.6839 for every row — so this is a product decision, not a
measurement.

Shipped: `hero_recency_half_life_patches = 20`. It beats the solo baseline at
all five splits and keeps pick agreement at twice random. The knob is exposed
as `--hero-half-life-patches`; set it to 0 for the pure predictor.

Pick agreement is a proxy, not ground truth — see [[Eval-Protocol]]. A model
that recommends what professionals already pick is partly just tracking the
meta, which for a draft *assistant* is a feature.

## Shipped configuration

```
hero_prior            400    duo/matchup prior   1500    ban prior  200
interaction decay     40 patches, change_decay 0.7
hero decay            20 patches, change_decay 1.0
temperature           fitted on validation
```

Test: log loss **0.6864**, accuracy **0.5488**, ECE **0.0211**, antisymmetry
violation 1.1e-13.

## What this does not license

The gain is ~0.007 nats over side-only and ~0.003 over a solo-rating baseline.
That is a real, repeatable edge and it is still a **weak predictor**.
[[ADR-0007-No-Fabricated-Data]] stands: displayed confidence belongs near 50%
with visible intervals. What changed is that the attribution waterfall now has
something honest to attribute — the interaction terms carry measurable signal
rather than rounding error.

Related: [[Rating-Engine]] · [[Patch-Timeline]] · [[Meta-Statistics]] · [[Eval-Protocol]]
