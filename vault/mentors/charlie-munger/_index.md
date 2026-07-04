---
note_type: index
mentor: charlie-munger
last_updated: 2026-07-03
status: draft
---

# Charlie Munger — Index

Hand-curated, **structure-only** table of contents for the Charlie Munger corpus. Regenerated on milestone events, NOT auto-rebuilt — and by design it carries **no note counts or note listings**: numbers hardcoded here drift the moment the next note lands (an earlier revision of this page under-reported the directory by more than 4x). Counts live in the Bases dashboard, never here (PW-26; the same anti-count rule as the README and CLAUDE §7 Mistake-Fix #1).

> [!info] Persona card
> See [[charlie-munger|the persona card]] for voice, frameworks, abstention rules, and source chronology.

## What lives here (structure, not counts)

- `raw/` — immutable captured sources: Munger speeches, interview and podcast transcripts, Daily Journal meeting transcripts. Never edited after capture.
- `atomic/` — distilled principles, one claim per note, each block-anchored (`^p-N` / `^ts-N`) back to its raw source.

**Live counts and listings:** open `_system/vault.base` — the "By mentor" view filtered to `mentor == "charlie-munger"`, plus "Atomic by kind" and "By theme".

## Sources to ingest first (priority order)

These are the sources I'd ingest before any others to ground the corpus in Munger's load-bearing thinking. URLs in [[CLAUDE]] Section 9 + the parent plan's Section 13.

### Tier S — Canonical Munger primary sources

- **The Psychology of Human Misjudgment** (USC Law 1995, revised 2005) — 25 cognitive biases, the most-cited Munger work
- **A Lesson on Elementary Worldly Wisdom** (USC Business 1994) — mental-models foundation
- **Practical Thought About Practical Thought** (USC Business 1996) — multi-disciplinary thinking
- **Academic Economics: Strengths and Faults After Considering Interdisciplinary Needs** (UCSB 2003)
- **Harvard School Commencement** (1986) — the "how to guarantee misery" inversion talk
- **Foundation Financial Officer's Speech** (1998)
- **USC Law Commencement** (2007)
- **Acquired Podcast Munger Interview** (April 2023) — final great long-form interview

### Tier S — Daily Journal annual meetings (2014-2023)

Munger as DJCO Chairman, ~10 meetings of candid Q&A. Whitney Tilson + others have compiled transcripts.

### Tier S — YouTube playlists (added per plan Section 13.3)

12 Munger-focused playlists curated by the user. Triple-validated dedup methodology in CLAUDE.md Section 8.

### Tier A — Books (hand-extract, copyrighted)

- **Poor Charlie's Almanack** (Peter Kaufman, ed.) — the definitive Munger compilation
- **Damn Right!** (Janet Lowe) — biography
- **Charlie Munger: The Complete Investor** (Tren Griffin) — secondary index

## Atomic notes by theme

Per-theme listings are **not maintained here** (they drift; Bases aggregates them live). Browse via:

- the Bases "By theme" view in `_system/vault.base`, or
- the theme MOCs directly: [[mental-models]] · [[inversion]] · [[lollapalooza-effects]] · [[circle-of-competence]] · [[moats]] · [[temperament-and-patience]] · [[quality-vs-price]] (plus the rest of the canonical 11 in `_moc/themes/`).

## Raw sources captured

Not listed here (drifts). Browse via the Bases "Source notes (raw)" view, grouped by mentor and ordered by `published`.

## Maintenance

| Trigger | Action |
|---|---|
| Milestone events (or quarterly) | Re-curate the STRUCTURE of this index by hand (sections, priority sources, pointers) |
| Always | NEVER hardcode note counts or per-note listings here — counts live in `_system/vault.base` |
| Quarterly | Walk the Bases dashboard "By mentor" view; flag stale drafts |
| When a new theme MOC is added | Cross-link from the theme pointer list here |

## How to use this index when researching

1. Working on a stock thesis (a dossier in `research/dossiers/`)? Browse the theme MOCs or the Bases "By theme" view, follow wikilinks to atomic notes, then to raw sources.
2. Need Munger's voice on a topic he was silent about? See the [[charlie-munger|persona card]] abstention rule — refuse to speculate.
3. Found a great Munger source not yet in the vault? Capture into `mentors/charlie-munger/raw/<slug>.md` using the `_system/templates/raw.md` template.
