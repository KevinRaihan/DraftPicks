---
title: Glossary
tags: [domain/draft, status/living]
status: living
updated: 2026-08-30
---

# Glossary

**Draft state** — everything decided so far: both teams' picks, both teams'
bans, and whose turn it is. The unit the model scores.

**Blind ban** — a ban made without seeing the opponent's ban, revealed
simultaneously. Ranked only. Introduces hidden information the tournament
format does not have. See [[Draft-Format]].

**Brave Draft / global ban** — series-level rule where a hero picked in one
game cannot be picked again later in that series.

**Synergy** — how much better two heroes perform *on the same team* than their
individual strengths predict. The word only means something as a **delta from
expected**; measured as a raw pair win rate it mostly restates that both heroes
are strong. See [[DraftGap-Teardown]].

**Counter / matchup** — same idea across teams: how much better a hero performs
*against* a specific enemy hero than expected.

**Shrinkage** — pulling a low-sample estimate toward a prior. With ~5k matches
and ~8,500 hero pairs, most pairs have almost no data, and unshrunk pair win
rates are noise. The central technique of the P3 engine.

**Rating (Elo space)** — `-400 * log10(1/w - 1)`, the logit of a win rate on a
400-point scale. Ratings add; win rates do not. Lets independent effects be
summed and then converted back once.

**Calibration** — whether a stated 70% actually wins 70% of the time. An
uncalibrated model can rank picks correctly while displaying meaningless
percentages. Since we show a number to users, calibration is a product
requirement, not a metric nicety.

**Target leakage** — computing a feature using information that includes the
outcome being predicted. The v1.x pipeline built its synergy, counter and win
rate tables over the whole dataset including the test rows, so its reported
accuracy is fiction. See [[Known-Model-Defects]].

**Train/serve skew** — model and runtime disagreeing about what the inputs
mean. Happened here through hero IDs. See [[Model-Manifest-Contract]].

**Hero index** — the name-to-integer mapping. Assigned by `sorted(all_heroes)`,
so inserting one hero shifts every ID after it alphabetically.

Related: [[Roles]] · [[Draft-Format]]
