---
title: Threat and Denial
tags: [ml, model, ux, status/decided]
status: decided
updated: 2026-09-02
---

# Threat and Denial

**Shipped 2026-09-02.** The second ban phase ranks by what a ban takes away
from the opponent.

## The gap the book left

[[Ban-Book-Move]] fixed the opening bans (indices 0–5). The **second** ban phase
(indices 12–15) still ranked by `ban_delta_`, which adds the same constant to
every candidate and therefore cannot order them — 300 drafts out of 300 had a
post-ban top five that was exactly the pre-ban list with the banned heroes
removed.

The book does not extend here. Those bans land *after six picks*, so they answer
"what is dangerous given what is already on the board" rather than "what is
dangerous in this patch". That is why the phase exists at all.

## The rule

A denial ban is worth what it removes from the opponent, so candidates are
ranked by their value **to the opponent**:

1. still available;
2. the **opponent's** lineup could still give it a role — feasibility against
   their picks, not ours, because a hero they have no slot for is no threat;
3. strong in the current patch window.

Nothing here is modelled. It is the meta window, the role matcher and the draft
spec — all already shipping — arranged to answer a question the rating engine
provably cannot.

## Why presence, and not win rate

Ranked on **presence**: the share of games in the window where a hero was picked
or banned.

Presence is a count, so it carries none of the outcome variance that makes win
rates fragile at these sample sizes, and it is the revealed preference of every
coach in the window. A hero present in 84% of games is one both teams are
organising around, whatever its win rate says.

Win rate travels alongside with its interval and is **dimmed** below the
reporting threshold rather than folded into the ranking. A composite of presence
and win rate needs a weight nobody can defend, and would hide which of the two
moved a hero.

A hero with no games in the window is **dropped, not ranked last** — no evidence
is not weak evidence, and ordering it against heroes that have evidence would
invent a comparison. It stays draftable; this list ranks threats, it does not
restrict choices.

## Reading intent from an unbanned hero: will not build

Considered and declined (owner, 2026-09-02). The asymmetry is the reason.

A ban is an unambiguous statement: they want that hero out of the game. *Not*
banning is three statements wearing the same face — they want it, they cannot
play it, or they know how to counter it and left it as bait. The first is
signal; the other two are noise, and one is a deliberate bluff. Nothing in the
corpus separates them, so the interface shows the book and lets the drafter read
the room.

## The three sources, and why they are labelled

The suggestion list now has three rankings, and they measure different things:

| phase | source | ranked by | columns |
|---|---|---|---|
| bans 1–6 | `book` | opening-ban rate this patch | Banned · Picked |
| bans 7–10 | `threat` | opponent's presence this patch | Presence · Win |
| picks | `model` | win probability after the pick | Δ wp · After |

The columns change with the source, and each carries a note saying what it is.
An observed rate and a model output must not share a heading.

Related: [[Ban-Book-Move]] · [[Role-Feasibility]] · [[Meta-Statistics]] ·
[[ADR-0007-No-Fabricated-Data]]
