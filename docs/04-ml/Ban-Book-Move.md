---
title: Ban Book Move
tags: [ml, model, ux, status/decided]
status: decided
updated: 2026-09-02
---

# Ban Book Move

**Shipped 2026-09-02.** The first six bans are ranked by what professionals
actually ban, not by what the model rates.

## Why the model could not do this

`ban_delta_` contributes the **same constant to every candidate**, so it cancels
out of the ranking entirely. Measured over 300 drafts, the post-ban top five was
exactly the pre-ban list with the banned heroes deleted — 300 out of 300. Bans
can only shrink the pool; they can never reorder it.

The consequence was a ban list that never changed: the model offered Freya,
Harley, Luo Yi every game, in every patch, whoever was playing.

## What replaced it

Opening-ban rate over a patch window, from `first_bans` in `pipeline/meta.py` —
the bans a team makes *before the first pick*, which were already counted
separately because they are the strongest statement about what a team fears.

| window | book | overlap with the model's rating order |
|---|---|---|
| last 3 patches, 641 games | Marcel 80%, Freya 65%, Atlas 61%, Fanny 38% | **3/10** |
| last 8 patches, 3,794 games | Freya 69%, Marcel 60%, Zhuxin 55% | 5/10 |
| last 20 patches, 8,665 games | Zhuxin 49%, Fanny 44%, Baxia 39% | 4/10 |

Three things that table settles:

- **The signal is decisive.** An 80% opening-ban rate is not a preference, it is
  the book.
- **It disagrees with what we shipped.** Harley and Luo Yi sat second and third
  in the model's list; professionals essentially never ban them.
- **It moves with the patch on its own.** The 3-patch and 20-patch books share
  only 3 of 10 heroes, so "changes fluently" is a property of the data rather
  than a mechanism anyone had to build.

## Scope, and why it stops where it does

Applied **only** to phase `ban_1`, sequence indices 0–5. Verified at the
boundary: picks rank by model, and the second ban phase ranks by model.

The later ban phase answers what has already been picked, which is a different
question from the opening book, and mixing them would blur the one being asked.
That phase still ranks by a term that cannot order it — an open problem the book
does not solve.

The **sequence tree uses the same book**, because a projected line that
disagreed with the advice beside it would be worse than either alone.

## What it refuses to do

- **No blending.** Book order is the order. A weighted mix of an observed rate
  and a model delta invents a scale nobody can check and hides which signal
  moved a hero.
- **No padding.** Heroes with no opening bans in the window are absent from the
  list, not ranked last. Falling back to model order for the tail would quietly
  reintroduce the ranking the book replaces.
- **No book from a thin window.** Below 100 games there is no book and the
  interface says so, rather than ranking six bans off a handful of matches.
- **The columns change with the source.** Δ wp and After become Banned and
  Picked, and a note says the list is observed rather than modelled. An observed
  rate and a model output must not share a column heading.

## Open

A high-priority hero **left unbanned** hints at what a team intends to pick —
the owner's second point, and a real inference. It is also a soft one: not
banning Marcel may mean you want him, cannot play him, or hold a counter. It
should read as "left open, banned 80% of the time" and let the drafter draw the
conclusion. Not built.

Related: [[Meta-Statistics]] · [[Role-Feasibility]] · [[Patch-Timeline]] ·
[[ADR-0007-No-Fabricated-Data]]
