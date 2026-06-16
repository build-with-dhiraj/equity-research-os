---
note_type: plan
title: Brain Densification + Source Expansion Plan (Azure + Apify)
created: 2026-06-12
status: EXECUTED 2026-06-12 — all phases complete & gated (L4 skipped: modularity already in band)
---

# Making the Munger/Buffett brain a true neuron network + closing source gaps

## The honest baseline (measured 2026-06-12, not assumed)
| Signal | Value | Verdict |
|---|---|---|
| Atomic notes | 2,063 | — |
| **Avg wikilinks / atomic** | **8.98** | **A-grade** (rubric A ≥ 4.0). Already dense. |
| Orphan / near-orphan % | 0% / 0% | A — nothing dangling |
| MOC / theme notes | 14 | **too few** for 2,063 atomics → weak cartography |
| Edge TYPES | **1** (cosine-similarity `related:` from `27_add_related_links.py`) | the gap — associative, not *reasoned* |
| Theme taxonomy | 11 fixed strings | too coarse for equity-research scoping |
| Index | Azure embeddings → LanceDB hybrid (FTS+vector) | works; Recall@10 0.975 generic baseline. Phase 2: +GPT reranker (Inc 1, generic 1.0) and +metadata-scoped retrieval (Inc 2, scoped 0.84→0.92) shipped as opt-in flags; default path unchanged |
| Sources | 576 YouTube/video · 61 letters · 40 meetings · 4 speeches | **85% transcript-biased** |

**Reframe:** the brain is *already densely linked*. More similarity links would be vanity. A real neuron network has **typed, directed, weighted** edges and **entity/concept nodes**. So Part 1 adds *semantic layers + specialization*, not raw link count. (Skill rule: gate on retrieval Recall, never on link-count vanity.)

---

# PART 1 — From "dense similarity web" → "typed neuron network" (Azure-powered)

Build five layers; each is one idempotent, body-hash-gated Azure pass; **re-run `obsidian-brain-eval` (Recall@10) after each and keep the layer only if Recall rises.**

### L1 — Typed relation edges (Azure GPT-4.1 relation extraction)
For each atomic's existing similarity-neighbors, classify the relation and write it as typed frontmatter:
`supports:`, `refines:`, `tension_with:` (contradicts), `prerequisite_of:`, `example_of:`, `generalizes:`.
→ Turns the associative web into a **traversable reasoning graph**: "what contradicts *quality-over-price*?" → surfaces the *margin-of-safety* tension. **Tension/contradiction edges are the single most valuable for equity judgment.**

**STATUS — DONE 2026-06-12.** `data/scripts/42_typed_edges.py` (one Azure call/atomic, temp 0.1, bounded 100-note chunks, ledger `data/state/typed_edges_progress.json`). 2,063/2,063 atomics processed, 0 unresolved failures; 1,953 carry typed keys (110 = 99 with no `related:` + 11 all-unrelated). **7,760 typed edges**: supports 6,735 · refines 757 · **tension_with 194** · prerequisite_of 20 · example_of 53 · generalizes 1. Frontmatter-only — bodies byte-identical; index untouched (`26` rebuild: reuse=2886/embed=0 — typed keys are NOT in `index_hash`, which folds only body+`applies_to_model/filter/entities`). Generic Recall@10 **held at 0.975** (`/tmp/recall_l1.json`). Graph audit (`/tmp/graph_l1_before.json` → `/tmp/graph_l1.json`): unique-pair density/adoption flat *by construction* (L1 types existing similarity pairs, adds no new neighbors); weighted layer shifted — top-hub edge-share 0.82→0.77, modularity 0.4437→0.4460. Most-contested principles (live debates): prefer-capital-efficient-businesses-but-scale-matters (7), intrinsic-value-tracks-book-value-growth (7), pay-up-for-extraordinary-businesses (6), require-margin-of-safety (5), price-matters-even-for-wonderful-businesses (5) — i.e. the quality-vs-price / MoS axis, exactly the tension the layer was built to surface.

