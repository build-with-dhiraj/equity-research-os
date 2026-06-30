---
note_type: schema
title: Vault Operating Manual
version: 1.0.0
created: 2026-06-09
mentors: [charlie-munger, warren-buffett]
status: evergreen
---

# Vault Operating Manual

This file is the load-bearing schema for the **Munger + Buffett Wisdom Vault**. It is read by humans, by AI agents, and is the contract any tool (current or future) must respect when writing notes here.

This vault was built on 9 June 2026 inheriting the v2 (Council of Mentors) architecture from `/Users/Dhiraj/dev/mentors/vault/`, with explicit fixes for 8 mistakes seen in that vault and in `/Users/Dhiraj/dev/connecting-dots/vault/`. See Section 7 for the mistake-fix log.

## 1. Purpose

Hold the wisdom, frameworks, mental models, and writings of Charlie Munger and Warren Buffett as a **citable knowledge base** that anchors every investment thesis in the parent workspace (`/Users/Dhiraj/dev/invest`).

Three core uses:

1. **Wisdom storage** — verbatim sources (letters, speeches, interview transcripts) in `mentors/<slug>/raw/`
2. **Distilled principles** — atomic, one-claim-per-note notes in `mentors/<slug>/atomic/`
3. **Position citation backbone** — every stock thesis in `positions/` cites the specific principles its conviction rests on

## 2. Folder Structure

```
vault/
├── CLAUDE.md                         (this file)
├── README.md                          (human navigation)
├── _system/
│   ├── vault.base                    (Obsidian Bases dashboard)
│   └── templates/
│       ├── atomic.md
│       ├── raw.md
│       └── position.md
├── mentors/
│   ├── charlie-munger/
│   │   ├── _index.md
│   │   ├── raw/                      (immutable sources)
│   │   └── atomic/                   (distilled principles)
│   └── warren-buffett/
│       ├── _index.md
│       ├── raw/
│       └── atomic/
├── personas/
│   ├── charlie-munger.md             (voice, frameworks, abstention rule)
│   └── warren-buffett.md
├── _moc/themes/                       (cross-mentor theme Maps of Content)
│   ├── moats.md
│   ├── circle-of-competence.md
│   ├── margin-of-safety.md
│   ├── capital-allocation.md
│   ├── mental-models.md
│   ├── temperament-and-patience.md
│   ├── owner-earnings.md
│   ├── lollapalooza-effects.md
│   ├── inversion.md
│   ├── quality-vs-price.md
│   └── intrinsic-value.md
└── positions/                         (your stock theses)
    └── README.md
```

## 3. Note Types (the `note_type` ontology)

The `note_type` frontmatter property is the load-bearing classifier. Every note has exactly one value from this fixed set:

| `note_type` | Lives in | Purpose | Average length |
|---|---|---|---|
| `schema` | `CLAUDE.md` only | This file. Rules for the vault. | 250-400 lines |
| `raw` | `mentors/<slug>/raw/` | Immutable source content. A shareholder letter, a speech, an interview transcript. Never edited after capture. | Variable (essays ~50-300 lines, full transcripts can be longer) |
| `atomic` | `mentors/<slug>/atomic/` | A single distilled principle. One claim, one note. The retrieval unit. | 15-30 lines |
| `persona` | `personas/` | A voice card per mentor — how they speak, what frameworks they reach for, what they refuse to discuss. | 150-200 lines |
| `moc` | `_moc/themes/` | A Map of Content for a cross-cutting theme (e.g. "moats"). Links to atomic notes from BOTH mentors. | 50-150 lines |
| `position` | `positions/` | A stock-thesis note that cites the principles your conviction rests on. The integration layer with the investing pipeline. | 30-60 lines |
| `index` | `mentors/<slug>/_index.md` | The mentor's table of contents. Human-curated, NOT auto-regenerated. | Grows over time |

**Hard rule:** every note MUST have `note_type` in frontmatter. No exceptions.

## 4. Frontmatter Specification

### 4.1 Common to all notes

```yaml
note_type: <one of the 7 values above>
status: draft | reviewed | evergreen
created: YYYY-MM-DD
```

`status` semantics:
- `draft` — captured but not yet vetted. Default state on creation.
- `reviewed` — read end-to-end at least once, factual claims verified against source.
- `evergreen` — cited from ≥3 positions OR ≥3 atomic notes link to it. Stable enough to depend on.

