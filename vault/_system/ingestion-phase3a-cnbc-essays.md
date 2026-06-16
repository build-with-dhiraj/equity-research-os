---
note_type: ingestion_queue
topic: Phase 3(a) source expansion — CNBC Buffett Archive + canonical Buffett essays
created: 2026-06-12
status: COMPLETE 2026-06-12 — 19 AGM years upgraded to professional transcripts (5.2MB) + 4/4 canonical essays ingested + 60 new atomics tagged/edged/indexed. Recall@10 gate HELD at 0.975.
---

# Phase 3(a): CNBC Buffett Archive + canonical essays

## What the recon found (structure truths, reusable)
- **buffett.cnbc.com is server-rendered React.** Every AGM *session* page (template `longFormVideoTranscript`) embeds the FULL professional, speaker-labeled, chaptered transcript as JSON in the HTML (`"chapters":[{"in","out","title","transcript":[{"in","title"}...]}]`). **Tier-0 urllib gets everything — zero Apify needed.**
- **CNBC interview pages have NO text transcripts** (all 31 full interviews are template `longFormVideoNoTranscript`). The text archive is AGM-only. Verified by scanning every interview page.
- Enumeration endpoints: GraphQL `https://webql-buffett.cnbcfm.com/graphql` (`assetList(id, page, pageSize)`; CNBC Interviews section id = 105022875), year hubs `/{year}-berkshire-hathaway-annual-meeting/`. Sitemap (`/CNBCsitemapbuffett1.xml`) lists only 16 editorial articles.
- Ingester: `data/scripts/43_ingest_cnbc_agm_tier0.py` (resumable ledger `data/state/cnbc_agm_ingest_progress.json`). Inventories in `data/cnbc_archive/`.

## What was ingested this pass
1. **19 AGM years re-ingested as professional transcripts** (replacing ~6.5KB nav-junk notes from the June-9 Apify pass): 1994, 1996–2000, 2002, 2003, 2005–2007, 2010, 2011, 2014–2016, 2018, 2022, 2024. Both sessions per year, ~270–305KB each, 5,227,837 chars total. Notes: `mentors/warren-buffett/raw/berkshire-cnbc-meeting-<year>.md`.
   - These years previously existed ONLY as fragmented YouTube auto-captions (no speakers, no punctuation). Now speaker-labeled (WARREN BUFFETT:/CHARLIE MUNGER:), chaptered by topic.
2. **4/4 canonical Buffett essays** (`source_type: article`, mentor warren-buffett):
   - `mr-buffett-on-the-stock-market-fortune-1999` (Fortune 1999-11-22, via Wayback)
   - `warren-buffett-on-the-stock-market-fortune-2001` (Fortune 2001-12-10, via Wayback)
   - `how-inflation-swindles-the-equity-investor-fortune-1977` (fortune.com 2011 republication)
   - `buy-american-i-am-nyt-2008` (NYT op-ed 2008-10-16, via Wayback)

## Pipeline (all green, 0 failures)
- Distilled: 23 sources × `15_distill_atomics_azure.py --force --raw` → **60 new atomics** (vault 2,063 → 2,123).
- L2/L3: `40_entity_checklist_layer.py` 60/60 tagged (+17 entity hubs). `41_entity_layer_raw.py` 23/23 raws re-NER'd (entity graph → 5,232).
- Edges: `27_add_related_links.py` +3,644 related edges; `42_typed_edges.py` 60/60 typed, 0 failed.
- Index: `26_build_lancedb_index.py` rows=2,950, embed=83 (60 atomics + 23 raws), reuse=2,867.
- **GATE: Recall@10 = 0.975 (39/40) — held exactly at baseline → PASS** (`/tmp/recall_p3a.json`). Graph audit saved `/tmp/graph_p3a.json`.

## Skipped on purpose (dedupe / quality discipline)
- AGM years 1995, 2001, 2004, 2008, 2009, 2012, 2013, 2017, 2019, 2023: already had ≥120KB real CNBC text (single-session captures from the June-9 pass).
- All 31 CNBC full interviews: 27 already in vault as YouTube transcripts (verified one-by-one by date/title); CNBC has no text for them anyway.
- Buffett A-Z topic clips: redundant excerpts of AGM content.
- CNBC editorial articles (16): CNBC-authored, not Buffett's words.

## Second-pass queue (left undone, with reasons)
1. **2025 AGM transcript**: CNBC hasn't published it yet (`longFormVideoNoTranscript` as of 2026-06-12). Re-check the two session URLs in `data/state/cnbc_agm_ingest_progress.json`.
2. **2020 & 2021 AGM**: year hubs expose no session links (pandemic-format pages). Vault has YouTube auto-captions; CNBC pro text may exist behind different URLs — needs a targeted hunt.
3. **Upgrade the 10 single-session years** (1995→2023 list above) to clean two-session format via `43_ingest_cnbc_agm_tier0.py` (delete ledger entries first, or add --force).
4. **Genuinely missing interviews** (no CNBC text, get via YouTube caption chain): 2023-04-12 Tokyo banks interview (2h29m), 2019-03-28 free-trade interview (43m), 2016-05-02 Buffett+Munger friendship interview, 2019-05-03 Amazon clip (12m).
5. Optional quality play: the 27 interview YouTube raws are auto-caption grade; Azure cleanup pass would upgrade them (same treatment DJCO got).
