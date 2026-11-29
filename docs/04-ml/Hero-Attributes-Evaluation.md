---
title: Hero Attributes Evaluation
tags: [ml, data, status/decided]
status: decided
updated: 2026-09-01
---

# Hero Attributes Evaluation

**Verdict: keep them.** They earn their place — but through *composition
features*, not through pooled synergy. The archetype-pair prior this document
originally recommended was built and tested on 2026-09-01, and **it does not
work**. Section 2 below is left standing with a correction attached, because
the way it was wrong is the useful part.

## The question

`hero.archetypes`, `hero.mobility_tier` and `hero.damage_type_*` are written
by hand in `pipeline/extract_data.py` because no reliable public source
exists. Hand-authored domain judgement is neither automatically trustworthy
nor automatically suspect, so the question is empirical: do they predict
anything?

`pipeline/experiments/hero_attributes.py` asks three ways.

## 1. Do the tags predict something they never saw?

The tempo split — win rate in short versus long games — comes from match
outcomes alone and nothing about it consulted the tags. If the tags encode
something real, they should line up with it anyway.

| tag | heroes | mean scaling | z vs corpus |
|---|---|---|---|
| poke | 13 | −0.058 | −1.78 |
| burst | 36 | −0.021 | −0.59 |
| cc | 15 | −0.018 | −0.28 |
| tank | 14 | −0.013 | −0.13 |
| dps | 16 | −0.013 | −0.09 |
| assassin | 9 | +0.004 | +0.55 |
| **sustain** | **14** | **+0.054** | **+3.42** |

**`sustain` is right, decisively.** Heroes tagged sustain win 5.4 points more
often as games run long, more than three standard errors from the corpus
mean, on an axis the label never saw. `poke` is directionally right and just
short of significance. The rest do not separate on this axis — which is not a
failure, since nothing claims `cc` should predict game length.

## 2. Do archetype pairs separate?

The reason to care. The median duo in a patch window has **five games**, which
is why the pairwise synergy terms are shrunk nearly to zero. There are 36
archetype pairs against 4,158 hero pairs — the same evidence over far fewer
cells.

| pair | n | win rate | z |
|---|---|---|---|
| **cc + cc** | 26,832 | **51.5%** | **+4.96** |
| assassin + cc | 25,307 | 50.8% | +2.65 |
| burst + cc | 50,416 | 50.6% | +2.45 |
| … | | | |
| poke + sustain | 35,203 | 49.3% | −2.75 |
| support + sustain | 11,539 | 48.7% | −2.75 |
| **sustain + sustain** | 24,011 | **48.9%** | **−3.47** |

**8 of 36 pairs sit more than two standard errors from even.** Double crowd
control wins; double sustain loses. Effects are small — ±1.5 points — but they
are measured over twenty to fifty thousand games each, which is two to four
orders of magnitude more evidence than any individual hero pair has.

### Correction (2026-09-01): this table does not mean what it says

Two defects, both found while building the prior it recommended.

**The z-scores are inflated.** A duo is credited to every cell its two heroes'
tags put it in, so a pair of two-tag heroes writes into up to four cells and
the same games are counted repeatedly. Observations within a cell are not
independent, and **z = +4.96 is not 4.96 independent standard errors.**

**The win rates are raw.** `cc` heroes winning together says nothing about
synergy if `cc` heroes simply win — and the hero term has already claimed
that. What a synergy prior is entitled to is the *residual* after hero
ratings. Measured that way the cells nearly vanish:

| pair | raw rate | residual after hero ratings |
|---|---|---|
| cc + cc | +1.5pp | **+0.17pp** |
| sustain + sustain | −1.1pp | **−0.68pp** |
| dps + support | — | +1.07pp |
| support + support | — | −1.37pp (200 observations) |

Across all hero pairs the pooled offset has a standard deviation of
**0.22pp**. Roughly nine tenths of the apparent archetype signal was hero
strength wearing a costume.

## 3. Does composition add value on top of hero ratings?

Rolling-origin, pooled over six folds, 4,201 test games. A logistic on the
engine's rating, with and without composition features:

| model | log loss | accuracy |
|---|---|---|
| rating only | 0.6901 | 0.5434 |
| **+ composition** | **0.6883** | **0.5473** |

