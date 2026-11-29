---
title: ADR-0003 Use the MediaWiki API, not an HTML scraper
tags: [adr, data, status/decided]
status: decided
date: 2026-08-30
phase: P2
---

# ADR-0003 · MediaWiki API, not an HTML scraper

## Context
Liquipedia's v3 LiquipediaDB API moved to enterprise-only, breaking
`pipeline/refresh_data.py`. The initial instinct was to write a web scraper.

Their API Terms of Use state: *"Automated access to non-API endpoints (ie,
generated HTML pages) is not permitted."*

## Decision
No HTML scraping of Liquipedia. Use the **free MediaWiki API**
(`action=query&prop=revisions`) to read `Match2` wikitext from tournament
pages, honouring their published limits: 1 request per 2 seconds general,
1 per 30 seconds for `action=parse`, a custom User-Agent with contact details,
gzip support, connection reuse, and CC-BY-SA 3.0 attribution surfaced in the
product.

Separately, **apply for the educational / non-commercial LiquipediaDB tier**.
If granted, 60 requests/hour is far better and becomes the primary path, with
MediaWiki as fallback.

## Rationale
A scraper would breach the terms, risk an IP ban, and put the project's whole
data supply on a legally unstable footing. The MediaWiki path is free,
permitted, and sufficient given aggressive caching and incremental fetching.

## Consequences
- Slower initial backfill; mitigated by revid-keyed disk caching and
  incremental `rvstartid` fetching.
- Attribution is a product requirement — the UI needs a visible credit line.
- Wikitext parsing is more fragile than a JSON API; template changes must be
  detected by ingest validation rather than discovered as silent data loss.
