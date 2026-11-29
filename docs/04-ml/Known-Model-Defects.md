---
title: Known Model Defects
tags: [ml, status/decided]
status: decided
updated: 2026-08-30
---

# Known Model Defects (v1.x)

Inherited defects, frozen at `v1.2-legacy`. Kept so nobody re-derives them and
nobody cites the old metrics.

## Do not cite these numbers

| Reported | Where | Why it is not real |
|---|---|---|
| 84.3% accuracy | `deployed/manifest.json` (2025-12-11) | Leakage + random split |
| 79.8% accuracy | `metrics/ensemble_metrics.json` (2025-12-13) | Same |
| 80.1% accuracy | P0 resync retrain (2026-08-30) | Same. Retrained for **consistency, not accuracy** |

All three share the same two invalidating flaws. The P0 retrain deliberately
reproduced them: its purpose was to realign the hero index, not to improve the
model. See [[Eval-Protocol]] for what a real number requires.

## Defects

### Target leakage — the big one
`feature_engineering.py` `transform_dataset` builds the synergy matrix, counter
matrix, hero win rates and meta tiers over the **entire dataset**, then
`transform_match` feeds them as features to every row. Each test row's outcome
contributes to its own features.

### Random train/test split
`train_ensemble.py:172`, `train_neural.py:194`. Trains on the future.

### Hero IDs as ordinal integers
`blue_hero_1..5` are raw ints in 0..130 handed to tree models, which then split
on `hero_id < 47`. Ten of the thirty-four features are noise.

### No permutation invariance
Features are indexed by pick order. The same composition drafted in a different
order yields a different vector.

### Side bias unmodelled — and the side labels were wrong anyway
No mirror augmentation and no explicit side term, so whatever side prior exists
is smeared across hero ratings.

Worse, the side labels themselves were incorrect: roughly 40% of the corpus had
blue and red inverted, because the ingest never read `team1side`. The model
could not have learned a real side effect from that data even in principle.
See [[Side-Assignment-Bug]].

### Bans entirely ignored
`extract_data.py` produces ten ban columns. `transform_match` uses none of them.
`predict_win_probability` accepts ban arguments and ignores them. Half the draft
is invisible to the model.

### Trained on full drafts, served on partial ones
Training rows are all complete 10-pick drafts. Every MCTS node evaluation is a
partial draft. Every internal evaluation is out of distribution — the single
most damaging flaw for a *draft* assistant.

### Uncalibrated output
A soft-voting ensemble's averaged probabilities are not calibrated, yet the UI
displays them as a win-rate percentage.

## Search defects

### Single-player backpropagation
`mcts_service.py:320` flips the reward once by the *root* team, then
backpropagates that same value to every node. In an alternating two-player
tree the sign must alternate by depth. The search therefore assumes the
opponent **cooperates**.

### Biased rollout
`mcts_service.py:310` uses `random.choice(available[:10])` over an already
meta-filtered top-15 list, then stops at `max_depth=5` and evaluates a
non-terminal draft as if terminal.

Confirmed live in P0: recommendations came back near-alphabetical —
`Aamon, Alpha, Angela, Aldous, Alucard`.

### Penalties mutate a probability
`evaluate_draft_state` subtracts hand-tuned constants (0.3 composition, 0.05
damage, 0.01 meta) from the model's output. The result is not a probability,
and the constants were never validated.

## Serving defects

### Train/serve hero-index skew — was live
Deployed model trained against a 129-hero index; `hero_stats.json` rebuilt two
days later with 131. IDs come from `sorted(all_heroes)`, so inserting two
heroes shifted every ID after them. The backend fed new-space IDs to an
old-space model: **every prediction read the wrong heroes**, confidently, with
no error.

*Fixed and guarded in P0.* See [[Model-Manifest-Contract]].

### `win_rate_estimate` is always 0.5
`draft.py:84` reads a `win_rate` key that `get_recommendations` never sets, so
the fallback always wins. Confirmed over HTTP in P0. **Still open** — it lives
in code P3 replaces.

Related: [[Eval-Protocol]] · [[Audit-2026-08]]
