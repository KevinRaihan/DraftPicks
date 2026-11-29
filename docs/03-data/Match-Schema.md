---
title: Match Schema
tags: [data, status/living]
status: living
updated: 2026-08-30
---

# Match Schema

## Current — `game` table (P2)

One row per **game**, not per series. Written by `pipeline/ingest.py`.

| Group | Columns |
|---|---|
| Identity | `game_key` (stable across re-ingest), `series_id`, `game_number`, `best_of` |
| Provenance | `source`, `source_page`, `source_revid`, `fetched_at` |
| Context | `tournament`, `tier`, `date`, `patch` |
| Sides | `blue_team`, `red_team`, `winner` — resolved from `team1side`, see [[Side-Assignment-Bug]] |
| Draft | `blue_picks`, `red_picks`, `blue_bans`, `red_bans` (JSON, draft order) |
| Extra | `duration_seconds`, `mvp` |
| Quality | `draft_format`, `usable`, `issues` |

`usable = 1` requires a known winner, five picks per side, resolved sides, the
10-ban tournament format, and no recorded issues. Unusable rows are **kept**
with their issues, so the corpus can be re-partitioned without re-fetching.

An `ingest_run` table records each run: pages seen, games written, unresolved
hero slugs, request count.

## Legacy — `match` table

Left untouched so `v1.2-legacy` keeps working. **Do not train on it**: its
sides are wrong ([[Side-Assignment-Bug]]) and it stops at 2025-12-13.

## Previous documentation of the legacy table

Two tables, SQLite.

**`hero`** — 129 rows, ids 1..129. Name, `primary_role`, `secondary_roles`,
`damage_type_magic`, `damage_type_physical`, `meta_tier`, `pick_rate`,
`ban_rate`.

**`match`** — 5,470 rows. `id`, `tournament`, `date`, `patch`,
`blue_team_name`, `red_team_name`, `blue_picks`, `red_picks`, `blue_bans`,
`red_bans` (JSON arrays), `winner` (`"blue"` / `"red"`).

Coverage: 2023-07-13 to 2025-12-13, 106 tournaments, 131 distinct heroes seen.
Outcome split 3,028 blue / 2,442 red — a **55.4% blue-side prior** any model
must be measured against.

> [!note] Two hero indexes exist
> The `hero` table has 129 rows, but `hero_stats.json` indexes **131** heroes,
> because its index is built from heroes seen in matches *union* the hero
> reference. They are different ID spaces and must not be confused. MCTS uses
> DB ids; the model uses the stats index. See [[Model-Manifest-Contract]].

## Data quality

Draft shape across the corpus:

| Shape (bp, rp, bb, rb) | Picks | Bans | Matches | Share |
|---|---|---|---|---|
| (5, 5, 5, 5) | 10 | 10 | 5,256 | 96.1% |
| (5, 5, 3, 3) | 10 | 6 | 179 | 3.3% |
| (5, 5, 0, 0) | 10 | 0 | 24 | 0.4% |
| other | 10 | 1–9 | 11 | 0.2% |

Picks are complete in every row. Bans are not: 214 matches (3.9%) have missing
or partial ban data. P2 must tag these rather than silently treat an absent ban
as "no ban" — the 6-ban rows are a **different format**, while the 0-ban and
malformed rows are **missing data**. Conflating them teaches the model that
bans do not matter.

## Required additions in P2

| Field | Why |
|---|---|
| `role_assignment` per pick | The P3 engine is role-conditioned. `blue_pick_1..5` is draft order, not role. See [[Roles]]. |
| `patch` (populated, normalised) | Temporal splits and recency weighting. See [[Eval-Protocol]]. |
| `series_id`, `game_number` | Series-level formats such as Brave Draft. |
| `draft_format` | Distinguishes 10-ban from legacy 6-ban rows. |
| `source`, `revid`, `fetched_at` | Provenance and idempotent re-ingest. |
| `side` | Explicit, rather than implied by column name. |
| `duration_seconds`, `mvp` | Available from the Map template (`length=`, `mvp=`) and cheap to store. |
| ~~player rosters~~ | **Deferred** — not obtainable on the free path. See [[Backlog-Player-Rosters]]. |

## Not obtainable

Per-player telemetry — KDA, damage per minute, damage taken, gold per minute,
participation rate, game duration, objectives — is **not** in Liquipedia's
match data. It would require Bayes Esports or an official API. Five of the six
axes of BPCoach's team radar and all five of its player box plots depend on it,
which is why those views are replaced rather than rebuilt. See
[[ADR-0007-No-Fabricated-Data]].

Related: [[Data-Sources]] · [[Draft-Format]]
