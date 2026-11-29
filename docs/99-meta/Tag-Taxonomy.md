---
title: Tag Taxonomy
tags: [meta, status/living]
status: living
updated: 2026-08-30
---

# Tag Taxonomy

Every note carries **one status tag** and **at least one domain tag**.

## Status

| Tag | Meaning |
|---|---|
| `#status/open` | Unresolved. Needs a decision. Shows amber in the graph. |
| `#status/decided` | Settled. ADRs live here once accepted. |
| `#status/living` | Kept current as the project moves. |
| `#status/superseded` | Replaced. Never deleted — link to what replaced it. |

## Domain

`#domain/draft` · `#ml` · `#data` · `#frontend` · `#architecture` ·
`#research` · `#adr` · `#moc` · `#meta`

## Frontmatter

```yaml
---
title: Human readable title
tags: [ml, status/open]
status: open
updated: 2026-08-30
---
```

ADRs additionally carry `date` and `phase`. Notes with a scheduled resolution
carry `decided_in: P2`.

## Conventions

- Link liberally with double-bracket wikilinks. A link to a note that does not exist yet
  is a valid marker of work to do, not an error.
- Filenames are `Title-Case-With-Hyphens.md`; ADRs are
  `ADR-NNNN-Short-Slug.md`.
- Absolute dates only, never "last week".
- ADRs are immutable once decided. Reversal means a new ADR that supersedes.