**+0.00177 nats**, and unlike section 2 this one was tested for significance.
A paired bootstrap over the 4,201 test games — paired because both models
predicted the identical fixtures, so the question is whether the *difference*
is stable — gives a 95% interval of **[+0.00034, +0.00314]** and
**p = 0.994**. The interval excludes zero.

> **Correction (2026-09-01).** The baseline in this table is a *logistic on
> the engine's rating*, and it is a weak one: the engine's own
> temperature-calibrated output scores **0.6873** on the same games, better
> than both rows above. About half of the apparent gain was composition
> recovering ground the baseline gave away by refitting the rating scale
> badly. Measured against the model that actually ships, composition is worth
> **+0.00107 nats**, 95% CI [+0.00020, +0.00195], p = 0.990 — still real,
> and now shipped. See [[Lineup-Composition]].
>
> Same error as section 2's, in a different costume: measure against the model
> you have, not against a convenient stand-in.

For scale, every interaction term in the model together contributes +0.0044.
A hand-written tag table recovers roughly 40% of that on its own, from eight
labels per hero.

## 4. The archetype-pair prior, built and rejected

`pipeline/experiments/archetype_prior.py`, run 2026-09-01.

The engine gained an `archetype_prior` knob: instead of centring the duo prior
on "this pair has no synergy", it centres on the residual its archetype cell
measured, with each cell shrunk toward zero on its own evidence. Rolling
origin, same six folds, ten candidates sweeping both the cell shrinkage and
`duo_prior`.

| candidate | log loss | Δ vs baseline | p better |
|---|---|---|---|
| baseline (no pooling) | 0.6873 | — | — |
| archetype = 50 | 0.6874 | −0.00010 | 0.37 |
| archetype = 200 | 0.6874 | −0.00010 | 0.37 |
| archetype = 1000 | 0.6874 | −0.00010 | 0.36 |
| archetype = 5000 | 0.6873 | −0.00006 | 0.39 |
| duo = 300 + arch = 200 | 0.6878 | −0.00054 | 0.09 |
| duo = 3000 | 0.6872 | +0.00005 | 0.79 |

**Every variant is worse than doing nothing**, and none of the differences is
distinguishable from noise. The best cell in the table is *more* shrinkage on
the duo term, not less — the corpus's quiet suggestion that pairwise synergy
is worth even less than we currently allow.

### This was not a power failure

The obvious objection is that the change was too small to detect. It was not.
Against a draft-rating spread of 63 points, the pooling moves a draft's rating
by **13 points on average** and up to 42 — around 1.9 percentage points of win
probability, a fifth of the signal's spread. It is a real-sized intervention
that buys nothing. The mechanism injects structured noise.

The knob is kept, defaulting to `None`, so the result stays reproducible and
the shipped model is unaffected.

## What follows

- **Keep the labels.** Section 1 and section 3 are positive, and neither
  required the labels to be perfect, only better than nothing.
- **Composition features are shipped** (2026-09-01), and carry the whole of
  the attributes' value in the model. The signal is in damage-type balance,
  not in the archetype counts, which add +0.00026 nats at p = 0.70. See
  [[Lineup-Composition]].
- **Do not pool synergy by archetype.** Tested and rejected; see section 4.
  The lesson generalises: a raw rate that a term already in the model can
  explain is not evidence for a new term.
- **Do not display per-hero tag-derived indices.** A 0–10 "controllability"
  score built from a `cc` flag would present a binary label as a measurement.
  Aggregate effects are supported; per-hero scores are not.
- **Gaps closed** (2026-08-31 and 2026-09-01, operator-supplied): Hirara
  `assassin / assassin / high`, Marcel `cc` then class `tank`, Sora
  `fighter / cc`, Aulus `fighter` then archetype `dps`. **133 of 133** now
  carry both an archetype and a class.

  Aulus was stated as "attack speed", which is not one of the eight tags. It
  is recorded as `dps` because that is what `dps` already means in this table
  — every attack-speed carry in it (Karrie, Claude, Wanwan, Hanabi, Irithel)
  carries the tag. The mapping is an interpretation of the operator's words,
  recorded in `pipeline/backfill_hero_roles.py` so it stays visible as one.

Related: [[Game-Tempo]] · [[Patch-Aware-Weighting]] · [[Meta-Statistics]] · [[ADR-0007-No-Fabricated-Data]]
