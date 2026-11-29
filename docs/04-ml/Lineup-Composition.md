---
title: Lineup Composition
tags: [ml, model, status/decided]
status: decided
updated: 2026-09-02
---

# Lineup Composition

**Shipped 2026-09-01.** The first use the hand-written hero attributes have in
the served model, and the only one that survived measurement.

## What it is

Twelve features per side — eight archetype counts, mean magic share, magic
spread, mean mobility, and the number of heroes recognised — weighted into
rating points and added to `explain()` as a term per side.

The weights are fitted jointly with the engine's own rating,
`logit(p) = a·R + c·X`, and then divided through by `a`. That puts them in the
engine's units, so the terms are simply added to the rating and the
temperature calibrator scales the sum as it always has. Fitting the two
together is what makes the ratio right; composition alone would not know what
a rating point is worth.

## What it is worth

Rolling origin, six folds, 4,201 pooled test games, against the temperature-
calibrated engine:

| | log loss | accuracy | ECE |
|---|---|---|---|
| engine | 0.6873 | 0.5411 | 0.0043 |
| **engine + composition** | **0.6861** | **0.5463** | 0.0064 |

**+0.00107 nats**, 95% CI **[+0.00020, +0.00195]**, **p = 0.990** on a paired
bootstrap. On the chronological split it is larger — 0.6943 → 0.6892 log loss,
0.5260 → 0.5382 accuracy, and ECE from 0.0348 to 0.0115.

### Two corrections to the number that motivated it

[[Hero-Attributes-Evaluation]] §3 reported **+0.0019 nats**. That was measured
against a *logistic on the engine's rating*, which scores 0.6901 — worse than
the engine's own temperature-calibrated output at 0.6873. Roughly half of the
apparent gain was composition recovering ground that the baseline had given
away by refitting the rating scale badly. Against the model that actually
ships, the gain is +0.00107.

This is the same error as the archetype-pair prior's, which compared raw win
rates against nothing instead of against the hero term already in the model.
**Measure against the model you have, not against a convenient stand-in.**

## Where the signal lives

Not in the archetype counts.

| features | Δ nats | p |
|---|---|---|
| counts only (additive) | +0.00026 | 0.70 |
| **full composition** | **+0.00177** | **0.994** |

The eight archetype tags add essentially nothing on top of hero ratings —
consistent with the archetype-pair prior failing outright. What works is
`magic_spread`, at **+132 rating points per unit** in the shipped model, ahead
of everything else combined. Damage-type balance is the part of "a lineup is
more than five heroes" that this corpus can see.

It is legible in the suggestions. On a blue lineup of Chou / Ling / Lylia /
Beatrix — nearly all physical — the term promotes four magic dealers into the
top six and drops Freya from first to fourth:

```
      without composition          with composition
    Freya  0.5684              Harley  0.5705   magic 1.0
   Harley  0.5664              Luo Yi  0.5679   magic 1.0
   Luo Yi  0.5640              Marcel  0.5677
   Marcel  0.5598               Freya  0.5568   magic 0.2
    Atlas  0.5534              Eudora  0.5519   magic 1.0
    Kalea  0.5475               Valir  0.5514   magic 1.0
```

Nobody wrote a rule saying "balance your damage". It came out of the weights.

## Two constraints, both from measurement

### It only applies to a complete lineup

The term is built from means and a spread, so it needs a lineup to mean
anything: the standard deviation of one hero's damage type is zero, which is
indistinguishable from a perfectly balanced five. Fitted on complete drafts
and applied to lineups with picks removed at random:

| picks per side | Δ nats | p |
|---|---|---|
| 5 | +0.00177 | 0.994 |
| 4 | +0.00092 | 0.854 |
| 3 | +0.00065 | 0.715 |
| 2 | −0.00099 | 0.261 |

So a side with fewer than five picks contributes nothing and **reports**
nothing — the interface shows an em dash and says why, rather than a zero that
would read as "assessed, and balanced". The term is live exactly where it is
useful: evaluating a finished draft, and choosing a final pick, where every
candidate completes the lineup.

This costs less than it appears. The corpus stores picks by **role slot**, not
draft order — positions 1 to 5 are exp / jungle / mid / gold / roam at 70–78%
each — so it carries no pick order at all and no partial-draft behaviour could
be validated against real drafting in the first place.

### The weights are fitted on train + validation

Not on validation alone, which is where the temperature is fitted. Twelve
features need more rows than a validation fold has — the smallest rolling fold
carries 175 games — and fitting them there produced weights an order of
magnitude too large (`magic_spread` +209 against +107) and cost **−0.0095
nats**, with ECE rising from 0.0043 to 0.0423.