Transitions are EXPLICIT manual edits — never automatic.

### 4.2 By `note_type`

**`raw`** (source notes):
```yaml
note_type: raw
mentor: charlie-munger          # or warren-buffett, or "joint" for multi-speaker meetings
source_type: letter | book | speech | interview | podcast | meeting | article
title: "<verbatim source title>"
source_url: "https://..."        # canonical URL if web; null for owned books
published: YYYY-MM-DD             # source publication date
captured_at: YYYY-MM-DD           # when you added it to the vault
status: draft
content_hash: ""                  # sha256 of normalized body (filled by ingestion or left blank)
also_seen_in:                     # other places this content appears (after dedup detection)
  - "<url or note>"
```

**`atomic`** (distilled principle notes):
```yaml
note_type: atomic
mentor: charlie-munger            # the speaker — never "joint" at the atomic layer
kind: principle | mental-model | heuristic | opinion | prediction | technical
source_note: "[[raw-note-slug#^p-3]]"   # block-anchored back-reference (required)
themes:                                  # 1-5 theme wikilinks
  - "[[moats]]"
  - "[[circle-of-competence]]"
status: draft
merged_from: 1                           # if merged from N atomic-note candidates
```

**`persona`**:
```yaml
note_type: persona
mentor: charlie-munger
source_count: 0                          # raw notes for this mentor
atomic_count: 0
status: evergreen                        # persona cards are stable
```

**`moc`** (theme Maps of Content):
```yaml
note_type: moc
theme: moats
rubric_factor: F1                        # which stock-pick-ranker factor this theme anchors
status: draft
```

**`position`** (stock-thesis notes):
```yaml
note_type: position
ticker: TICKER
company: "Full Company Name"
sector: ""
date_opened: YYYY-MM-DD
avg_cost: 0.0
current_price: 0.0
master_score: 0                          # from extracted/_final_v2.json
cites_principles: []                     # array of "[[atomic-note]]" wikilinks
verdict: ""                              # the one-line thesis
status: draft
```

**`index`** (mentor TOC):
```yaml
note_type: index
mentor: charlie-munger
last_updated: YYYY-MM-DD
status: draft
```

## 5. Naming Conventions

### 5.1 Filenames

