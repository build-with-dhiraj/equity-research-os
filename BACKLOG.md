# Investing OS — Backlog / To-Do Tracker

> The working to-do list. We work through these; **Dhiraj sets the priority.**
> Mark progress in-place: `- [ ]` todo · `- [~]` in progress · `- [x]` done.
> Stable IDs — reference them ("do D1 next"). Eff: **S** <1h · **M** half-day · **L** multi-session.
> `sugg` = my suggested priority — a *starting hint only*, not binding. Last updated: 2026-06-16.
>
> **Live anchor (verified 2026-06-16):** Action Dashboard = **124 stocks** (2 FOREVER = IGI, CAMS; 119 WATCH; 3 AVOID). Vault brain Recall@10 = 1.0, graph A. Zero forced buys across the whole hunt. The sheet is **LOCKED/canonical** — never restructure it.

## 🎯 Priority queue — Dhiraj sets this
_Tell me the order and I'll keep this list current. My suggested starting six (override freely):_
1. ☐ F1 — `git init` the project (no version control today)
2. ☐ F2 — version the sheet-helper MCP + hide its secrets
3. ☐ D1 — auto-reload the brain daemon after reindex
4. ☐ E1 — widen the stale sheet-script ranges (before any future add)
5. ☐ A3 — regenerate the stale reconciliation vs the live 124
6. ☐ A1 — resume INDmoney watchlist Batch 2

_Nothing above is locked until you say so._

---

## A — Stock onboarding queue (product)
- [ ] **A1** · L · _sugg P1_ — **INDmoney watchlist Batches 2–5** (~120 held/quality/platform/IT-pharma/penny names; never deep-dived, work pivoted to the writer hunt after Batch 1). Resume **Batch 2** (20 HELD quality names, one-at-a-time per RULE 2): TRENT, DABUR, GILLETTE, APOLLOHOSP✓, ZYDUSLIFE, VIJAYA, ASTERDM, POLYMED, MARKSANS, KRBL, VGUARD, GODREJIND, ASTRAL, HAVELLS, KPRMILL, MSUMI, METROPOLIS, LALPATHLAB, BHARTIARTL, BEL.
- [ ] **A3** · S · _sugg P1_ — **Regenerate `reconciliation_148`** against the live 124-row sheet. Current file says 33/148 onboarded — stale (predates keeper batch; many "remaining" names are now live). Prereq for A2 accuracy.
- [ ] **A2** · L · _sugg P2_ — **Remaining writer-hunt names** (~50–70 of 148, NOT 115). By writer: Sajal Kapoor/antifragilethinking ~29 (FDC, EUREKAFORBE, DEEPAKNTR, ORCHPHARM, SUPRIYA, KOPRAN, RATEGAIN, CHEMPLASTS, MAXIND, TEJASNET, PANACEABIO, LANDMARK, CSBBANK, AGI, SHRIRAMPPS, RAYMONDREL, ROSSARI, PIIND, WOCKPHARMA, AARTIIND, PAYTM, ASTEC, ANURAS, DISHMAN, CHAMBLFERT, ATHERENERG, BCONCEPTS, SWPEL…); Rohit Tomar/rtomar ~17 (DEEPAKFERT, RAJRATAN, HLEGLAS, ICIL, RHIM, DODLA, GALAXYSURF, MAYURUNIQ, VIMTALABS, KPIGREEN, HARIOMPIPE, BALAMINES, HERITGFOOD, ARVINDFASN, WSTCSTPAPR, CAPACITE…); FirstPrinciples ~17 (several STALE/event-driven — SUZLON/COALINDIA/INOXWIND/SOUTHBANK/VEDL, EPL/TRIVENI/RELIGARE/INOXGREEN → candidate to SKIP); Neel Chhabra ~8 (PINELABS, PENIND, PARAGMILK, SAREGAMA, PDSL, KOTAKBANK, LTIM); Manthan ~6; Uday ~2 (VEEFIN, LEMONTREE); value2wealth 1 (PACEDIGITEK).
- [ ] **A4** · S · _sugg P3_ — **AVOID-tail: fix the MEMORY, not the sheet.** Live sheet intentionally carries 3 AVOIDs at ranks 122–124 (HINDCOPPER, RAIN, EXICOM) — CORRECT, STAYS. Update the stale memory note that said "AVOIDs are off-dashboard." Never touch the sheet to "resolve" this.

