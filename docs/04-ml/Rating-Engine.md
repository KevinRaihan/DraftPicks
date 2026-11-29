---
title: Rating Engine
tags: [ml, status/decided]
status: decided
updated: 2026-08-30
---

# Rating Engine — results, including what did not work

> [!warning] Superseded in part, 2026-08-30
> The negative result below — that interaction terms add nothing — was
> measured under **calendar** decay and does not hold under patch-aware
> weighting. The terms carry real signal once their evidence is aged by patch
> and discounted across balance changes. See [[Patch-Aware-Weighting]] for the
> reversal, the flaw in the comparison used here, and the shipped numbers.

Built per [[ADR-0002-Rating-Engine-Over-Neural-Net]], evaluated under
[[Eval-Protocol]] on the [[Corpus-2026-08]] corpus.

> [!warning] Headline finding
> **The interaction terms — duo synergy, matchups, bans — provide no
> measurable benefit over per-hero ratings alone.** Hero strength is real
> signal and beats the side baseline consistently. Everything built on top of
> it is, on this evidence, not detectable.

## The model

```
R = side
  + Σ hero ratings (blue) − Σ hero ratings (red)
  + Σ duo deltas   (blue) − Σ duo deltas   (red)
  + Σ matchup deltas (blue vs red)
  + ban terms
P(blue) = sigmoid(R / T)          T fitted on validation
```

Every term is shrunk toward its expectation by a prior; interactions are
measured as deltas from what the solo ratings already imply, so they cannot
double-count hero strength. Antisymmetry holds by construction — verified to
1e-13.

Not role-conditioned, unlike [[DraftGap-Teardown]]. We have picks in draft
order, not role assignments, and with 34k games rather than millions,
splitting every statistic five ways would fragment the evidence.

## Results (held-out test, chronological)

```
            model      n  log_loss   brier  accuracy     ece
        side_only   3393    0.6940  0.2504    0.4945  0.0211
      solo_rating   3393    0.6894  0.2481    0.5482  0.0277
    rating_engine   3393    0.6897  0.2483    0.5276  0.0229
```

Repeated across three split sizes, engine against solo-rating:

| test fraction | side-only | solo | engine |
|---|---|---|---|
| 0.10 | 0.6934 | 0.6912 | **0.6881** |
| 0.15 | 0.6940 | **0.6894** | 0.6907 |
| 0.20 | 0.6936 | **0.6901** | 0.6906 |

The two **swap places** across splits, by 0.001–0.003 nats. That is noise. The
prior search independently reaches the same conclusion: it drives the
interaction priors to the top of the grid, which is the tuner asking for those
terms to be shrunk away.

## What is established

- **Hero strength is real.** Solo ratings beat side-only consistently:
  ~0.689 against ~0.694 log loss, and 54.8% against 49.5% accuracy.
- **Interactions are not detectable** at this corpus size.
- **Calibration works.** ECE fell from 0.094 to 0.023 with one-parameter
  temperature scaling, without changing any ranking.
- **The draft-stage curve is flat.** Log loss barely moves from zero picks
  revealed to ten, so what signal exists is "which heroes are strong now"
  rather than "how these heroes combine".

## What was tried and rejected

| Attempt | Result |
|---|---|
| Team strength as an explicit term | Helps validation (0.6840 → 0.6813), **hurts test** (0.6926 → 0.6946). 2,245 team parameters do not generalise forward as rosters change. |
| Tier 1–2 only (pro) | Worse — 7k games is too few. |
| Tier 4–5 included | Worse — amateur play is a different meta. Tier ≤ 3 is the optimum. |
| 365-day recency half-life | Worse than 180 days. The meta moves faster than a year. |
| Dropping the ban term | Engine falls below the side baseline, which first suggested the pick terms were carrying nothing. |

## Pick agreement

Ranking every legal hero at each real pick decision and asking where the
professionals' actual choice lands:

```
decisions          1997
mean percentile    0.549     (random 0.5)
top-5 rate         0.048     (random 0.039)
top-10 rate        0.151     (random 0.078)
```

Barely above chance. Professionals pick for reasons the model cannot see —
player comfort, series strategy, denying a counterpick — so this is not damning
on its own, but it is not evidence of a useful recommender either.

## Why the numbers are low, and why that is expected

The inherited system claimed 84%. That was leakage ([[Known-Model-Defects]]).
Honest draft-only outcome prediction in professional MOBA is weak, and for
structural reasons:

1. Both teams draft competently, so draft rarely decides the match.
2. Team skill dominates, and modelling it does not generalise forward.
3. The meta shifts faster than evidence accumulates for any hero pair.

DraftGap operates on ranked ladder data where MMR matches the players, so draft
is a larger share of the variance, and it has orders of magnitude more games
per pair.

## Consequences for the product

- **Do not present this as a match predictor.** Displayed confidence must stay
  near 50% with visibly wide bands, per [[ADR-0007-No-Fabricated-Data]] and
  [[Design-System]].
- **The attribution waterfall still works** — the model is decomposable — but
  it will honestly show that most of the movement comes from hero terms, not
  synergy. That is a more useful thing to show a user than a confident fiction.
- **Synergy and counter claims are not currently supported by evidence** and
  should not be surfaced as precise numbers.

## Artifact

`models/rating_engine.joblib`, with `models/model_manifest.json` carrying the
same integrity contract as [[Model-Manifest-Contract]]. Config: tier ≤ 3,
180-day half-life, priors tuned on validation, temperature 1.20.

Related: [[Eval-Protocol]] · [[Corpus-2026-08]] · [[ADR-0002-Rating-Engine-Over-Neural-Net]]
