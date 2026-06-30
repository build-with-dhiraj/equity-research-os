---
name: Apify MCP Fallback Layer (Expanded)
overview: "Unified Apify-first ingestion for the full Munger/Buffett vault corpus: expand YouTube + ~200–250 remaining raw sources, guarantee scrape success across all source types via actor registry + MCP fallback, then scale distillation (400 atomics), integration (positions), and QA/dedup."
todos:
  - id: actor-registry
    content: Create data/config/apify-actor-registry.json — universal task→actor chains for every source type
    status: pending
  - id: failure-queue
    content: Build ingestion-failures.json from all manifests (111 YouTube + web gaps + supplemental queue)
    status: pending
  - id: fallback-router
    content: Implement 08_apify_fallback_router.py (REST API chain walk, vault write, routing log)
    status: pending
  - id: supplemental-youtube
    content: Parse Buffett Munger YouTube Learning Resources.md → enumerate 4 new playlists + ~35 curated videos, dedup, gate, transcribe
    status: pending
  - id: youtube-recovery
    content: Quality-first recover 111 YouTube failures + ingest supplemental net-new via full Apify chain
    status: pending
  - id: web-corpus
    content: CNBC meetings, partnership letters, 6 Munger Tier-S, 5 Berkshire letters, Daily Journal, Tier-B — all with Apify fallbacks
    status: pending
  - id: schema-qa
    content: Normalize 573+ raw frontmatter, HTML entity cleanup, content_hash, dedup pass
    status: pending
  - id: atomic-scale
    content: Scale atomic distillation from 7 → ~400 principles; populate 11 theme MOCs
    status: pending
  - id: position-notes
    content: Wire positions/ to extracted holdings + cites_principles
    status: pending
  - id: mcp-playbook
    content: Write apify-mcp-playbook.md and update vault/CLAUDE.md with full routing policy
    status: pending
isProject: false
replaces: apify_mcp_fallback_layer_b72e4ceb.plan.md
---

# Full Corpus Ingestion + Apify-Guaranteed Scraping

## Two expanded goals

1. **Increase the ingestion corpus** — close the ~200–250 raw-source gap and ingest net-new YouTube from [`Buffett Munger YouTube Learning Resources.md`](/Users/Dhiraj/dev/invest/Buffett Munger YouTube Learning Resources.md).
2. **Leverage Apify so ingestion succeeds for all source types** — every scrape path (YouTube, web HTML, PDF, CNBC, archive sites, long-form meetings) has a primary method plus a documented Apify actor fallback chain; MCP for discovery/recovery, Python REST API for batch.

Validated bulk actor: **`supreme_coder/youtube-transcript-scraper`**. Apify MCP OAuth configured (`user-apify`). **Budget:** quality-first for failed YouTube (full chain including `grizzlygriff/video-llm-analyzer`).

