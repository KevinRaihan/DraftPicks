---
title: Data Sources
tags: [data, status/living]
status: living
updated: 2026-08-30
---

# Data Sources

## Liquipedia — licence terms first

> [!danger] HTML scraping is prohibited
> Liquipedia's API Terms of Use state: *"Automated access to non-API endpoints
> (ie, generated HTML pages) is not permitted."*
>
> A scraper over `liquipedia.net/mobilelegends/...` pages would breach the
> terms and risk an IP ban. This is why the plan uses the MediaWiki API
> instead. See [[ADR-0003-Liquipedia-MediaWiki-Not-Scraping]].

### The two APIs

| | MediaWiki API | LiquipediaDB (v3) |
|---|---|---|
| Access | Free, public, no key | Approved request + credentials |
| Rate limit | 1 req / 2 s general; **1 req / 30 s** for `action=parse` | 60 req / hour |
| Status | Available now | Enterprise-only during their revamp; free tier stated for educational / non-commercial / open-source, via contact form |

### Client requirements (both APIs)

- **Custom User-Agent** identifying the project and including contact details.
  Generic agents like `python-requests` risk being blocked.
  Built by `pipeline/sources/contact.py` from `LIQUIPEDIA_CONTACT`, which is
  read from the environment or a gitignored `.env`. The clients **raise** when
  it is unset rather than sending a placeholder: an unreachable contact address
  is worse than an absent one, because it looks like compliance. The address
  was hard-coded until 2026-09-04, when publishing the repository made that a
  way of handing a personal email to scrapers.
- HTTP client must accept `Content-Encoding: gzip`.
- Re-use the HTTP client across requests; do not open a new connection per call.
- Authenticate only when necessary.
- **CC-BY-SA 3.0 attribution to Liquipedia** wherever the data is surfaced.
  This is a product requirement, not a courtesy. **Landed 2026-09-04** in the
  console shell header, as a `rel="license"` link. It sits in the shell rather
  than inside a panel because every number on screen derives from this data,
  and a credit that can be closed is not a credit. `npm run smoke` asserts it,
  so a layout change cannot drop it silently.

  It was missing for the whole of P4. Nobody noticed because the component
  named `AttributionStrip` is the *model's* term breakdown — the name was
  taken, so the absence read as presence.

### Our approach

1. `sources/liquipedia_mw.py` — MediaWiki path, available immediately.
   `action=query&prop=revisions&rvprop=content` over tournament pages, parsing
   `Match2` wikitext templates for picks, bans, side, patch and date.
   Disk cache keyed by page + `revid`; incremental via `rvstartid`.
2. `sources/liquipedia_lpdb.py` — the v3 client. **Apply for the educational
   tier in parallel**; 60 req/hour is far better than 1 req/30 s if granted.

> [!note] Superseded 2026-09-04
> The v3 client lived in `pipeline/refresh_data.py`, which was deleted with the
> rest of the v1 pipeline; its headers and backoff had already been carried
> across into `sources/liquipedia_mw.py`. The MediaWiki path is the only one in
> use. The file remains in git history at tag `v1.2-legacy`.

## Secondary source — ranked ladder statistics

Pro data cannot cover a hero released last month: no pro games exist yet. A
ranked-ladder statistics source gives hero-level win/pick/ban rates usable as a
**prior** for low-sample heroes, feeding the shrinkage in
[[Eval-Protocol]].

Open question for P2: whether ranked data also enters the model directly.
Ranked drafts and pro drafts are different distributions, and blending them
naively would corrupt both.

## What discovery actually found

Searching `insource:"t1h1"` — pages whose wikitext contains a hero-pick
parameter — finds **1,814 pages** with draft data, against the 106 tournaments
the v1.x corpus covered. Precise, because it matches pages that actually carry
drafts and picks up the group-stage and playoff subpages where matches live,
which a category walk misses.

Tier is read per page from `liquipediatier` and **recorded, not filtered on**.
Low-tier games are a different meta but they are still evidence; deciding what
to train on belongs to the model, not the ingest.

Also available and now stored, contrary to the earlier assessment: **game
duration** (`length=13:13`) and **MVP** (`mvp=`, series-level). Player rosters
are not — see [[Backlog-Player-Rosters]].

## Current state

Resolved. The MediaWiki path replaced the dead v3 client in P2, and the corpus
now runs to **2026-08-30** — 66,952 games across 1,806 tournament pages, of
which 34,357 are usable. See [[Corpus-2026-08]].

The note this section replaced described the corpus frozen at 2025-12-13 with
`refresh_data.py` failing on a missing API key. That is what P2 fixed.

Related: [[Match-Schema]] · [[Rewrite-Plan]]

## Hero portraits

`backend/scripts/download_hero_images.py`, into
`frontend/public/heroes/head/` and `smallmap/` with a `hero_mapping.json`
index the console reads to decide whether a portrait exists.

**The source host has moved.** The original endpoint,
`mlbb-stats.ridwaanhall.com`, no longer resolves. The service is now **Rone
Arena API** at `https://arena.rone.dev/api/heroes`, which serves the same
payload shape under a different path. The script tries endpoints in order and
takes the first that answers; `MLBB_STATS_URL` overrides the lot.

**It paginates.** `size` and `index`, defaulting to 20 per page. Taking the
first page and calling it the hero list truncated the mapping from 130 entries
to 20, which is worse than it sounds: the console reads that mapping to decide
whether a portrait exists, so every hero past the first page would have shown
a monogram despite having an image on disk. The script now follows pages, and
refuses to write a mapping holding fewer entries than there are images.

Re-runs skip heroes already on disk, so picking up a new hero costs a handful
of requests rather than 266. `REDOWNLOAD=1` forces a full refresh.

**All 133 heroes have portraits** as of 2026-08-31.

### Rone Arena API — worth knowing about

`arena.rone.dev` is actively maintained (160 stars, last pushed 2026-08-29)
and publishes OpenAPI at `/api/openapi.json`. It carries a great deal we do
not have, and some of it is tempting:

| Endpoint | Carries |
|---|---|
| `/api/heroes` | portraits, plus Moonton's own `relation`: `strong`, `weak`, `assist` hero ids |
| `/api/heroes/rank` | ladder win / pick / ban rates |
| `/api/heroes/{id}/counters`, `/compatibility`, `/relations` | counter and synergy data |
| `/api/academy/heroes/{id}/stats`, `/lane`, `/trends`, `/teammates` | per-hero statistics and lane distribution |

**Use it for images without hesitation. Treat everything else with care.**
Two reasons. It is *ladder* data, and we measured that lower-tier play is a
different meta — tier 4–5 games hurt the model when included
([[Patch-Aware-Weighting]]). And its counter and synergy figures are somebody
else's derived statistics with an unpublished methodology; we cannot see the
sample sizes behind them, which is precisely what the Evidence Sheet exists to
show.

The `relation` block is a different matter: `strong` / `weak` / `assist` are
Moonton's own designer-assigned relationships, not derived statistics. Coarse
— a handful of hero ids each — but authoritative in a way a scraped win rate
is not, and a candidate prior for the synergy work in
[[Hero-Attributes-Evaluation]].
