# IMMEDIATE NEXT (post-compact): publish the FOREVER-30 results

**Trigger:** Dhiraj approved publishing the 26 WATCH to the dashboard (option 1, "compact then publish"), 2026-06-16.

**Source of truth:** `extracted/research/forever30_grades.json` (30 records, validated: 26 WATCH · 4 AVOID · 0 FOREVER/COMPOUND). Dossiers in `vault/research/dossiers/<TICKER>.md`. All committed (`f30f562`).

## What to publish
- **Add the 26 WATCH** to the Action Dashboard, RE-RANKING THE WHOLE SET (existing 124 + 26 = ~150) per the rank key (Verdict tier → −Conviction → −MoS%). Formula-preserving.
- **The 4 AVOIDs** (BAJAJCON, GLENMARK, AXISCADES, DYNAMATECH) → dossier-only OR the short AVOID-tail per policy (don't promote into the WATCH body).
- Each row: buy-below (E) = grades `buy_below`; Sell (H) = `sell` (=IV-high, Rule 8); conviction (N); Why (O); dossier link (P). E/F/G/H must be NUMBERS.
- Non-Substack-sourced tickers (most of these 26 are held/watchlist, not writer-picks) → plain col-B (no author hyperlink) unless a writer sourced them (e.g. CMSINFO/HCG/CGRAPHICS/INDGN/TATATECH/AXISCADES/GLENMARK from the enumeration writers — color those).

## How (the runbook — use the Phase-5-fixed helpers)
1. Back up all 3 tabs.
2. `multi_insert_dashboard.js` / `multi_insert_conv.js` / `multi_insert_deep.js` — re-rank + insert (ranges already widened in Phase 5; hyperlinks preserved; assertNoTooHard guard). Update legend if author colors added.
3. Reindex `26_build_lancedb_index.py` (now AUTO-reloads the daemon — D1).
4. Confirm `/health` ok + the dashboard row count (~150).
5. **NEVER restructure the existing 124 — additive re-rank only (sheet is LOCKED/canonical).**

## Context for the publish
- Closest-to-buyable WATCHes: BHARTIARTL (MoS +5%, at fair value), HDFCLIFE (−2.2%), ZYDUSLIFE (−10%).
- Highest-quality (own on a drawdown): GILLETTE (buy <₹3,267), TRENT (buy <₹977) — both conv-4.
- None beats the ~10% Nifty IRR today; FOREVER set stays IGI & CAMS.
