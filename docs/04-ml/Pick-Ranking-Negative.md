---
title: Ranking Picks by Popularity
tags: [ml, model, status/decided]
status: decided
updated: 2026-09-02
---

# Ranking Picks by Popularity

**Tried 2026-09-02. Does not work.** Recorded because the reasoning that
recommended it was good, and the reason it fails is specific and instructive.

## Why it looked right

Two things shipped the same week by replacing a model term with an observed
patch-window rate, and both worked:

- [[Ban-Book-Move]] — opening bans by opening-ban rate;
- [[Threat-Denial]] — later bans by the opponent's presence.

Picks were the last ranking still coming from the model, and the model
provably cannot order them well: its top five is drawn from a handful of heroes
whatever the draft. Applying the same move to picks was the obvious next step.

## Why it fails

**Bans have no slot structure. Picks do.**

A ban can remove any hero. A pick has to fill one of five roles, and which role
is being filled determines the answer. Ranked by global pick rate:

| | top-1 win probability | top-1 agreement |
|---|---|---|
| model ranking | 0.5510 | 0.0087 |
| global pick rate | 0.4969 | **0.0005** |

Worse than the model on both. The most-picked hero in the window is feasible at
most early decisions, so it is suggested constantly — the ranking reproduces
exactly the constant-list failure it was meant to cure.

## The near miss

Conditioned on the slot actually being filled, it looks excellent:

| | top-1 win probability | top-1 agreement |
|---|---|---|
| model ranking | 0.5510 | 0.0087 |
| pick rate **for that slot** | 0.5088 | **0.0439** |

Five times the agreement. But that uses information the console does not have:
in a live draft nobody has told it which role the next pick is for. The
production form — score each candidate by its best rate among the roles still
open — collapses straight back:

| | top-1 agreement |
|---|---|
| pick rate, best open role | **0.0005** |

Early in a draft every role is open, so "best open role" degenerates to
"globally most-picked hero", and the failure returns intact.

## The number that is not evidence

The slot-conditioned version appears to cost **4.23 win-probability points**.
That figure is measured *by the model whose ranking is under dispute*, whose own
outcome accuracy is 0.5511 and whose pick ranking is the near-constant list this
was trying to replace. It says "this disagrees with the model", not "this is
worse". It should not be quoted as the cost.

## What would work

Group the suggestions **by open role** and rank within each group by that role's
pick rate. The drafter knows which role they are filling; the tool does not have
to guess, and the 0.0439 conditioning becomes available honestly.

That is a change to how suggestions are presented, not to how they are scored,
and it has not been built.

Related: [[Ban-Book-Move]] · [[Threat-Denial]] · [[Role-Feasibility]]
