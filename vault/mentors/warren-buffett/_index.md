---
note_type: index
mentor: warren-buffett
last_updated: 2026-07-03
status: draft
---

# Warren Buffett — Index

Hand-curated, **structure-only** table of contents for the Warren Buffett corpus. Regenerated on milestone events, NOT auto-rebuilt — and by design it carries **no note counts or note listings**: numbers hardcoded here drift the moment the next note lands (an earlier revision of this page under-reported the directory by more than 4x). Counts live in the Bases dashboard, never here (PW-26; the same anti-count rule as the README and CLAUDE §7 Mistake-Fix #1).

> [!info] Persona card
> See [[warren-buffett|the persona card]] for voice, frameworks, abstention rules, and source chronology.

## What lives here (structure, not counts)

- `raw/` — immutable captured sources: Berkshire shareholder letters, annual-meeting transcripts, interviews. Never edited after capture.
- `atomic/` — distilled principles, one claim per note, each block-anchored (`^p-N` / `^ts-N`) back to its raw source.

**Live counts and listings:** open `_system/vault.base` — the "By mentor" view filtered to `mentor == "warren-buffett"`, plus "Atomic by kind" and "By theme".

## Sources to ingest first (priority order)

These are the sources I'd ingest before any others to ground the corpus in Buffett's load-bearing thinking. URLs in [[CLAUDE]] Section 9 + the parent plan's Section 13.

### Tier S — Canonical Buffett primary sources

- **Berkshire Hathaway shareholder letters 1977-2024** — 48 letters at https://www.berkshirehathaway.com/letters/letters.html. THE primary Buffett source.
- **Buffett Partnership Letters 1957-1969** — early Buffett thinking pre-Berkshire, ~30 letters, archived at csinvesting.org
- **Berkshire annual meeting transcripts 1994-2024** — buffett.cnbc.com archive, ~30 meetings. CRITICAL: these are 2-speaker (Munger + Buffett); attribute each atomic note's `mentor:` to the actual speaker per quote.
- **Buffett at University of Florida** (1998) — famous MBA Q&A; the "if I gave you the keys to Coca-Cola" framing
- **"The Superinvestors of Graham-and-Doddsville"** (1984 Columbia speech) — Buffett's defense of value investing as repeatable
- **"Buy American. I Am."** (Oct 2008 NYT op-ed) — Buffett buying in the crisis

### Tier S — YouTube playlists (added per plan Section 13.3)

8 Buffett-focused playlists curated by the user (B1-B8; note B1 & B3 share seed video; B5/B7/B8 likely same uploader channel — Layer-1 video-ID dedup will catch overlaps). Triple-validated dedup methodology in CLAUDE.md Section 8.

### Tier B — Interview / lecture long-form

- Becky Quick CNBC interviews (annual 2010-2024)
- Charlie Rose interviews (1992-2016)
- HBO documentary "Becoming Warren Buffett" (2017)
- University talks at Georgia, Kansas, Nebraska, Notre Dame, Columbia, etc.

### Tier A — Books (hand-extract, copyrighted)

- **The Snowball: Warren Buffett and the Business of Life** (Alice Schroeder) — authorized biography
- **Buffett: The Making of an American Capitalist** (Roger Lowenstein) — secondary biography
- **The Essays of Warren Buffett** (Lawrence Cunningham, ed.) — thematic compilation; HIGH dedup risk with Tier S letters, use as INDEX only

## Atomic notes by theme

Per-theme listings are **not maintained here** (they drift; Bases aggregates them live). Browse via:

- the Bases "By theme" view in `_system/vault.base`, or
- the theme MOCs directly: [[moats]] · [[circle-of-competence]] · [[intrinsic-value]] · [[owner-earnings]] · [[margin-of-safety]] · [[capital-allocation]] · [[temperament-and-patience]] · [[quality-vs-price]] (plus the rest of the canonical 11 in `_moc/themes/`).

## Raw sources captured

Not listed here (drifts). Browse via the Bases "Source notes (raw)" view, grouped by mentor and ordered by `published` — earliest Partnership letter to most recent letter/meeting.

## Berkshire meetings — joint-speaker handling

Annual meetings are multi-speaker (primarily Buffett + Munger, sometimes guest speakers). Capture pattern:

1. Raw note in `mentors/warren-buffett/raw/berkshire-meeting-<year>.md` OR a shared location if you create one
2. `mentor: joint` allowed at the raw level
3. Every atomic note distilled from the meeting MUST set `mentor:` to the actual speaker for that specific quote (Buffett or Munger). The atomic note's location follows the speaker — Buffett's quotes go in `mentors/warren-buffett/atomic/`, Munger's go in `mentors/charlie-munger/atomic/`.
4. The raw note can be cross-referenced from BOTH mentor indexes.

## Maintenance

| Trigger | Action |
|---|---|
| Milestone events (or quarterly) | Re-curate the STRUCTURE of this index by hand (sections, priority sources, pointers) |
| Always | NEVER hardcode note counts or per-note listings here — counts live in `_system/vault.base` |
| After ingesting a new shareholder letter | Nothing to update here — it appears in the Bases "Source notes (raw)" view automatically |
| Quarterly | Walk the Bases dashboard "By mentor" view; flag stale drafts |

## How to use this index when researching

1. Working on a stock thesis (a dossier in `research/dossiers/`)? Browse the theme MOCs or the Bases "By theme" view; follow wikilinks to atomic notes → raw sources. The Tier-S source list above points at the load-bearing letters and meetings.
2. Need Buffett's voice on a topic he avoided? See the [[warren-buffett|persona card]] abstention rule — no fabrication, paraphrase or refuse.
3. Want to compare Munger and Buffett on a theme? Open the corresponding theme MOC (e.g. [[moats]]); it aggregates atomic notes from both mentors.
