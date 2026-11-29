---
title: ADR-0002 Bayesian rating engine as the default model
tags: [adr, ml, status/decided]
status: decided
date: 2026-08-30
phase: P3
---

# ADR-0002 · Bayesian additive rating engine, not a neural net, as default

## Context
The planning discussion initially proposed a set-based neural network with hero
embeddings and a bilinear interaction term. Reading DraftGap's source
([[DraftGap-Teardown]]) changed the assessment.

Our corpus is ~5.5k matches now, 12–20k after P2. With ~130 heroes there are
~8,500 hero pairs. A bilinear network has more parameters than we have signal.

## Decision
The **Bayesian additive rating engine is the default and ships first.** A
neural model remains in scope as Model B but is **gated**: it ships only if it
beats the rating engine on a temporal holdout by log loss, per
[[Eval-Protocol]]. If it does not, it stays a research note.

## Rationale
1. **Sample efficiency.** The rating engine is a constrained bilinear model
   with an explicit, correct prior. Shrinkage is exactly the right tool at this
   data size.
2. **Explainability is the product.** Additive contributions are inspectable
   per term. That is our differentiator over [[MLBB-io-Teardown]].
3. **Latency.** Sub-millisecond, so it can run client-side and give instant
   feedback under a draft timer.
4. **Honesty.** With this much data, an overfit network cannot be distinguished
   from a good one. A model I cannot validate is a model I should not ship.

## Rejected alternatives
- **Neural net as default** — rejected for the above; retained as gated Model B.
- **Patching the existing ensemble** — cannot fix leakage or the partial-draft
  mismatch, which are architectural. See [[Known-Model-Defects]].
- **Keeping MCTS** — incorrect backpropagation and biased rollout; greedy 1-ply
  with an optional 2-ply toggle is both faster and correct.

## Consequences
- Bans, an explicit side term, recency weighting and blind-ban handling must be
  built ourselves; DraftGap has none of them.
- Composition shape becomes an advisory channel, never folded into the
  probability.