## B — Global ETF / Mutual-fund sleeve (product — you flagged, not built)
- [ ] **B1** · L · _sugg P2_ — **Global-market access via ETFs** ("the only way I can access the global market is through ETFs"). Hunt found global operators (krokerequityresearch, schwarcapital, heavymoatinvestments, undiscoveredcompounders) but no access sleeve. Map their picks → investable India-domiciled vehicles (Motilal Nasdaq-100 / S&P-500 feeders, intl FoFs), apply the IV/IRR discipline, add a sister tab/section.
- [ ] **B2** · M · _sugg P3_ — **Mutual-fund coverage** ("I think even mutual fund"). No MF analysis/tracking built; you hold MFs (INDmoney `networth_holdings`/`get_mf_funds_details`). Decide scope: passive-index core vs active-fund eval; build a MF sister tab if wanted.
- [ ] **B3** · S · _sugg P3_ — **Tag global writers as watch-only.** krokerequityresearch et al. cover global single stocks you can't directly buy — document their value is ETF-proxy/wisdom-only so they're not force-fit into the India dashboard.

## D — Brain / RAG pipeline (tech debt + deferred ingestion)
- [ ] **D1** · S · _sugg P1_ — **Auto-reload daemon after reindex.** `26_build_lancedb_index.py` drops+recreates the table; the warm daemon then serves a stale/blind handle until `launchctl kickstart` — entirely MANUAL. Add the kickstart at the end of the indexer (or a watcher). Highest-leverage: silent wrong answers if missed.
- [ ] **D2** · S · _sugg P2_ — **Scoped gold-set repair.** Post-L5 scoped Recall stuck at 0.88 (vs generic 1.0) — copy-pinning artifact. Fix 1–2 records in `data/manifests/vault-gold-scoped.jsonl` to accept canonicals (same fix already applied to generic).
- [ ] **D3** · S · _sugg P2_ — **launchd `ProcessType=Background`→`Standard`.** OS throttles CPU/IO under pressure, adds latency vs the ~112ms in-process floor. Switch (or drop the key) + reload.
- [ ] **D4** · S · _sugg P2_ — **Distill timeout: add retry + log the failing path.** `azure_llm.py` hardcodes 300s; `15_distill_atomics_azure.py` silently `skip:`s on timeout without naming which raw failed.
- [ ] **D5** · M · _sugg P3_ — **Phase-3a AGM second pass.** 2025 AGM (blocked on CNBC publishing — re-check); 2020/21 AGM (targeted URL hunt; only YouTube captions now); 10 single-session upgrades (1995/2001/2004/2008/2009/2012/2013/2017/2019/2023 via `43_…--force`); 4 missing interviews (2023 Tokyo, 2019 free-trade, 2016 friendship, 2019 Amazon).
- [ ] **D6** · L · _sugg P3_ — **Inc-3 embedding upgrade.** `all-MiniLM-L6-v2` (384-dim) → `text-embedding-3-large` (3072-dim) + query expansion + re-attempt scoped+rerank stacking. Each eval-gated. Largest brain lift, heavy.
- [ ] **D7** · M · _sugg P3_ — **Ingest Munger Daily Journal meeting transcripts.** Temperament/opportunity-cost/patience live in Munger SPOKEN word stored as `youtube`, not `meeting` → fails cross-source-TYPE bridging. Ingest DJCO as proper `meeting_transcript`. Also resolve the `seed_ingestion_failures.py` `pending_munger` speech list.
- [ ] **D8** · S · _sugg P3_ — **Dead-script cleanup.** Delete `mint_synthesis.py`/`mint_synthesis2.py`/`mint_synthesis3.py` (superseded by `42_typed_edges.py`+L5), `_whisper_once.py`; confirm-then-delete `xsource_provenance.py`/`synthesis_depth.py`/`gapclose_provenance.py`. Add a 30-day prune policy for `_backups/`.
- [ ] **D9** · S · _sugg P3_ — **`24_graph_metrics.py` doc-mismatch.** Memory says DEPRECATED (over-counts top-hub-share; use canonical `obsidian-graph-audit` CLI) but the file has no marker. Add the deprecation header or trust it again — pick one.
- [x] **D0** · ✅ DONE — **Platform mis-scoping fix.** 4 atomics re-tagged off `platform` + classifier prompt sharpened — verified (all 4 clean, disambiguation clause present in `40_…py`). _(F6 will sync the stale memory note.)_

