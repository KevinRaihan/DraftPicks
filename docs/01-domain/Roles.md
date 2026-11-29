---
title: Roles
tags: [domain/draft, status/living]
status: living
updated: 2026-08-30
---

# Roles

MLBB fields five heroes per team across five positions. Unlike LoL's lane
names, MLBB roles are named for the lane or the job:

| Role key | Common name | Note |
|---|---|---|
| `gold_lane` | Gold laner | Primary marksman / farm priority |
| `exp_lane` | EXP laner | Solo side lane, usually fighter or tank |
| `mid_lane` | Mid laner | Usually mage |
| `jungle` | Jungler | Carries the retribution item, farm priority |
| `roam` | Roamer | Tank or support, no farm priority |

`hero_reference.csv` carries `primary_role` using exactly these keys.

## Why role assignment matters more than it looks

The rating engine planned in P3 is **role-conditioned**: a hero's win rate,
its synergies and its matchups are all measured per role, because the same
hero in a different role is effectively a different unit.

The inherited pipeline never had this. It stored picks as `blue_pick_1..5`,
which is **draft order, not role**. Two consequences:

1. The same composition drafted in a different order produced a different
   feature vector — the model had no permutation invariance.
2. No matchup could be role-aware, so "this hero beats that hero" was averaged
   across every role either might have been played in.

Recovering per-pick role assignment is a **P2 data requirement**, not a nicety.
Where the source does not carry it, it must be inferred — hero role priors plus
a classifier over the composition.

## Composition constraints

A valid competitive composition normally covers all five roles once. The
inherited `CompositionValidator` encodes this, and `DamageBalanceChecker`
tracks the magic/physical split.

In P3 these stop being penalties subtracted from a probability — the old
`evaluate_draft_state` subtracted hand-tuned constants (0.3, 0.05, 0.01) from
the model's output, which silently stopped it being a probability at all. They
become **hard action masks plus a separate advisory warning channel**.

Related: [[Draft-Format]] · [[Eval-Protocol]] · [[Known-Model-Defects]]
