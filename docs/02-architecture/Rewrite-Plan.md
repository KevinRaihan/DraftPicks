---
title: Rewrite Plan
tags: [architecture, status/living]
status: living
updated: 2026-08-30
---

# Rewrite Plan — P0 to P6

## P0 · Triage — **done** 2026-08-30

Stop the bleeding, no new features. Legacy frozen at `v1.2-legacy`.
Outcome recorded in [[Project-Status]].

## P1 · Docs vault + canonical draft spec — in progress

This vault. Plus one shared draft specification consumed by both ends.

The spec itself is **deferred to P2** at the user's request: which modes we
support is a product decision, and the sequence follows from it. See
[[Draft-Format]] for the evidence gathered so far.

## P2 · Data layer rebuild

Opens with a **drafting-mode discussion**: tournament only, or ranked's blind
bans too; whether to support Brave Draft / global ban series rules; whether to
keep the 3.3% of the corpus using the legacy 6-ban format.

Then:

- `sources/liquipedia_mw.py` — free MediaWiki API, parsing `Match2` wikitext.
  Not an HTML scraper; see [[ADR-0003-Liquipedia-MediaWiki-Not-Scraping]].
- `sources/liquipedia_lpdb.py` — keep the v3 client, activate if the
  educational tier is granted.
- Idempotent ingest with `source`, `revid`, `fetched_at`; dedup on
  (tournament, date, teams, game number).
- Schema adds `patch`, `side`, `series_id`, and **per-pick role assignment** —
  the hard requirement, see [[Roles]].

Target: 12k–20k matches through the 2026 season.

## P3 · Rating engine

Bayesian additive rating engine as the default, neural net gated behind it.
Rationale in [[ADR-0002-Rating-Engine-Over-Neural-Net]], method in
[[DraftGap-Teardown]], acceptance bar in [[Eval-Protocol]].

Search becomes greedy 1-ply by default with an optional 2-ply opponent-response
toggle, replacing the incorrect MCTS.

## P4 · Frontend revamp

Ground-up rebuild on a monochrome palette with red and blue reserved for team
identity. See [[Design-System]] and
[[ADR-0005-Monochrome-UI-Palette]]. Can start as soon as P1 lands; does not
depend on the model.

## P5 · Tracking / MLOps

MLflow, gated deploys, served-prediction logging, drift alarms, CI. Extends the
manifest contract from P0. See [[Model-Manifest-Contract]].

## P6 · Hardening

Split oversized services, caching, structured logging, input validation, golden
tests on the draft state machine, Docker.

## Sequencing

```
P0 triage      ██                                              done
P1 vault+spec    ███                                           2-3d
P2 data            ████████████                                1-1.5w
P3 rating                      ██████████████                  1.5w
P4 frontend                    ██████████████████              2w    ║ parallel
P5 tracking                        ██████████                  1w    ║ parallel
P6 hardening                                  ██████████       1w
```

P2 gates P3. P4 can run alongside from the end of P1.

Related: [[Audit-2026-08]] · [[System-Overview]]