## E — Dashboard tooling (tech debt in `~/.cursor/mcp-servers/google-drive/`)
> ⚠️ **THE CURRENT SHEET IS LOCKED / PERFECT — never restyle/restructure/re-order it.** (Directive 2026-06-16; the live sheet is canonical.) Every item here fixes the helper SCRIPTS so the *next* stock-addition doesn't break the layout — they are **future-add-only**, never changes to the existing 124-row sheet. Touch these only when actually onboarding stocks.
- [ ] **E1** · S · _sugg P1 (before next add)_ — **Widen stale hardcoded ranges.** `republish.js` reads `A4:P75` → silently DROPS ranks 73–124. `lock-dashboard-style.js BUFFER_END_INDEX=75` → ranks 76–124 get no banding/format. `link-authors.js` writes the legend at row 72 → now INSIDE the data block (would overwrite a stock). Widen all three (≥ row 130) or auto-detect last row.
- [ ] **E2** · M · _sugg P2_ — **`republish.js` strips author-hyperlinks.** Keys col-B raw + writes `stringValue: ticker` → colored HYPERLINKs lost on every republish; must re-run `link-authors.js` after. Root of the "can't mid-rank-insert hyperlinked rows" limitation.
- [ ] **E3** · S · _sugg P2_ — **NSE-only hardcode.** `multi_insert_dashboard.js buildNewRow` hardcodes `GOOGLEFINANCE("NSE:…")` → BSE-only names (TECHNVI, Alufluoride, PACEDIGITEK) get broken price formulas. Carry the exchange like `republish.js`.
- [ ] **E4** · M · _sugg P3_ — **Hardcoded `/tmp/order31` filenames + duplicated formatting.** The `31` is baked in → manual renames each batch. `textFormat()`/`borders()`/`buildNewRow()` duplicated across `multi_insert_*.js`+`republish.js`+`add-stock.js` → 3+ edits per change. Parameterize + extract a shared module.
- [ ] **E5** · S · _sugg P3_ — **Two-rank-numbering is manual.** Dashboard excludes TOO_HARD; companions include them → two order files, no guard. Wrong file → TOO_HARD row at wrong rank + breaks the col-P dossier `#range=A{rank+1}` link. Add an assertion.

## F — Skills & version control (governance / infra)
- [ ] **F1** · S · _sugg P1_ — **`/Users/Dhiraj/dev/invest` is UNVERSIONED.** Vault, scripts, dossiers, research JSONs, dashboards — no git. Any delete/overwrite is unrecoverable. Biggest infra risk. `git init` + `.gitignore` (exclude `.venv`, `.lancedb`, secrets, `_backups`) + initial commit.
- [ ] **F2** · S · _sugg P1_ — **google-drive MCP unversioned + secrets in-tree.** `~/.cursor/mcp-servers/google-drive/` has prod helpers modified today AND `credentials.json` + `gcp-oauth.keys.json`, no git. Version the code, gitignore the secrets.
- [ ] **F3** · S · _sugg P2_ — **Skill drift — `stock-onboarding-pipeline`.** SKILL.md encodes rank key, conviction gates, IV range, conviction-MoS, Rule 8, vault-as-gate correctly. MISSING: the explicit **IRR-beats-~10%-Nifty numeric gate** (only qualitative). Add it as a named hard rule.
- [ ] **F4** · S · _sugg P2_ — **Duplicate skill — `stock-pick-ranker` (v1).** v1 (xlsx, 7-factor+DCF, no vault) still installed; memory `reference-stock-pick-ranker-skill.md` still calls it "the workflow." Retire/archive v1 + repoint the memory (or clearly mark as offline-research variant).
- [ ] **F5** · S · _sugg P3_ — **obsidian-* skills not git repos.** `obsidian-brain-eval` + `obsidian-graph-auditor` cloned without `.git` → can't pull upstream. Re-clone with history if tracking matters.
- [ ] **F6** · S · _sugg P3_ — **Stale memory touch-ups.** `reference-brain-query-server.md`: align-incentives "deferred over-tagging" note is now fixed (D0) — update it. `feedback-watchlist-deepdive-rules.md`: BATCH-1 line says "dashboard 67" — now 124.

