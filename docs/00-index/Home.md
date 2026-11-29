---
title: Home
tags: [moc]
status: living
updated: 2026-09-04
---

# MLBB Draft Recommender — Vault Home

Draft assistant for Mobile Legends: Bang Bang. Predicts win probability for a
draft state and recommends the next pick or ban, with the reasoning shown.

This vault is the project's memory. Code says *what*; this says *why*.

## Start here

- [[Project-Status]] — where the rewrite is right now
- [[Backlog]] — everything known and not done
- [[Audit-2026-08]] — what was wrong with the inherited system
- [[Rewrite-Plan]] — the P0–P6 phases

## Map of content

| Folder | Holds |
|---|---|
| `00-index` | MOCs and status. Start here. |
| `01-domain` | MLBB rules. Draft format, roles, vocabulary. |
| `02-architecture` | How the system is built, and the audit of how it was. |
| `03-data` | Where match data comes from, licence terms, schema. |
| `04-ml` | Model design, evaluation protocol, known defects. |
| `05-frontend` | Design system and component inventory. |
| `06-decisions` | ADRs. Numbered, dated, immutable once decided. |
| `07-research` | Teardowns of prior art. |
| `99-meta` | Templates and conventions. |

## Architecture

- [[System-Overview]] — how the pieces fit together after the rewrite
- [[Rewrite-Plan]] — the P0–P6 phases
- [[Audit-2026-08]] — what was wrong with the inherited system

## Domain

- [[Draft-Format]] — pick/ban sequence · decided, see [[ADR-0006-Draft-Sequence]]
- [[Roles]] — the five MLBB lane roles
- [[Glossary]]

## Data

- [[Data-Sources]] — Liquipedia terms, the MediaWiki path
- [[Match-Schema]]
- [[Corpus-2026-08]] — what we actually have to train on
- [[Side-Assignment-Bug]] — 40% of the old corpus had inverted sides
- [[Tier-Inheritance-Bug]] — 6,054 games silently dropped by the tier filter
- [[Patch-Timeline]] — 113 dated patches and 1,526 hero balance changes
- [[Backlog-Player-Rosters]] — deferred, player data is not on the free path

## Model

- [[Eval-Protocol]] — how a model is allowed to claim it is good
- [[Known-Model-Defects]] — the leakage and skew inherited from v1.x
- [[Model-Manifest-Contract]] — train/serve consistency guard
- [[Rating-Engine]] — the additive model, and the negative result it started with
- [[Patch-Aware-Weighting]] — how patch-indexed evidence reversed that result
- [[Meta-Statistics]] — presence, ban priority and win rates per patch window
- [[Game-Tempo]] — early- and late-game strength, measured from game duration
- [[Hero-Attributes-Evaluation]] — do the hand-written archetypes carry signal? yes
- [[Lineup-Composition]] — archetype balance, and the cross-team term
- [[Role-Feasibility]] — candidates filtered by matching, not by lookup
- [[Ban-Book-Move]] — opening bans come from the meta, not from the model
- [[Threat-Denial]] — later bans rank by value *to the opponent*
- [[Pick-Ranking-Negative]] — ranking picks by popularity, and why it failed

## Frontend

- [[Design-System]]
- [[Visualization-Modes]] — executive and expert modes
- [[Console-Implementation]] — what is built, and what is still P4c

## Prior art

- [[Rone-Arena-API]] — tested its statistics against our corpus; portraits only

- [[DraftGap-Teardown]] — the model we are borrowing from
- [[bpcoach]] — the paper the v1.x UI copied, and what of it we can honestly rebuild
- [[MLBB-io-Teardown]] — the anti-pattern

## Decisions

- [[ADR-0001-Vault-As-Source-Of-Truth]]
- [[ADR-0002-Rating-Engine-Over-Neural-Net]]
- [[ADR-0003-Liquipedia-MediaWiki-Not-Scraping]]
- [[ADR-0004-Train-Serve-Manifest-Contract]]
- [[ADR-0005-Monochrome-UI-Palette]]
- [[ADR-0006-Draft-Sequence]]
- [[ADR-0007-No-Fabricated-Data]]
- [[ADR-0008-Two-Visualization-Modes]]
- [[ADR-0009-Fixed-Shell-Overlay-Detail]]

## Conventions

Tags: `#status/open` · `#status/decided` · `#status/living` · `#status/superseded`,
plus a domain tag (`#domain/draft`, `#ml`, `#data`, `#frontend`).
See [[Tag-Taxonomy]].
