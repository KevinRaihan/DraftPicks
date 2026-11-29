---
title: Role Feasibility
tags: [ml, model, status/decided]
status: decided
updated: 2026-09-02
---

# Role Feasibility

**Shipped 2026-09-01.** Suggestions are restricted to heroes the acting side
could still give a distinct role to. It also uncovered a larger defect, which
is the second half of this page.

## The gap

A draft fields five distinct roles. The engine never knew that. It scored every
unpicked hero by the rating the draft would have after taking it, and most of
what it ranked highest could not play the position being filled.

Measured over 400 recent games — the share of the model's top five that can
actually fill the slot being drafted, against the pick professionals made:

| slot | model's top 5 | the real pick |
|---|---|---|
| exp lane | **5.8%** | 77.8% |
| jungle | **16.1%** | 99.2% |
| mid lane | **47.5%** | 78.2% |
| gold lane | **25.0%** | 90.8% |
| roam | **9.7%** | 97.2% |

This was only findable once the corpus's pick ordering was understood: the
positions are **role slots**, not draft order (exp / jungle / mid / gold / roam
at 70–78% each). `evaluate_pick_agreement` walks `blue[:step]`, so step *k* is
the role-*k* decision.

## The rule

A candidate is legal if the resulting lineup still admits a complete assignment
of its heroes to **distinct** roles — a bipartite matching, solved with Kuhn's
augmenting paths over at most five heroes and five roles.

It deliberately does not ask "is this hero a roamer". It asks **can everyone
still have a job**, so a side holding Chou (roam/exp) and Arlott (exp/roam) is
fine because the two can swap, while four jungle-only heroes is already
impossible.

Bans are not filtered — you may ban anything.

**Absent evidence never disqualifies.** A hero with no recorded role can play
anywhere. `hero_roles()` omits such heroes from the table rather than mapping
them to `[]`, because an empty list is how the matching says "can play
nothing", and conflating the two is a bug that was written and caught here.

## What it buys

Pick agreement on the held-out split, 2,000 decisions, with the chance level
computed for **the set actually ranked** — a filter that shrinks the candidate
pool raises the bar it has to clear, and comparing against the unfiltered
pool's chance level would credit the filter for the shrinking alone:

| | candidates | top-5 | chance | top-10 | chance |
|---|---|---|---|---|---|
| engine | 115 | 0.0670 | 0.0434 | 0.1792 | 0.0868 |
| **engine + role filter** | 93 | **0.0872** | 0.0634 | **0.2201** | 0.1269 |

Both clear chance; the filter widens the margin and roughly halves the number
of suggestions a user has to read past.

**It costs 8.4–9.5% of professional picks.** That many real decisions took a
hero outside its recorded roles — flex picks and off-meta assignments the table
does not capture. Under a hard filter the console will not suggest those. The
figure is reported by `evaluate_pick_agreement` as `pick_rejected_by_filter`
rather than hidden, and the professionals' pick is never dropped from the
ranking, because a filter that removes the ground truth flatters itself.

## The larger defect this exposed

While validating the above, the **deployed** engine scored 0.0150 top-5 on the
same decisions — far below the 0.0670 a train-fitted engine reaches, and below
chance. The cause is not the role gap.

The deployed config carries `duo_prior = matchup_prior = 12000`, chosen by
`tune_priors` to minimise log loss. At that shrinkage:

```
hero rating    sd 11.38   range -28.7 .. +36.2
duo delta      sd  0.08   max |.| 0.84
matchup delta  sd  0.10   max |.| 1.26
ban delta      sd 12.45
```

A new pick brings four duo and five matchup terms — **at most ~9.6 rating
points of context against a 65-point hero spread**, and in practice under one
point. Every context-dependent term has been shrunk to noise.

The consequence is measurable. Across **600 different draft decisions**, the
deployed model's top five is drawn from **7 distinct heroes**, with Marcel
appearing in **100%** of them:

| model | distinct heroes across 600 top-5s | most frequent |
|---|---|---|
| deployed (duo 12000) | **7** | Marcel, 100% |
| train-fit duo 12000 | 10 | Wanwan, 99% |
| train-fit duo 1500 | 14 | Wanwan, 99% |

**The tool recommends approximately the same five heroes regardless of the
draft.** Its suggestion is "take the highest-rated available hero", and the
role filter is the only thing currently forcing that list to vary at all.

This is a product defect, not a modelling curiosity: a draft assistant whose
advice does not depend on the draft is not doing the job. It is also invisible
to every metric currently run — log loss is what `tune_priors` optimises, and
12000 wins on log loss precisely by discarding the context that makes
recommendations specific.

### Correction: the tuner is not the culprit

The paragraph above originally concluded that the model is "selected on the
wrong objective". `pipeline/experiments/prior_tradeoff.py` was written to
quantify that trade, and it does not exist.