The temperature is one parameter correcting the engine's overconfidence on
data it memorised, so it has to be held out or it measures that memory. These
weights sit beside the rating rather than rescaling it, and the variance from
a small fold hurts more than the bias from a large one. Both variants were
scored on test folds neither fit ever saw.

**The held-out version was tried properly and does not work.** The obvious
objection is that validation-only fitting failed for want of regularisation and
scaling — the features run from counts of 0–5 to means in [0,1], and unscaled
L2 penalises them incoherently. Standardising the block and sweeping the
penalty:

| fit | Δ nats vs no composition | p |
|---|---|---|
| **train + val (shipped)** | **+0.00107** | **0.990** |
| val only, C = 1 | −0.01253 | 0.000 |
| val only, C = 0.1 | −0.01029 | 0.000 |
| val only, C = 0.01 | −0.00362 | 0.047 |

All three are worse than dropping the term entirely. A 175-game fold cannot
carry twelve features at any penalty that still leaves them free to move, so
the bias-for-variance trade is not a compromise pending a better idea — it is
the answer.

## The centring, which is not cosmetic

A side's points are measured against the average lineup. The weights are
fitted on the *difference* between two sides, where any constant cancels — so
an uncentred term would hand a lone finished side tens of rating points of
pure offset in a draft where only one team has five picks. With both sides
complete the centring cancels exactly, and `train_rating` asserts it does:

```
composition  centred sides == fitted difference
  max violation 1.78e-14 over 2000 drafts
```

## Interface

The attribution strip gains a **Comp** group. Tapping it opens the Evidence
Sheet on a per-feature breakdown — value against the average lineup, and the
points each feature contributes.

The breakdown travels on the term rather than being fetched, because
composition is a property of a lineup and the evidence endpoint is addressed
by hero name. There is nothing to look it up by.

## Cross-team composition (added 2026-09-02)

The term above is linear in the difference between the sides, `w·(Xb − Xr)`. It
can say "more crowd control is good". It cannot say "crowd control is good
**against mobility**" — and the second is the claim a drafter makes when
answering an opponent.

**The features.** For archetype counts *i* and *j*:

```
C_ij = Cb_i · Cr_j − Cr_i · Cb_j
```

Antisymmetric by construction, so swapping the sides negates it and
`f(A,B) = 1 − f(B,A)` stays exactly true — the invariant `train_rating`
asserts, still holding at **1.14e-13** after the term was added. Eight
archetypes give 28 independent pairs; the diagonal is identically zero.

**Built from counts, not from the means.** The per-side term uses means and a
spread, so it only exists for a complete lineup. A cross term built the same way
would fire only after the draft was over, which is useless for choosing a pick.
Counts are additive and defined at any lineup size.

That the counts add nothing *linearly* (+0.00026 nats, p = 0.70) is not evidence
against their cross products. "More cc is good" and "cc is good against
mobility" are different claims, and the first failing says nothing about the
second.

### What it is worth

Rolling origin, against the model that ships, at three draft depths:

| picks per side | shipped | + cross | Δ nats | p |
|---|---|---|---|---|
| 5 | 0.6862 | 0.6857 | +0.00052 | 0.983 |
| **4** | 0.6875 | **0.6869** | **+0.00060** | **0.998** |
| 3 | 0.6877 | 0.6878 | −0.00009 | 0.297 |

Unlike the per-side term, it is **strongest at four picks** — live during the
counter-pick phase rather than only after the draft ends. It is gated at four a
side, because at three the measurement reverses.

Deployed, the full model moved from 0.6862 to **0.6856** on rolling origin, and
accuracy from 0.5480 to **0.5511**.

### Reading the weights

The three largest are `sustain vs poke −5.2`, `sustain vs support +4.1`,
`tank vs support −3.8`. These are fitted quantities and are reported as such —
28 weights over hand-authored tags invite a domain story, and the sample does
not support telling one. The term earns its place on out-of-sample loss, not on
whether its coefficients agree with received wisdom.

### In the interface

A **Counter** group in the attribution strip, separate from **Comp**. They
answer different questions: Comp is each lineup against an average one, Counter
is the two lineups against each other, and Matchup remains hero-versus-hero.
Below four picks a side the group shows an em dash and says why.

Related: [[Hero-Attributes-Evaluation]] · [[Eval-Protocol]] ·
[[Console-Implementation]] · [[ADR-0007-No-Fabricated-Data]]
