---
title: Eval Protocol
tags: [ml, status/decided]
status: decided
updated: 2026-08-30
---

# Evaluation Protocol

Rules a model must satisfy before it may claim to be good. Written because the
inherited system reported 79.8% and 84.3% accuracy, and **neither number meant
anything**. See [[Known-Model-Defects]].

Binding on every model in P3 and after.

## 1. Temporal splits only

Train on patches up to N−2, validate on N−1, test on N. **Never a random
split.** A random split lets the model train on the future and test on the
past, which hides meta drift entirely — the one thing a draft model must
survive.

`train_ensemble.py:172` and `train_neural.py:194` both used
`train_test_split(..., random_state=42)`. That alone invalidates their metrics.

## 2. Statistics are computed inside the training fold

Every derived table — hero ratings, synergy, matchup, meta tiers, priors —
must be built from **training-fold rows only**, then applied unchanged to
validation and test.

The v1.x pipeline built these over the entire dataset and then fed them as
features to every row, so each test row's own outcome contributed to its own
features. This is the single largest reason the old numbers are unusable.

## 3. Beat both baselines, explicitly

| Baseline | Value | Meaning |
|---|---|---|
| Side-only | **50.87%** | Always predict blue. 17,470 of 34,341 ([[Corpus-2026-08]]). |
| Solo-rating-only | tbd | Sum of individual hero ratings, no interactions. |

> [!warning] The old 55.4% figure was not a side win rate
> It was a **team1** win rate. The v1.x ingest assigned `opponents[0]` to blue
> unconditionally and never read `team1side`, but sides swap between games of a
> series — so roughly 40% of the old corpus had its sides inverted, and 55.4%
> measured which team Liquipedia lists first, not which side won. Correctly
> parsed pages give about 53%. The exact figure is recomputed from the P2
> corpus once backfill completes. See [[Side-Assignment-Bug]].

A model that does not beat the side-only baseline has learned nothing. A model
that does not beat solo-rating-only has learned nothing *about drafting* — it
has learned which heroes are strong, which we already knew.

Accuracy alone is a vanity metric here and must never be reported alone.

## 4. Report probabilistic metrics

- **Log loss** — the primary metric. Deploy gates on this.
- **Brier score.**
- **Calibration curve**, plus calibration error, reported per draft stage.
- Accuracy and AUC may be reported, never alone.

## 5. Calibrate, then verify

Fit calibration (isotonic or temperature) on the validation fold and verify on
test. The product displays a percentage to users; an uncalibrated score that
ranks correctly but displays 70% for a 55% situation is a product defect even
if it picks the right hero.

## 6. Evaluate at every draft stage

The model is queried on **partial** drafts far more often than complete ones.
Report metrics bucketed by number of heroes drafted (0 through 10). A model
strong only at 10 picks is useless in a live draft — and that is exactly what
the v1.x model was, since it only ever trained on complete drafts.

## 7. Enforce antisymmetry

`f(A, B)` must equal `1 − f(B, A)`. Train on mirrored duplicates of every
match with the label flipped, and assert the property on a held-out sample.
Without this the model launders the 55.4% side prior into hero ratings.

## 8. Recency weighting

Exponential decay by match age, half-life ~90 days, applied to **counts before
shrinkage** so that stale evidence widens uncertainty rather than producing a
confident stale estimate.

## Deploy gate

A new model is promoted only if it beats the deployed model on **log loss**,
measured on the same temporal test set, with the manifest contract satisfied.
Accuracy improvements alone do not qualify.

Implemented in `pipeline/check_regression.py`, which gates a retrain on rolling
log loss, rolling accuracy and pick-ranking margin against
`metrics/baseline.json`. It runs locally after training, not in CI, because the
corpus is untracked and a runner has no games to evaluate against. The v1
equivalent was `compare_and_deploy.py`, deleted 2026-09-04. See
[[Model-Manifest-Contract]].

Related: [[Known-Model-Defects]] · [[DraftGap-Teardown]] · [[ADR-0002-Rating-Engine-Over-Neural-Net]]

## Rolling origin is the headline; the single split measures staleness

Added 2026-08-30, after the single chronological split produced a number that
could not be trusted in either direction.

With the corpus corrected by [[Tier-Inheritance-Bug]], `temporal_split` put
train's end at 2025-04 and test's start at 2025-12. Across that eight-month
gap the meta turns over almost completely:

- hero win rates in train correlate **0.163** with the same heroes in test
- Marcel and Sora have **zero** training games and take 71% and 47% of test
  drafts
- Freya goes from 1% presence to 82%

A model judged there is being asked to forecast a game it has never seen, and
`solo_rating` duly scored **worse than the side-only baseline**. That is not a
finding about the model. It is a finding about the split.

Deployment does not look like that. The model refits as games arrive and
predicts days ahead. `rolling_origin_splits` measures that: several folds,
each training on everything before its origin, calibrating on the 60 days
immediately before it, and scoring the 45 days after. Predictions are **pooled
across folds** before scoring, so a 122-game fold does not carry the same
weight as a 1,907-game one.

Report both. Rolling origin answers "does this work"; the single split answers
"how fast does it go stale". Neither may be quoted alone, and a model may not
be selected on the fold it will be reported on.

Pooled over six folds (tier ≤ 3, 4,201 test games):

| model | log loss | accuracy | ECE |
|---|---|---|---|
| side_only | 0.6932 | 0.5037 | 0.0075 |
| solo_rating | 0.6943 | 0.5318 | 0.0277 |
| hero terms only | 0.6916 | 0.5353 | 0.0053 |
| **rating engine** | **0.6873** | 0.5358 | 0.0044 |

The interaction terms contribute **+0.0044 nats** here, which is the same
conclusion [[Patch-Aware-Weighting]] reached on the single split — now
confirmed under the protocol that reflects deployment.
