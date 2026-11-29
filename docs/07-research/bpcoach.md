---
title: BPCoach
tags: [research, status/decided]
status: decided
updated: 2026-08-30
source: "Exploring Hero Drafting in Professional MOBA Tournaments via Visual Analytics"
---

# BPCoach

The academic system the v1.x UI was modelled on. Visual analytics for hero
drafting in Honor of Kings King Pro League. Paper in `references/`.

## Method

Hero drafting framed as a two-player zero-sum game. MCTS for the next pick, a
learned win-rate predictor as the value, a drafting predictor for the
opponent's likely action. Front end presents optimal and alternative paths.

Seven expert-derived factors: drafting sequence, player performance on a hero,
player overall status, team performance, play style, hero adaptability to
patches, and hero relationships.

Six design requirements: DR1 recommend and predict; DR2 show paths and
alternatives; DR3 support what-if and predict win rates; DR4 quantify synergy
and counters; DR5 show team- and player-specific data; DR6 show patch effects.

## The six views

| View | Content |
|---|---|
| BP view | Draft control panel plus a bar chart of player appearances, win/loss coloured |
| Drafting sequence view | Path tree with alternatives, player status, path comparison |
| Player view | Five box plots: KDA, damage per minute, damage taken per minute, gold per minute, participation rate |
| Hero view | Glyph — three relationship sectors plus KDA, pick rate, ban rate, win rate rings |
| Team view | Six-axis radar (win rate, KDA, duration, tyrants, dragons, towers) plus a word cloud |
| In-game change view | Patch timeline, before/after bars for win rate, pick rate, ban rate, K/D/A |

## Why we cannot rebuild it as specified

BPCoach runs on full per-player match telemetry. **We have draft and outcome
only.** No player statistics, no gold, no damage, no objectives, no duration.

The v1.x agents built the views anyway and filled the gaps with `Math.random()`
— see [[ADR-0007-No-Fabricated-Data]]. That is the actual origin of the
"generated" feel: the visual vocabulary was copied from a paper whose data we
never had.

Feasible for us: the sequence view, path comparison, hero glyph (minus the KDA
ring), and the patch-change view (minus the K/D/A bars). Not feasible: the
player box plots, five of the six radar axes, the word cloud.

## What we add that it lacks

- **Ban modelling.** BPCoach's views barely treat bans; MLBB has ten per game.
- **Additive attribution.** Its MCTS value is opaque, so it can rank but not
  explain. Our rating engine decomposes — see [[Visualization-Modes]].
- **Explicit uncertainty.** BPCoach shows point estimates.

## What it gets right and we should keep

- "Overview first, zoom and filter, then details on demand."
- Avatars as nodes — experts found them more readable than labels.
- Their rejected alternatives are documented and worth heeding: pie charts
  around avatars were rejected as unintuitive and visually overwhelming;
  circular bar charts were rejected because they do not identify the hero.

Related: [[Visualization-Modes]] · [[DraftGap-Teardown]]