| prior | log loss | accuracy | duo sd | top-5 | over chance | distinct |
|---|---|---|---|---|---|---|
| 300 | 0.6877 | 0.5442 | 0.8627 | 0.0875 | 0.0233 | 24 |
| 750 | 0.6873 | 0.5418 | 0.3702 | **0.0946** | **0.0305** | 18 |
| 1500 | 0.6873 | 0.5411 | 0.1904 | **0.0946** | **0.0305** | 15 |
| 3000 | 0.6872 | 0.5384 | 0.0966 | 0.0936 | 0.0294 | 14 |
| 6000 | 0.6873 | 0.5377 | 0.0487 | 0.0905 | 0.0264 | 14 |
| 12000 | 0.6873 | 0.5358 | 0.0244 | 0.0905 | 0.0264 | 13 |

**Log loss is flat across the entire range** — 0.6872 to 0.6877, all of it
noise. `tune_priors` did not trade recommendation quality for prediction; it
picked 12000 out of a region where its objective is indifferent, which is a
much smaller charge.

And retuning does not fix the problem. Dropping to 1500 is free on log loss and
weakly better everywhere else, so it is worth doing — but it moves the top-5
from 13 distinct heroes to 15, and **one hero still appears in 100% of them at
every prior above 750**.

### What the real cause is

Even at prior=300, duo delta sd is **0.86** against a hero-rating sd of
**11.38**. The median hero pair in a patch window has five games. No prior
setting can make a term informative when the evidence behind it is that thin,
so no amount of tuning will make pairwise history drive a recommendation.

What *does* make advice depend on the draft is lineup structure rather than
pairwise history — and both of the levers that work are structural:

- **role feasibility**, which is the largest single one, and is what this page
  ships;
- **composition**, which visibly reorders candidates (it promotes four magic
  dealers and drops Freya from first to fourth on an all-physical lineup) but
  only fires at five picks.

The honest statement is therefore not "retune the priors". It is that a
recommender built on pairwise co-occurrence cannot be specific on a corpus this
size, and the specificity it does have comes from structure the model was told
about explicitly. Pick agreement still belongs in the training report beside
log loss, so that a regression in it is visible.

### Both were done on 2026-09-02

`tune_priors` now breaks ties on pick agreement. Any config within 0.001 nats
of the best validation loss is treated as indistinguishable on prediction, and
among those the one that ranks professional picks best wins. Prediction still
decides which configs are admissible; recommendation only chooses among equals.

Fifteen configs were tied. The tuner moved the interaction prior from 12000 to
1500, and the trade is free:

| config | rolling log loss | accuracy | top-5 | chance |
|---|---|---|---|---|
| 12000 (previous) | 0.6861 | 0.5463 | — | — |
| **1500 (chosen)** | **0.6862** | **0.5480** | **0.1017** | 0.0641 |

Log loss is unchanged within noise, accuracy is up, and top-5 agreement is
**1.59× chance**.

**A bug caught in the first attempt, worth recording.** The initial tie-break
also moved `ban_prior` from 200 to 60 and cost 0.0015 nats. The ban term
contributes the same constant to every pick candidate, so it *cannot* affect
pick agreement — meaning it was chosen arbitrarily by grid iteration order among
configs that agreed equally. Agreement now decides, and log loss breaks its
ties, which restored `ban_prior=200` and the 0.0015.

Related: [[Patch-Aware-Weighting]] · [[Eval-Protocol]] · [[Lineup-Composition]]
· [[ADR-0007-No-Fabricated-Data]]


## Measured roles (2026-09-02)

The hard filter rejected **6.45%** of real professional picks. Three quarters of
those rejections were in the **roam** slot, and the cause was one-directional
incompleteness in the role table: heroes recorded as `exp_lane` who are in
practice played as roamers. Khaleed alone accounted for **342 of 1,343**.

Rather than guessing the missing entries, they are measured.
`observed_role_slots()` credits a hero with a slot when it has appeared there in
at least **10%** of its games and at least **30** times — evidence of a role
actually played, not an opinion about one. The union with the recorded roles is
generous in one direction only: it can add a role a hero has demonstrably
filled, never remove a recorded one.

| roles used | rejected | candidate pool |
|---|---|---|
| recorded only | 6.45% | 94 |
| + observed ≥20%, ≥40 games | 3.23% | 102 |
| **+ observed ≥10%, ≥30 games** | **0.78%** | **106** |
| + observed ≥5%, ≥20 games | 0.26% | 115 |

The last row is barely a filter — the unfiltered pool is 119 — which is what
sets the threshold. 39 heroes gained a measured role; Khaleed gains `roam`,
Freya gains `gold_lane`.

### A correction to this page

The table above under "What it buys" reports the filter improving top-5
agreement from 0.0670 to 0.0872. The **margin over chance** barely moved:
0.0236 unfiltered against 0.0238 filtered. Shrinking the candidate pool raises
the observed rate and the chance level together, and almost all of the apparent
gain was that.

The filter's real value is not ranking quality. It is that the console will not
suggest a fifth jungler, and that a drafter reads 106 candidates instead of 119.
Both are worth having; neither is what that table appeared to claim.