## P — Ponytail complexity audit (2026-07-04)
> Read-only `/ponytail-audit` over the CODE surfaces only (`tools/sheets-bridge/`, `data/scripts/`). NEVER touches the LOCKED sheet layout, vault prose, or recorded financials. Ranked biggest-cut-first. Refactors are **owner-gated** — Dhiraj sets priority; nothing auto-deleted except the already-sanctioned D8 item.
> **Debt baseline:** `grep -rnE '(#|//) ?ponytail:'` = **0 markers repo-wide** → clean ledger. Re-run `/ponytail-debt` after each refactor to catch deliberate shortcuts before they rot.
- [x] **P0** · ✅ DONE (this pass) — **`data/scripts/_whisper_once.py` deleted + gitignored.** Regenerated at runtime by `16_ytdlp_whisper_transcribe.py` (`helper.write_text(...)`, ~line 135) — the tracked copy was a dead generated artifact (0 importers). Root-cause fix beyond D8's plain "delete": also gitignored so the next transcribe run can't re-commit it. **Resolves D8's `_whisper_once.py` clause** (its mint_synthesis/xsource siblings no longer exist).
- [ ] **P1** · S · _sugg P2_ — **`yagni`/`shrink`: shared Sheets-auth factory.** 20 entry-point scripts in `tools/sheets-bridge/` inline the identical OAuth2 block (`new google.auth.OAuth2(...)` + `setCredentials({refresh_token})` + `google.sheets(...)`); **zero** import a shared client. `auth.js` is only the interactive consent flow, not a factory. Extract `getSheets()` into `lib/` → **≈ −70 lines**, and centralize the ~14 hardcoded spreadsheet-ID copies. Touches the sheet WRITE path → verify each publisher on `--dry-run` before merge.
- [ ] **P2** · S · _sugg P3_ — **`shrink`: collapse the twin companion writers.** `multi_insert_conv.js` (71 L) ≈ `multi_insert_deep.js` (69 L) — differ only by tab name, col count (21 vs 23), and rows-file env var. One parameterized `multi_insert_companion.js <tab> <cols> <rowsEnv>` → **≈ −70 lines**. Same dry-run gate.
- [ ] **P3** · S · _sugg P3_ — **`yagni`: archive the democratic-board experiment (~7 scripts).** `board_vote`, `run_democratic_board`, `aggregate_democratic_votes`, `build_democratic_facts`, `build_democratic_manifest`, `build_cio_vs_democratic_diff`, `refresh_sell_sweep_democratic`. Kernel: NOT executed, "cross-check only", does not amend the binding-CIO spine; not wired into `71_refresh_orchestrator.py`. Move to `_archive/` to keep the live pipeline legible. **Owner call** (may keep for the open sell decision).
- [ ] **P4** · S · _sugg P3_ — **`shrink`: numbering-collision accretion.** Three `30_*` (`30_d_engine`, `30_ingest_djco_meetings`, `30_vault_reranker`), two `29_*` (incl. `29_vault_chat_demo.py`), two `42_*`. Cosmetic — fold the demo variant / renumber only if it bites.
- [ ] **P5** · S · _sugg P3_ — **review copy-paste families for a shared helper (don't force it).** `coln_*` (5), `fetch_*`/`fetch_fundamentals_*` (6+), `verify/reverify_multiples` (3), `refresh_sell_*` (3). Extract only where ≥3 genuinely share logic — YAGNI applies to the abstraction too.
- [x] **P/E4** · ✅ NOTE — **E4 (shared dashboard-format module) is already DONE.** `tools/sheets-bridge/lib/dashboard-format.js` exists; `republish.js` + `add-stock.js` + `multi_insert_dashboard.js` all import `textFormat/borders/valueFor/buildRowCells`. E1/E2/E3/E5 also appear addressed there (DATA_MAX_ROWS=250, HYPERLINK preserve, `exch`-aware formulas, `assertNoTooHard`). Close E4; re-verify E1/E2/E3/E5 on the live sheet before the next add.

---
## C — Watch list / monitoring (NOT to-dos — listed last for quick daily reference)
The only names that beat the ~10% IRR hurdle, sitting just above their buy-below. Dashboard is GOOGLEFINANCE-live; watch for crossings.

| Ticker | Buy-below ₹ | Note |
|---|---|---|
| PFC | 362 | Top IRR-beater (~14.5%), nearest to action |
| RECLTD | 300 | ~12% IRR |
| NEWGEN | 400 | ~12.6% IRR |
| AZAD | 1,500 | ~14% IRR |
| AARTIDRUGS | 300 | ~11% IRR |
| MEDIASSIST | 250 | ~10% IRR |
| HINDUNILVR | 1,488 | FOREVER-in-waiting (cv4); −35% MoS |
| TITAN | 1,590 | FOREVER-in-waiting (cv4); −68% MoS |
| NESTLEIND | 402 | FOREVER-in-waiting (cv4); verify live price (was blank at grading) |

- [ ] **C1** · M · _sugg P2_ — **Build a price-alert layer.** Nothing pushes when an IRR-beater crosses its buy-below — you watch manually. A daily check (cron + the warm daemon) could flag crossings.