When any step fails, escalate through [Apify Store](https://apify.com/store) actors first, [Apify MCP connectors](https://apify.com/store/collections/mcp-connectors) in Cursor for interactive recovery, and [custom Actor development](https://console.apify.com/actors/development) only if the store has no fit after MCP discovery.

---

## Corpus gap summary

### Done (baseline)

| Layer | In vault |
|---|---:|
| YouTube raw (transcribed) | 528 |
| Berkshire letters | 43 |
| Munger Tier-S speeches | 2 |
| Atomic principles | 7 |
| Position notes | 0 |

### Remaining raw sources (~200–250 + supplemental YouTube)

| Source bucket | Planned | In vault | Remaining | Apify strategy |
|---|---:|---:|---:|---|
| YouTube (gated, failed) | 640 | 529 OK | **111** | Alt URL → caption alts → `video-llm-analyzer` |
| YouTube (gated out) | 1,187 unique | 640 gated | **547** | Keep <5 min gate; optional `tier_s_override` for curated long-form |
| **Supplemental curated YouTube** | ~35 videos + 4 playlists | partial overlap | **net-new TBD** | Parse resources MD → enumerate → dedup → same pipeline |
| Berkshire letters | 48 | 43 | **5** (1998–2002) | `rag-web-browser` / Wayback / csinvesting crawl |
| Partnership letters | ~30 | 0 | **~30** | `website-content-crawler` on csinvesting.org |
| CNBC Berkshire meetings | ~30 | 0 | **~30** | `website-content-crawler` on buffett.cnbc.com |
| Munger Tier-S speeches | 8 | 2 | **6** | `website-content-crawler` + `rag-web-browser` |
| Daily Journal meetings | ~10 | 0 dedicated | **~10** | YouTube transcript + STT fallback |
| Buffett Tier-S one-offs | 3 | partial | **~3** | Web crawl (Graham-Doddsville, NYT 2008, UF 1998) |
| Tier B interviews/docs | ~30–40 | partial | **~20–30** | Per-URL `rag-web-browser` |
| Books (copyrighted) | 6 | 0 | **6** | Manual hand-extract only — no Apify |

### Remaining processing layers

| Layer | Planned | Done | Remaining |
|---|---:|---:|---:|
| Atomic principles | 200–400 | 7 | **~393** |
| Theme MOCs | 11 × 5–10 links | stubs | **~55–110 links** |
| Position notes | per holding | 0 | **100%** |
| Mentor index curation | load-bearing TOCs | stubs | manual pass |
| Layer 2–4 dedup | hash + semantic | not run | full pass |
| Schema normalization | all raw notes | partial | `source_url`, `content_hash`, `captured_at` |

```mermaid
flowchart TB
  subgraph corpus [CorpusExpansion]
    Y1[Existing 21 playlists] --> Y2[Supplemental MD parse]
    Y2 --> Y3[Dedup vs 1187 manifest]
    Y3 --> Y4[Gate + transcribe]
    W1[CNBC + Partnership + Speeches] --> W2[Web ingest scripts]
  end
  subgraph apify [ApifyGuaranteedIngestion]
    P[Primary: urllib / supreme_coder / pdftotext]
    P -->|fail| R[Actor registry chain]
    R --> API[Python REST batch]
    R --> MCP[MCP interactive recovery]
    API --> V[Vault raw note]
    MCP --> V
  end
  subgraph distill [ProcessingLayers]
    V --> A[Atomic distillation ~400]
    A --> M[Theme MOC wiring]
    M --> POS[Position notes]
    V --> D[Dedup + schema QA]
  end
```

---

## Supplemental YouTube from Learning Resources

Source: [`Buffett Munger YouTube Learning Resources.md`](/Users/Dhiraj/dev/invest/Buffett Munger YouTube Learning Resources.md)

### New playlists to enumerate (not in `01_enumerate_playlists.py`)

| Playlist ID | Label | Notes |
|---|---|---|
| `PLVRxlfiOTfViseb4zKMs0DJD_MT97lv4s` | Vanderbilt portfolio lectures | `music.youtube.com` — normalize to standard playlist ID |
| `PLf0o4wbW8SXr4Tb_yZmdi4X903CaYP6SK` | C-SPAN Howard Buffett archive | music.youtube.com |
| `PLdkbf3PLYAkax_tiZXIaET9DXYpyICGXP` | Tapio Hellman Archive | www.youtube.com |
| `PLVbP054jv0KpBpq4wW-hdTKKUSMXk6kvt` | CNBC Media Broadcasts | may overlap existing B playlists |

### Curated individual videos (~35 unique IDs)

**Munger lectures:** `4ICaAKuAudQ`, `NkLHxMWAZgQ`, `u81l7rM2yl8`, `dEgInpXxxHI`, `KzD0Nd1KIyY`, `OIXJ9-7W6II`, `Pph3Bg8Pihg`, `K6RS_PqudxU`, `ZFZXrllDOfY`, `hbQTcaFw0Xs`, `amSfTR6jNn0`, `u4l1eghEpkc`, `b6ZJnk2i2lM`, `FlWL1Qz23co`, `ywyQ_eNNCJU`

**Buffett lectures:** `6qJlYnUGc5E`, `rEZukMdkQiA`, `g10WqyALNw0`, `n9W0BfU_woY`

**Shareholder proceedings:** `o3N-gC0Y7oc` (1994 BRK), `X1Oi3esiry8`, `HS8neXkNnhw`, `Pp4CvjNw-9Y`, `8RxLj9OVqLo` (DJ 2019–2022), `kfzp_IgA6YQ`, `ICM18VPRBaI` (BRK 2023–2026), `LjC1ndWDv9I`

### Implementation: `11_ingest_supplemental_youtube.py`

1. Parse URLs/playlists from MD (regex; strip `\_` escapes)
2. Write `data/manifests/youtube-supplemental-curated.json` with `tier: supplemental_curated`, `source_doc`, `pedagogical_context`
3. Dedup against `youtube-playlists-enumerated.json` and `transcription-progress.json`
4. Metadata gate — **override:** curated shareholder meetings and Tier-S lectures pass even if borderline duration
5. Transcribe via `03`; failures → `08` fallback router
6. Vault tags: `corpus_tier: supplemental`, `canonical_source: true` for full DJ meetings

---

## Universal Apify coverage (all source types)

### Actor registry matrix

| `source_type` | Primary (local) | Apify chain (on any failure) |
|---|---|---|
| `youtube_caption` | `supreme_coder/youtube-transcript-scraper` | `starvibe/youtube-video-transcript` → `karamelo/youtube-transcripts` |
| `youtube_stt` | — | `grizzlygriff/video-llm-analyzer` (`skipDestination: true`) |
| `youtube_alt_url` | YouTube API search | caption chain on resolved URL |
| `youtube_playlist` | YouTube Data API | caption chain per video |
| `web_html` | urllib + parse | `apify/rag-web-browser` → `apify/website-content-crawler` → `6sigmag/deep-website-content-crawler` |
| `web_pdf` | `pdftotext` | `parseforge/pdf-to-json-parser` (last resort) |
| `cnbc_transcript` | direct fetch | `website-content-crawler` → `rag-web-browser` per year |
| `csinvesting_archive` | crawler seeds | `website-content-crawler` → `deep-website-content-crawler` |
| `fs_blog_speech` | urllib | `rag-web-browser` → `website-content-crawler` |
| `nyt_oped` | `rag-web-browser` | `website-content-crawler` with proxy |
| `daily_journal_youtube` | caption scraper | STT fallback |
| `tier_b_interview` | per-URL | `rag-web-browser` |
| `books_copyrighted` | **manual only** | no Apify |

**Policy:** No source marked `skipped` until its full chain is exhausted. Unmapped failures → MCP `search-actors` → trial → registry update. Custom actors only when store misses after 2+ discovery passes.

### Infrastructure (unchanged core + extensions)

- `data/manifests/ingestion-failures.json` — unified queue
- `data/scripts/08_apify_fallback_router.py` — batch walker (REST API)
- `data/manifests/ingestion-routing.json` — audit log (actor, run_id, cost)
- `data/docs/apify-mcp-playbook.md` — MCP tool sequence for agents

---

## Execution phases (priority order)

### Phase A — Foundation

Registry, failure queue, `vault/CLAUDE.md` ingestion section, optional `.cursor/mcp.json`

### Phase B — Supplemental YouTube expansion

`11_ingest_supplemental_youtube.py` — 4 playlists + ~35 curated videos, dedup, gate, transcribe

### Phase C — Recover 111 failed YouTube (quality-first)

1. CNBC / alt URL (`05_retry_failed_youtube.py`)
2. Caption alternates
3. `video-llm-analyzer` on all remaining
4. `--write-vault`; `unrecoverable` only after full chain

### Phase D — High-signal non-YouTube raw corpus

| Priority | Source | Script | Count |
|---|---|---|---|
| 1 | CNBC Berkshire meetings | `09_ingest_cnbc_meetings.py` | ~30 |
| 2 | Munger Tier-S speeches | extend `07` | 6 |
| 3 | Partnership letters | `10_ingest_partnership_letters.py` | ~30 |
| 4 | Berkshire letters 1998–2002 | extend `04` | 5 |
| 5 | Daily Journal canonical | `11` + tags | ~10 |
| 6 | Buffett Tier-S one-offs | `12_ingest_tier_s_oneoffs.py` | 3 |
| 7 | Tier B interviews | `13_ingest_tier_b.py` | ~20–30 |

All scripts: `enqueue_failure()` → `08`; Apify chain per `source_type`.

### Phase E — Schema QA

`14_normalize_raw_schema.py` — frontmatter, HTML entities, `content_hash`, speaker attribution prep

### Phase F — Distillation + integration

- `15_distill_atomics_batch.py` → ~400 atomics
- Populate 11 theme MOCs
- Curate mentor indexes
- Wire `vault/positions/` to `extracted/_final_v2.json`

### Phase G — Dedup + books

Content-hash + semantic dedup → `vault/_system/dedup-review/`; 6 books manual track

---

## Files to create or modify

| File | Action |
|---|---|
| `data/config/apify-actor-registry.json` | Create |
| `data/manifests/ingestion-failures.json` | Create |
| `data/manifests/youtube-supplemental-curated.json` | Create |
| `data/manifests/ingestion-routing.json` | Create |
| `data/scripts/08_apify_fallback_router.py` | Create |
| `data/scripts/11_ingest_supplemental_youtube.py` | Create |
| `data/scripts/05_retry_failed_youtube.py` | Extend |
| `data/scripts/04_ingest_berkshire_letters.py` | Extend |
| `data/scripts/07_ingest_munger_speeches.py` | Extend |
| `data/scripts/09_ingest_cnbc_meetings.py` | Create |
| `data/scripts/10_ingest_partnership_letters.py` | Create |
| `data/scripts/12_ingest_tier_s_oneoffs.py` | Create |
| `data/scripts/13_ingest_tier_b.py` | Create |
| `data/scripts/14_normalize_raw_schema.py` | Create |
| `data/scripts/15_distill_atomics_batch.py` | Create |
| `data/docs/apify-mcp-playbook.md` | Create |
| `vault/CLAUDE.md` | Update |

---

## Success criteria

**Corpus:** supplemental MD ingested; ~200–250 raw sources attempted; archive → ~800–900 unique sources

**Apify:** every `source_type` has chain; 111 failures + supplemental failures fully processed; routing audit log complete

**Processing:** ~400 atomics; MOCs populated; positions wired; schema normalized; dedup run

**Agent:** MCP playbook enables recovery without guessing actors

---

## Target end state

```
PLANNED CORPUS (full vision)
├── Raw archive:        ~800–900 unique primary sources
│   ├── Current:        573 raw notes
│   └── This plan:      +supplemental YouTube, +111 recoveries, +~150 web sources
├── Distilled layer:    ~400 atomic principles (from 7 today)
├── Integration:        position notes + theme MOC wiring
└── QA:                 schema normalization, dedup, mentor index curation
```

**Bottom line:** Extends the original Apify fallback layer into a **full-corpus program** — supplemental YouTube and CNBC/Munger/Partnership high-signal sources first, Apify guaranteeing success across every automatable source type, then distillation and position integration delivering citation value.