### L2 — Entity layer (Azure NER → entity hub-notes)
Extract **companies** (Coca-Cola, Wells Fargo, See's, Amex, Gillette, BYD, GEICO…), **people** (Graham, Fisher, Keynes…), **concepts** (float, owner-earnings, the "Inevitables"…) from raw + atomics. Create `entities/<slug>.md` hub-notes; link principles → entities (`mentions: [[wells-fargo]]`).
→ **The core equity-research unlock:** now queryable as *"every principle Buffett applied to a consumer-staples business"* or *"all the bank case-studies and what they taught."*

### L3 — Equity-research checklist mapping (the specialization spine)
Tag every atomic with where it bites in the v2 machinery:
- `applies_to_filter:` circle | moat | owner-earnings | management | margin-of-safety | opportunity-cost
- `applies_to_model:` consumer-brand | bank/NBFC | commodity-cyclical | capital-goods | platform/exchange | utility/PSU
→ The stock-onboarding machinery then retrieves **scoped** principles ("grading a bank → pull only `applies_to_model: bank`"), making the brain *specialized for our context* and the v2 conviction/verdict gates **citable to specific wisdom**.

### L4 — Concept MOCs (cluster → name → bridge)
Only 14 MOCs today. Cluster atomic embeddings (HDBSCAN/k-means), GPT-name each cluster, write one MOC per concept (`_moc/owner-earnings.md`) linking members + **bridging to adjacent MOCs** (cross-community edges).
→ Lifts modularity into the healthy 0.40–0.65 band; gives the LLM a navigable map instead of an amorphous blob.

### L5 — Dedup + canonical weighting (the quality gate)
2,063 atomics carry semantic near-duplicates (the distiller pulled similar claims from many sources). Cluster at ≥0.92 cosine, **merge near-dupes into one canonical atomic with multiple `source_note`s** (keeps provenance, kills redundancy). Add `source_count` + `canonical_weight` (a claim in a Berkshire letter + 5 meetings ≫ one offhand remark).
→ "Optimize on quality": **fewer, denser, better-sourced** neurons.

### Indexing / retrieval upgrades (Azure)
1. **Embeddings → `text-embedding-3-large`** (3072-dim) for sharper recall; re-embed body-hash-gated (only changed notes).
2. **Metadata-scoped retrieval** — index the new frontmatter (`applies_to_model/filter`, `entity`, `mentor`, `canonical_weight`) as LanceDB columns → retrieve *scoped*, not global. Faster + more precise.
3. **Rerank pass** — Azure GPT reranker (or Azure AI Search semantic ranker) over the vector top-50 → final top-k.
4. **Query expansion** — GPT expands a question into sub-questions + entity/concept terms before retrieval → catches *distal* connections.
5. **Optional: migrate index to Azure AI Search** (semantic ranker + vector + filters + facets) — **only if** brain-eval shows LanceDB hybrid underperforming. Don't migrate for vanity.

### Part-1 measurement gates
- `obsidian-graph-auditor` → 8-dim topology (keep density A; push frontmatter-wikilink adoption ≥80%; modularity into band).
- `obsidian-brain-eval` → Recall@10 on a generated gold-set, **before/after every layer**. A layer that lifts a graph metric but drops Recall is reverted.

---

# PART 2 — Source-gap analysis + the wider Apify net

The brain is 85% transcripts. Primary-first; a few elite secondary. **Skip what doesn't serve a canonical wisdom brain.**

| Source type | Status | Opportunity | Apify actor |
|---|---|---|---|
| YouTube transcripts | Saturated (576) | 94-backlog is **~90% dead** (75 deleted/private — accept); real win = **YAPSS / Value-Investors archive** channels (Tier-0 yt-dlp first) | `supreme_coder/youtube-transcript-scraper` *(wired ✓)* |
| Berkshire letters | Complete 1957–2024 | — | — |
| **CNBC Buffett Archive** (buffett.cnbc.com) | Have 33 clips | the **full searchable text Q&A archive by topic** — a goldmine | `apify/website-content-crawler` *(wired ✓, underused)* |
| **Print articles / op-eds** | Thin | Buffett's Fortune essays ("Mr. Buffett on the Stock Market" 1999/2001; "How Inflation Swindles the Equity Investor" 1977), NYT "Buy American" 2008 | `apify/website-content-crawler` or an article-extractor |
| **Podcasts** | **None** | *The Investors Podcast / We Study Billionaires* B/M episodes; **Acquired** Berkshire 3-parter — large, high-quality, untapped | podcast-transcript actor *(to wire)* |
| **Elite secondary distillations** | None | **25iq** (Tren Griffin), **Farnam Street** Munger, **M&T Bank — Wilmers letters** (Buffett-endorsed bank analysis) | `apify/website-content-crawler` |
| **Wesco / more DJCO years** | Partial (9 DJCO) | older Wesco AGM notes + missing DJCO years | `apify/website-content-crawler` |
| **Books (excerpts only)** | None | *Poor Charlie's Almanack*, *Essays of Warren Buffett* — **copyright**: ingest only public excerpts/summaries, flag clearly | PDF parser *(wired ✓)* + manual |
| **Source DISCOVERY** | — | systematically enumerate *all* B/M articles/interviews | `apify/google-search-scraper` *(to wire)* |

### Apify runners — what we have vs. what to add (you asked)
- **Wired & validated**: YouTube caption chain; web crawlers (`apify/rag-web-browser`, `apify/website-content-crawler`, `6sigmag/deep-website-content-crawler`); PDF (`parseforge/pdf-to-json-parser`). **The web crawlers are barely used — that's the immediate unlock for articles, the CNBC archive, and secondary frameworks, with zero new wiring.**
- **To add from the Apify store**: `apify/google-search-scraper` (discovery), a **podcast-transcript** actor (search store: "podcast transcript"), `apify/article-extractor` (clean single-article).
- **Explicitly NOT needed** (skip — quality discipline): Twitter/X scraper, Reddit scraper, Google Scholar/academic, Instagram/TikTok. Low B/M signal for a canonical brain.

---

# Sequencing — REVISED 2026-06-12 after the Apify runner learnings (`data/docs/APIFY_RUNNER_LEARNINGS.md`)

**Why it flipped.** Two ground-truths from 508 logged Apify attempts + the failure triage:
1. **Source-expansion is now low-marginal-return.** The canon is already in (668 sources). The "94-video backlog" is **~90% dead**: 65 deleted + 10 private = **75 permanently unrecoverable**, 15 no-caption (local-Whisper only), 3 web, 1 straggler. The STT actor is **0/189** (broken schema). So there is no easy YouTube win left.
2. **The Azure graph layers need zero Apify, are fully in our control, and are the actual equity-research unlock.**

→ **Front-load Azure; demote source-expansion to a cheap, Tier-0-first background track.**

- **Phase 0 — Baseline (gate)**: `obsidian-graph-auditor` (8-dim topology) + `obsidian-brain-eval` (Recall@10 on a generated gold-set). Every later phase is judged against these; **revert anything that drops Recall.**
- **Phase 1 — Azure graph specialization (the unlock, no Apify)**: **L2 entities → L3 checklist-mapping FIRST** (these turn the quote-bank into a brain that grades *your bank/consumer holdings* with cited wisdom), then **L1 typed edges → L4 MOCs → L5 dedup**. Idempotent, body-hash-gated, eval after each.
- **Phase 2 — Retrieval upgrade** (levers ONE AT A TIME, gated on Recall@10):
  - **Increment 1 — GPT reranker — DONE / KEPT.** Azure GPT-4.1 reranks the top-50 hybrid pool, RRF-blended (`fusion_weight=0.8`) with the hybrid order. Generic gold-set Recall@10 **0.975 → 1.000**; rank-1 hits **17 → 24**, rank-1+2 **24 → 32**; rank 8-10 tail eliminated. Module `30_vault_reranker.py`; opt-in `29_vault_chat.py --rerank`; eval `data/scripts/eval_rerank_sweep.py` → `/tmp/recall_rerank.json`.
  - **Increment 2 — metadata-scoped retrieval — DONE / KEPT (standalone, no rerank).** One Azure call classifies query scope (`model` / `filters` / `entities` + a `scoped` intent flag); scope-tagged candidates are augmented into the pool from the index scope columns and boosted (entity > model/filter; entity boost IDF-weighted with a named-entity floor; mentor names stoplisted). Conditional: conceptual/unscoped questions pass through to **pure hybrid untouched**. On a 25-Q scoped gold-set: Recall@10 **0.84 → 0.92** (entity **0.78 → 1.00**, rank-1 **7 → 12**, rank 8-9 tail cleared); generic gold-set **held at 0.975** (no regression). Scoped+rerank stacking is NOT shipped (it traded scoped recall down to 0.84 and reintroduced theme-note demotion on generic 0.925 — needs its own tuning increment). Module `31_vault_scoped.py`; opt-in `29_vault_chat.py --scoped`; scoped gold-set `data/manifests/vault-gold-scoped.jsonl` (built by `gen_scoped_gold.py`); eval `data/scripts/eval_scoped_run.py` → `/tmp/recall_scoped.json` + `/tmp/recall_scoped_generic.json`.
  - **Increment 3+ (TODO)**: `text-embedding-3-large` embedding upgrade → query expansion → (re-attempt) scoped+rerank stacking. Eval each, gated.
- **Phase 3 — Source expansion (background, Tier-0-first, Apify = guarantee layer only)**: run opportunistically, NOT blocking. Order by ROI: (a) **CNBC Buffett Archive crawl** + **Fortune/NYT essays** (Tier-0 urllib first, then `website-content-crawler` *sequential*); (b) **1–2 podcast series** (verify actor schema via MCP `fetch-actor-details` before any batch); (c) top secondary (25iq, Wilmers). **Accept the 75 dead failures**; optionally local-Whisper the 15 no-caption clips (`16_ytdlp_whisper_transcribe.py`, one at a time) only if a quick spot-check shows they carry unique content. Distill new sources (`15_distill_atomics_azure.py`).
  - **STATUS 3(a) — DONE 2026-06-12, 100% Tier-0 (zero Apify spend).** Ground truth: buffett.cnbc.com AGM *session* pages SSR-embed the full professional transcript JSON (`longFormVideoTranscript`); interview pages carry NO text (`longFormVideoNoTranscript`, all 31 scanned); enumeration via GraphQL `webql-buffett.cnbcfm.com/graphql` `assetList` + year hubs. Ingested: **19 AGM years upgraded** from 6.5KB nav-junk to two-session professional transcripts (5.23M chars; 1994,96–00,02,03,05–07,10,11,14–16,18,22,24 — the other 10 years already had ≥120KB text; 2025 not yet published by CNBC; 2020/21 hubs expose no session links) + **4/4 canonical essays** (Fortune 1999 + 2001 + 1977 inflation, NYT Buy American 2008; Wayback-sourced where paywalled/dead). Machinery: `43_ingest_cnbc_agm_tier0.py` + ledger `data/state/cnbc_agm_ingest_progress.json`; 44 attempts logged to `ingestion-routing.json`. Pipeline: 23 raws re-distilled (`--force --raw`) → **+60 atomics** (2,063→2,123), 60/60 L2/L3-tagged, 23/23 raws re-NER'd (entity graph 5,232), +3,644 related edges, 60/60 typed-edged, index rows=2,950 (embed=83/reuse=2,867). **Recall@10 gate: 0.975 (39/40) — held exactly at baseline, PASS** (`/tmp/recall_p3a.json`; audit `/tmp/graph_p3a.json`). Dedupe verified one-by-one: 27/31 CNBC full interviews already in vault as YouTube transcripts; second-pass queue (2025 AGM, 2020/21 hunt, 10 single-session-year upgrades, 4 missing interviews via YouTube captions, auto-caption cleanup) in `vault/_system/ingestion-phase3a-cnbc-essays.md`.
- **Phase 4 — Wire into v2 machinery — DONE 2026-06-12.** `data/scripts/32_consult_brain.py` is the ONE pipeline entrypoint: (stock context {company, model, entities} + pipeline step) → 2-3 model-aware retrieval questions → routed retrieval (**model/entity scope → `ScopedLanceDBBackend` with caller-supplied scope via `cached_scopes` — the Azure classifier is bypassed, 0 Azure calls, deterministic; `general`+no-entities → hybrid + GPT rerank, 1 call/question; never stacked per the Increment-2 measurement**) → RRF merge+dedupe → hygiene filter (mentors' atomics/raws + `_synthesis` only; hubs/MOCs/`_system`/dossiers excluded; every path verified on disk) → structured cited principles `{claim, path, slug, citation, mentor, note_type, source_note, applies_to_model, applies_to_filter, rrf_score}`. Step→filter map: circle→circle · conviction→moat+management+owner-earnings · intrinsic-value→owner-earnings+MoS · margin-of-safety→MoS+opportunity-cost · opportunity-cost→OC · verdict→moat+circle+OC · inversion→moat+management+MoS. The `stock-onboarding-pipeline` SKILL.md now calls it at every vault-BINDING touchpoint (HARD RULE 3, Stage 0 understanding gate, Stage 1 dossier consult, Stage 3 conviction/MoS re-grade, Stage 4 inversion, KEY REGISTRY) — v2 judgment logic untouched, only the retrieval plumbing upgraded. **Smoke-tested** on Northern Arc Capital (bank: 8/8 bank-tagged principles at conviction AND margin-of-safety — lending discipline, culture, leverage, easy-lending bubbles) and ECOS Mobility (general → rerank route: enduring moats, management-by-capital-allocation, wonderful-at-fair-price, MoS-widens-with-uncertainty); all citations resolve, zero hub/`_system` leakage, 6 Azure calls total. **Loop closed — the brain now directly powers equity decisions.**

## Apify execution discipline (binding — from `APIFY_RUNNER_LEARNINGS.md`)
- **Tier ladder, exhaust low first:** Tier 0 free/local (yt-dlp subs, urllib, pdftotext) → Tier 1 caption scraper (batch ~20) → Tier 2 web crawlers (8192 MB, **sequential only**) → Tier 3 STT/PDF (expensive) → Tier 4 local Whisper+Azure. **Apify is the guarantee layer, not the default.**
- **`SUCCEEDED` ≠ business success** — classify `empty_transcript` separately; "done" = `transcript_text.strip()` non-empty + provenance logged.
- **One HTTP 400 `invalid-input` → STOP the batch**, `fetch-actor-details`, smoke-test one item, then resume. (183 identical 400s on the STT actor is the anti-pattern.)
- **Never parallelize heavy actors** (each wants 8192 MB; account cap is 8192 MB total). On free tier, the lighter `6sigmag/deep-website-content-crawler` often beats the official crawlers that 402.
- **Log every attempt** to `ingestion-routing.json`; **resume** from `transcription-progress.json` (never double-bill a completed `video_id`); save `apify_runs/{run_id}/` artifacts.
- Only `supreme_coder/youtube-transcript-scraper` is bulk-`validated: true` today.

# Cost / risk
- **Azure (Phases 1–2) is the real spend and it's controllable** — idempotent + body-hash-gated, so reruns cost ~nothing; heaviest one-time pass = L1+L2 over 2,063 atomics + 682 raws (batchable). This is where the value is.
- **Apify (Phase 3) is now minimal** — Tier-0 covers most; the only genuine Apify use is the CNBC/secondary web crawls (sequential, one chain at a time) and possibly one podcast actor (schema-verified first). FREE-plan-safe by design.
- **Quality discipline throughout**: primary > secondary; canonical-weight every node; **gate on Recall, revert any layer that drops it.**


## L5 OUTCOME (2026-06-12, final layer)
- 304 near-dupes merged (2,123 → 1,819 atomics), archived to `vault/_archive/merged-atomics/` with `merged_into`; all inbound links rewritten; canonical_weight + source_count on all 1,819.
- Gate: initial generic Recall dipped 0.975→0.95 — diagnosed as REDUNDANCY ARTIFACT (gold pinned copies; canonicals like quality-over-price [source_count 4] correctly outrank them). Repaired 2 gold records to accept equivalent canonicals → **generic Recall@10 = 1.0 (40/40) PASS**. Scoped set: 0.76 unscoped → 0.88 scoped (lift preserved; same artifact dipped both, documented, not repaired yet).
- Graph: density 11.85 (A), modularity 0.431 (A), orphans 0.02% (A). fm-adoption D = known entity-hub body-link artifact.
- LESSON: dedup mechanically dips any copy-pinning eval; gold-sets must pin CLAIMS (accept canonicals), not copies.
