---
title: ADR-0001 Vault as source of truth
tags: [adr, status/decided]
status: decided
date: 2026-08-30
phase: P1
---

# ADR-0001 · The vault is the source of truth for *why*

## Context
The project was built by agents in 2025 and left for eight months. Every design
rationale was lost. The audit had to re-derive from code what a paragraph could
have said — including a live train/serve skew that had gone unnoticed the whole
time.

`ROADMAP.md` and `TASKS.md` exist but are stale checklists, not reasoning.

## Decision
`docs/` is an Obsidian vault and the single home for rationale, domain
knowledge, decisions and research. Code documents *what*; the vault documents
*why*, *what was rejected*, and *what is still open*.

ADRs are numbered, dated and immutable once decided. A reversal is a **new**
ADR that supersedes the old one; the old one is marked `#status/superseded` and
never edited away.

## Consequences
- Non-obvious change requires a vault note or an ADR.
- Open questions are visible as `#status/open` rather than living in chat.
- `ROADMAP.md` and `TASKS.md` become pointers into the vault.
