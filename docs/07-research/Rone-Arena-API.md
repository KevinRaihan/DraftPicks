---
title: Rone Arena API
tags: [research, data, status/decided]
status: decided
updated: 2026-09-02
---

# Rone Arena API

**Decision: use it for hero portraits. Do not use its statistics.**

`arena.rone.dev` — actively maintained, 160 stars, OpenAPI at
`/api/openapi.json`. It replaced `mlbb-stats.ridwaanhall.com`, which stopped
resolving. It is a good project; it simply measures a different game from the
one we model.

## What it offers

| Endpoint | Carries |
|---|---|
| `/api/heroes` | portraits, plus Moonton's `relation`: `strong`, `weak`, `assist` hero ids |
| `/api/heroes/rank` | ladder win / pick / ban rates |
| `/api/heroes/{id}/counters`, `/compatibility`, `/relations` | counter and synergy figures |
| `/api/academy/heroes/{id}/stats`, `/lane`, `/trends`, `/teammates` | per-hero statistics |

Portraits are unambiguous and now the project's source for all 133 heroes —
see [[Data-Sources]].

## The statistics were tested and failed

Both offerings were checked against 29,719 tier ≤ 3 tournament games.

### Moonton's designer relations do not predict professional outcomes

273 `assist` pairs and 552 directed counter pairs, drawn from the game's own
data rather than anyone's scraping.

| test | result | z |
|---|---|---|
| `assist` duos win rate together | **49.31%** vs 50.03% for every other pair | **−2.07** |
| `strong against` matchups, favoured side | **49.92%** | −0.31 |

Designer-labelled synergy pairs win *slightly less* than average, and
designer-labelled counters are indistinguishable from a coin flip. These
labels drive the in-game recommendation UI for ladder players. In professional
play both teams understand every matchup, and a counter that is real
mechanically is answered by preparation before it reaches the win column.

### Ladder statistics are uncorrelated, and pick rate is inverted

90 heroes with reliable figures on both sides:

| | correlation |
|---|---|
| ladder win rate vs pro win rate | **+0.091** |
| ladder ban rate vs pro ban rate | **+0.029** |
| ladder pick rate vs pro pick rate | **−0.163** |

Not merely unhelpful — **what ladder players pick is mildly anti-correlated
with what professionals pick.** Individual heroes diverge enormously: Lukas
wins 53.3% on ladder and 28.9% in our window; Ruby 49.2% and 61.6%.

This is the same finding as the tier sweep in [[Patch-Aware-Weighting]], where
including tier 4–5 amateur games made the model worse. Lower-level play is a
different game, and this is a second, independent measurement of it.

## The comparison that matters

The operator's hand-written archetype table — eight tags per hero, no source,
written from domain judgement — **outperforms both** for our purpose:

| source | result |
|---|---|
| hand-written archetype pairs | `cc + cc` **z = +4.96**, `sustain + sustain` **z = −3.47** |
| hand-written composition features | **+0.0019 nats** on rolling origin |
| Moonton designer `assist` pairs | z = −2.07 (wrong direction) |
| Moonton designer counters | z = −0.31 |
| ladder win rate | r = +0.09 |

See [[Hero-Attributes-Evaluation]]. The lesson is not that the API is poor. It
is that a label written by someone reasoning about *professional drafting*
beats a precise measurement of a different population.

## What we would use it for

- **Portraits.** Done.
- **New hero discovery.** `/api/heroes` names heroes before they appear in
  tournament data, which is how Hirara, Marcel and Sora were found missing.
- **Nothing displayed as a statistic**, unless something changes. Its figures
  carry no visible sample size, which is the one thing
  [[ADR-0009-Fixed-Shell-Overlay-Detail]]'s Evidence Sheet exists to show.

Related: [[Data-Sources]] · [[Hero-Attributes-Evaluation]] · [[Patch-Aware-Weighting]] · [[ADR-0007-No-Fabricated-Data]]


## The assets are vendored (2026-09-02)

All 268 portrait files — 29 MB, `head/` and `smallmap/` for 133 heroes — are
**committed to the repository**, so the upstream host disappearing cannot take
the existing images with it. `mlbb-stats.ridwaanhall.com` already died once and
the project moved here; the vendored copy is the answer to that happening again.

What the host is still needed for is **new heroes**. Nothing else.

### Coverage guard

```bash
python backend/scripts/check_hero_images.py --strict
```

Checks that every hero in the corpus has a mapping entry, that every mapping
entry points at a file that exists, and that the mapping has no orphans. Runs in
CI. Currently 133/133 with no gaps.

It guards two failures that are silent by nature. A hero added to the corpus
with no portrait renders as a monogram — a legitimate fallback, so nothing else
would notice. And a mapping entry pointing at a missing file is worse than no
entry: the page requests it, the request 200s with the SPA shell, and the image
fails to decode. That second one shipped once, when `hero_mapping.json` was
truncated to a single page of API results while the images sat on disk.

### Re-fetch drill

When a new hero appears in the corpus:

```bash
python backend/scripts/download_hero_images.py          # paginated, skips existing
python backend/scripts/check_hero_images.py --strict    # confirm
git add frontend/public/heroes && git commit
```

The script pages at 20 per request (`size=200` is not honoured), fetches only
what is missing, and refuses to write a mapping smaller than the number of
images on disk — the guard added after the truncation above.

If `arena.rone.dev` is gone, the script takes an endpoint override. Failing
that, the vendored copy still serves every hero the corpus knows about, and a
new hero renders as a monogram until someone supplies an image. That is a
degradation, not an outage.