ALWAYS kebab-case slugs:
- Good: `psychology-of-human-misjudgment.md`, `1989-shareholder-letter.md`, `circle-of-competence.md`, `STLTECH.md` (tickers stay uppercase)
- Bad: `Psychology of Human Misjudgment.md` (spaces), `psychology_of_human_misjudgment.md` (underscores), `202405220801.md` (Zettelkasten IDs — we don't use them)

### 5.2 Wikilinks

Match the filename slug:
- `[[circle-of-competence]]` (not `[[Circle of Competence]]`)
- Use aliases for human-friendly forms: `[[circle-of-competence|circle of competence]]`

### 5.3 Block anchors

For citing back to raw sources from atomic notes:
- Essays / letters: `^p-<n>` per paragraph
- Videos / podcasts: `^ts-<seconds>` per timestamp marker

Example in atomic note frontmatter: `source_note: "[[1989-shareholder-letter#^p-12]]"`

## 6. Tag Policy (signals only, NEVER structure)

**Tags are signals, never structure.** Topical concepts go in `themes:` wikilinks, never `#topic/x`.

Allowed tag namespaces (sparingly):
- `#status/draft`, `#status/reviewed`, `#status/evergreen` — only if you want tag-based filtering alongside the `status:` property
- `#priority/high`, `#priority/low` — optional triage signal
- `#community/<auto-clustering-label>` — only if a future automated worker assigns these

Forbidden:
- `#topic/moats` — use `themes: ["[[moats]]"]` instead
- `#entity/buffett` — the mentor folder IS the entity scope
- `#concept/x` — use a wikilink to a theme MOC or atomic note

## 7. The 8 Mistake-Fixes (don't repeat these)

Lessons from `/Users/Dhiraj/dev/connecting-dots/vault/` and `/Users/Dhiraj/dev/mentors/vault/`:

1. **Stale `_index.md`** — In `/Users/Dhiraj/dev/mentors/`, Naval has 3,677 atomics but `_index.md` still says "Empty." Cause: `build_index` not re-run. **Fix here:** `_index.md` is hand-written and regenerated only on milestone events; a TODO list lives in `_system/` reminding us when it's stale.

2. **All notes stuck at `status: draft`** — In `/Users/Dhiraj/dev/mentors/`, zero notes ever transitioned to `reviewed` or `evergreen`. **Fix here:** the README documents the transition rules; the Bases dashboard has a "Drafts older than 30 days" view as a forcing function.

3. **Speaker misattribution** — Lenny podcast in `/Users/Dhiraj/dev/mentors/` cites "Karpathy" for 35k guest atomics. **Fix here:** Berkshire annual meetings are 2-speaker. Raw notes can have `mentor: joint`; but every ATOMIC note's `mentor:` field MUST identify the actual speaker for that specific quote.

4. **Tag explosion** — `/Users/Dhiraj/dev/connecting-dots/` ballooned `#entity/x` and `#topic/x` namespaces. **Fix here:** tag policy in Section 6 forbids topical tags; all topical structure lives in `themes:` wikilinks.

5. **Duplicate near-MOCs** — `investment-strategy` vs `investment-strategies` etc. in Connecting Dots. **Fix here:** the 11 theme MOC slugs are FIXED (see Section 9 of `_moc/themes/` listing); new themes require explicit consideration.

6. **Mixed casing in wikilinks** — `[[Charlie Munger]]` vs `[[charlie-munger]]` in Connecting Dots. **Fix here:** every wikilink is kebab-case slug. Human-friendly form lives in `aliases:` frontmatter only.

7. **High orphan rate (12% in Connecting Dots)** — notes with no inbound links. **Fix here:** the Bases dashboard has an "Orphans" view; weekly check before adding new content. Every atomic note MUST link to ≥1 theme MOC.

8. **Stale README with wrong counts** — Connecting Dots README claims 1,495 notes when actual is 12,207. **Fix here:** the README explicitly says counts are NOT maintained; live numbers come from the Bases dashboard.

## 8. Dedup Discipline (triple-validated)

Same content gets recycled across many places. The vault holds ONE canonical raw note per unique content; everything else becomes `also_seen_in:` cross-references.

Three independent validation layers + a bonus layer:

| Layer | Catches | Method |
|---|---|---|
| 1. URL / video-ID hash | Same video in multiple playlists; same URL re-pasted | Hash by canonical URL or YouTube 11-char ID; track in a future `data/url_registry.json` |
| 2. Content hash | Re-uploads, mirrors, re-airs | sha256 of normalized transcript (lowercase, collapse whitespace, strip punctuation, strip filler "uh"/"you know") in `content_hash` field |
| 3. Semantic similarity ≥ 0.92 cosine | Edited compilations, partial overlaps | LanceDB sidecar, fastembed BAAI/bge-small-en-v1.5 (when wired in) |
| 4. Sub-clip dedup (bonus) | 5-min clip of a meeting we have | Manual review; clip becomes a `child_of:` reference, not a new raw note |

A duplicate is declared confidently only when **≥2 layers agree**. Single-layer matches go to a `_system/dedup-review.md` queue (when populated).

## 9. Theme Vocabulary (the canonical 11 themes)

These slugs are FIXED. Don't invent variants. They are also the rubric-factor anchors for the `stock-pick-ranker` skill at `/Users/Dhiraj/.claude/skills/stock-pick-ranker/`.

| Theme | Rubric factor | What it anchors |
|---|---|---|
| `[[moats]]` | F1 Moat | Durable competitive advantage |
| `[[circle-of-competence]]` | F1 Moat | What you DON'T invest in |
| `[[margin-of-safety]]` | F2 Margin of Safety | Graham/Buffett valuation discipline |
| `[[capital-allocation]]` | F3 Capital Efficiency | How management deploys cash |
| `[[mental-models]]` | F7 Convergence | Munger's latticework |
| `[[temperament-and-patience]]` | F4 Antifragility | "The market transfers money from active to patient" |
| `[[owner-earnings]]` | F3 Capital Efficiency | Buffett's preferred metric vs reported earnings |
| `[[lollapalooza-effects]]` | F7 Convergence | Stacked tailwinds compound |
| `[[inversion]]` | F2 Margin of Safety | "Tell me where I'll die so I never go there" |
| `[[quality-vs-price]]` | F2 + F3 | Munger's evolution from Graham to Buffett |
| `[[intrinsic-value]]` | F2 Margin of Safety | The IV-vs-price gap is the only thing that matters |

## 10. Integration with the Investing Workspace

This vault is INSIDE `/Users/Dhiraj/dev/invest`, the active investing workspace. The integration is via the `positions/` folder:

```
positions/<TICKER>.md
  ↓ cites_principles: [[circle-of-competence]], [[moats]]
_moc/themes/<theme>.md
  ↓ aggregates atomic principles
mentors/<mentor>/atomic/<principle>.md
  ↓ source_note: [[raw-note#^p-N]]
mentors/<mentor>/raw/<source>.md
```

When you research a new stock (via `stock-pick-ranker`), the resulting position note pulls in:
- Live financials from `/Users/Dhiraj/dev/invest/extracted/enriched/batch_*.json`
- Pipeline rank from `/Users/Dhiraj/dev/invest/extracted/_final_v2.json`
- Valuation read from `/Users/Dhiraj/dev/invest/extracted/valuation/v2/*.json`
- Principles cited from THIS vault

The `cites_principles` array is the load-bearing field. A position note without it is incomplete.

## 11. Operating Rules for Future AI Agents

If you (a future Claude / GPT / agent) edit this vault, respect these rules:

1. **No fabricated quotes.** Every quote in an atomic note MUST trace to a real raw note with a real source URL. If you can't cite it, don't claim it.
2. **Speaker attribution at the atomic level.** Joint Berkshire meetings allow `mentor: joint` at the raw level, but every atomic note's `mentor:` is the actual speaker for that specific quote.
3. **Read this `CLAUDE.md` before writing.** The frontmatter schemas in Section 4 are non-negotiable.
4. **Maintain the theme vocabulary in Section 9.** No new themes without explicit human approval.
5. **No `status: evergreen` self-promotion.** Only humans transition a note's status. Default is `draft`.
6. **Tags are signals, not structure.** Section 6 is enforced.
7. **Dedup before creating.** Run the Section 8 triple-validation. If a duplicate is detected, add `also_seen_in:` to the canonical note instead of creating a new one.
8. **Position notes cite ≥1 principle.** Empty `cites_principles: []` flagged as incomplete by the Bases dashboard.

## 12. Ingestion and Apify Fallback Policy

Raw source ingestion uses Python scripts under `data/scripts/` with **Apify Store** actors as fallbacks. Registry: `data/config/apify-actor-registry.json`. Failure queue: `data/manifests/ingestion-failures.json`. Agent playbook: `data/docs/apify-mcp-playbook.md`.

| Task | Primary | Fallback chain |
|---|---|---|
| YouTube captions | `supreme_coder/youtube-transcript-scraper` | `starvibe/youtube-video-transcript` → `karamelo/youtube-transcripts` → `grizzlygriff/video-llm-analyzer` |
| Web HTML / speeches | urllib | `apify/rag-web-browser` → `apify/website-content-crawler` |
| PDF letters | `pdftotext` | `parseforge/pdf-to-json-parser` |
| CNBC meetings | `09_ingest_cnbc_meetings.py` | same web chain per URL |

**Rules:**

1. No source is skipped until its registry chain is exhausted.
2. Fallback raw notes MUST set `apify_actor` and `ingestion_path: fallback` in frontmatter.
3. Use MCP `search-actors` only for unmapped failures; add working actors to the registry.
4. Custom Apify actors only when the store has no fit after discovery.

Batch recovery: `python3 data/scripts/08_apify_fallback_router.py --youtube-recovery`

**Azure GPT-4.1** (unlimited budget for LLM tasks): `data/scripts/azure_llm.py` — distillation (`15_distill_atomics_azure.py`), CNBC transcript cleanup, partnership letter splitting. Secrets in `~/.cursor/local-secrets/azure-openai.env`.

## 13. Versioning

| Version | Date | Change |
|---|---|---|
| 1.0.0 | 2026-06-09 | Initial schema.
| 1.1.0 | 2026-06-09 | Apify fallback ingestion policy (Section 12). | Inherited v2 (Council of Mentors) architecture; 8 mistake-fixes applied. |
