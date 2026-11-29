---
title: Game Tempo
tags: [ml, data, status/decided]
status: decided
updated: 2026-08-31
---

# Game Tempo

Hero strength conditioned on how long the game ran. `pipeline/tempo.py`.

## Why it exists

Broadcast graphics show composition bars — early-to-mid game potential, late
game potential, damage potential, survivability, controllability, push
ability, on a clean 0–10 scale — and the question was whether we can produce
them.

**Mostly no, and it is worth being precise about why.** Those numbers appear
the instant a draft ends, sit on a suspiciously round scale, and would need
per-game damage, deaths, crowd control and objective telemetry that no public
feed carries. They are a vendor's per-hero lookup table averaged over five
picks — editorial, not measured. We cannot reproduce them and must not imitate
them, per [[ADR-0007-No-Fabricated-Data]].

What we *can* measure is the most useful part of that graphic anyway.
**99.5% of usable games record a duration** (34,199 of 34,357), so a hero's
win rate in short games versus long games is directly observable.

| Broadcast axis | Us |
|---|---|
| Early to mid game potential | **measured** — win rate under the 25th-percentile duration |
| Late game potential | **measured** — win rate over the 75th percentile |
| Counter index | **measured** — the model's matchup term |
| Line up rating | **measured** — the model's hero term |
| Damage potential | omitted — no damage data |
| Survivability | omitted — no deaths or damage-taken data |
| Controllability | omitted — no crowd-control data |
| Push ability | omitted — no objective or tower data |

Four of eight, honestly. The panel says so on its face.

## Method

Short and long are corpus **quartiles**, not fixed minute marks, because
professional game length drifts with the patch. In the current 8-patch window
short is ≤ 13.3 minutes and long is ≥ 18.8. The middle half is deliberately
excluded from both buckets: the question is whether a hero is better at the
extremes, and including the middle washes the contrast out.

Both buckets must independently clear 30 games before a hero is called
reliable. A confident short-game figure beside a four-game long-game figure is
not a scaling result.

## It passes the smell test

Over the last 8 patches, 63 heroes clear the bar in both buckets:

| best early | short | long | scaling |
|---|---|---|---|
| Freya | .704 | .468 | **−.235** |
| Melissa | .605 | .415 | −.190 |
| Grock | .529 | .341 | −.188 |

| best late | short | long | scaling |
|---|---|---|---|
| Mathilda | .341 | .516 | **+.175** |
| Kaja | .473 | .643 | +.170 |
| Karrie | .414 | .547 | +.132 |

Freya is a textbook early-game bruiser; Karrie is a textbook late-game
marksman. Nothing in the method knows that, which is the point — the ordering
was not fitted to anyone's expectations and matches them anyway.

## The hero attribute table is operator-authored

`hero.archetypes`, `hero.mobility_tier` and `hero.damage_type_*` are a
hardcoded list in `pipeline/extract_data.py`:

```python
('Aamon', 'jungle', '', 'assassin', 0.9, 0.1, 'burst,assassin', 'high'),
```

**Written by the project owner**, not scraped and not agent-generated — there
is no reliable public source for hero archetypes, so they are domain judgement
recorded by hand. That puts them in the same category as the four roles filled
in by `pipeline/backfill_hero_roles.py`: legitimate knowledge, unverifiable
against an external source, and subjective at the margins.

Their value is therefore an empirical question rather than a matter of trust,
and it is answered in [[Hero-Attributes-Evaluation]].

The tempo split above uses match outcomes only and touches none of them.

Related: [[Meta-Statistics]] · [[Patch-Aware-Weighting]] · [[Console-Implementation]] · [[ADR-0007-No-Fabricated-Data]]
