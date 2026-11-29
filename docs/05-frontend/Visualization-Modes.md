---
title: Visualization Modes
tags: [frontend, status/decided]
status: decided
updated: 2026-08-30
---

# Visualization Modes

Decision: [[ADR-0008-Two-Visualization-Modes]]. Honesty rule:
[[ADR-0007-No-Fabricated-Data]]. Palette: [[Design-System]].

## Executive mode — default

For drafting under a timer. Four elements.

| Component | Shows |
|---|---|
| `WinProbBar` | Blue win probability, calibrated, with a confidence band that widens early in the draft |
| `SuggestionList` | Ranked picks/bans: hero, role, resulting win probability, delta from current |
| `RiskSlider` | The shrinkage prior, exposed as DraftGap does — low risk shrinks harder toward conventional picks |
| `SampleBadge` | Games behind each suggestion, so a 4-game estimate never looks like a 400-game one |

Nothing else. If it does not help a decision in the next 50 seconds, it belongs
in expert mode.

## Expert mode

### Kept from BPCoach

**Drafting sequence view** — the paper's strongest idea and our strongest asset.
Modified tree on a pannable canvas; path width proportional to child score;
hero avatars as nodes. Recommendation stages get a horizontal bar chart,
prediction stages a vertical stacked chart of the top three alternatives with
percentages. Click to expand a branch, or pin a custom path.

**Path comparison** — pinned paths side by side, predicted win probability per
remaining round as bars, dashed line at 50%. Bars below 50% marked by position
and label rather than by colour, per [[Design-System]].

**Hero glyph** — avatar ringed by three relationship sectors: countered-by,
counters, best teammates (top three each). Outer rings encode pick rate, ban
rate, win rate. The paper's inner KDA ring is dropped; we have no KDA.

**Patch-change view** — timeline of patches; selecting one compares a hero's
win rate, pick rate and ban rate before and after. The paper's average
kills/deaths/assists bars are dropped for the same reason.

### Replaced — the originals need telemetry we do not have

**Team tendency** replaces the player box plots. BPCoach plots KDA, damage per
minute, damage taken per minute, gold per minute and participation rate; we
have none of those. What we do have is every draft a team has made: hero pool,
ban targets, first-pick tendencies, blue/red side win rate, and — once P2
ingests rosters — per-player hero pools and win rates. This satisfies the
paper's DR5 at the level our data actually supports.

**Composition radar** replaces the six-axis team radar. The paper's axes are
win rate, team KDA, average game duration, average tyrants, average dragons and
average towers; we can compute exactly one. The replacement uses axes derivable
from the draft itself: role coverage, magic/physical balance, engage, frontline
and scaling.

**Dropped entirely:** the word cloud. It needs a text corpus we do not have,
and word clouds encode magnitude badly.

### New — enabled by the rating engine

**Attribution waterfall.** The headline. Every point of win probability traced
to a named term: each hero's own rating, each duo, each cross-team matchup,
each ban, the side term. This is what [[ADR-0002-Rating-Engine-Over-Neural-Net]]
buys, and it is the direct answer to [[MLBB-io-Teardown]] — a static per-hero
score cannot decompose, because there is nothing inside it.

**Ban denied-value.** What a ban removes from the opponent's best available
response. BPCoach does not model bans; MLBB has ten.

**Uncertainty surface.** Shrinkage made visible — how much a suggestion rests
on evidence versus on the prior.

## Data honesty

Every component declares the fields it needs. Missing fields render as an empty
state. No component fills a gap with a plausible number — that is what v1.x
did, and it is why its radar was noise. See
[[ADR-0007-No-Fabricated-Data]].

| Needs | Have | Source |
|---|---|---|
| Draft, outcome, patch, teams | yes | existing corpus |
| Player rosters | after P2 | Liquipedia `match2players` |
| KDA, damage, gold, objectives, duration | **no** | would need Bayes or an official API |

Related: [[Design-System]] · [[bpcoach]] · [[DraftGap-Teardown]] · [[ADR-0009-Fixed-Shell-Overlay-Detail]]
