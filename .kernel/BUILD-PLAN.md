# Build Plan — Backlog Execution (resumable)

Last-Updated: 2026-06-16 · Owner: orchestrator (Opus 4.8) · Execution: sequential Agent dispatches, **commit per phase**.
Scope: A3, A4, B1, B2, B3, C1, D1–D9, E1–E5, F1–F6 (26 items). D0 already done. D6 parked.

## ▶ How to resume (after a rate-limit / fresh chat)
1. `git -C /Users/Dhiraj/dev/invest log --oneline -20` → the last `build(phase N):` commit = last COMPLETED phase.
2. `git -C /Users/Dhiraj/dev/invest status` → uncommitted files = a phase was in-progress; inspect them before redoing.
3. Read the phase checkboxes below → **resume at the first `[ ]` phase.**
4. Items are **idempotent**: every agent brief says "check current state first; if already applied, skip." Re-running a done item is a no-op, never rework.
5. After a phase passes its test gate: mark it `[x]` here, then `git commit` with the phase's message. Then go to the next phase.

Status: `[ ]` todo · `[~]` in-progress · `[x]` done. Model = smallest sufficient: **inline** (orchestrator) < **Sonnet** < **Opus**.

## Execution protocol (per phase)
- Orchestrator dispatches the named specialist at the named model with a TIGHT brief (item text + exact paths + the test command + "idempotent, no exploration").
- Agent does the work, runs the **test gate**, returns the gate output.
- Orchestrator **verifies** the output, marks the phase `[x]`, commits. (Orchestrator owns the checkbox + commit, so verification always precedes done.)
- A failed gate → fix within the phase before committing; never commit a red gate.

## Decisions locked (2026-06-16)
- **B1/B2 = build straight through** — lands as a NEW sister tab; the locked 124-row Action Dashboard is never touched.
- **D6 = DEFERRED** to the Parking Lot (after the cheap brain wins).
- **Sheet is LOCKED** — §E is future-add-only; test on a DUPLICATE spreadsheet, never the live fileId.

---

## [x] Phase 0 — Version control (safety net) · Git Workflow Master · **Sonnet**
Items: **F1, F2**
- F1: `git init` `/Users/Dhiraj/dev/invest` + `.gitignore` (exclude `.venv/`, `vault/.lancedb/`, `**/__pycache__/`, `*.pyc`, `data/state/`, `**/_backups/`, `*.log`, `*.bak`, `.env*`, `*.key`, `**/credentials*.json`, `**/gcp-oauth*.json`, `node_modules/`). Keep: scripts, `vault/**.md`, dossiers, `dashboards/`, `extracted/research/`, `.kernel/`, `BACKLOG.md`. Initial commit.
- F2: `git init` `~/.cursor/mcp-servers/google-drive` + `.gitignore` (`credentials.json`, `gcp-oauth.keys.json`, `token*.json`, `*.key`, `node_modules/`); commit the `.js` helpers + `package.json` only.
- Gate: in BOTH repos `git ls-files | grep -iE 'cred|gcp-oauth|token|\.env|\.key|\.lancedb|node_modules'` is EMPTY; `git log --oneline -1` exists.
- Commit: `build(phase 0): initialize git + gitignore secrets`

## [x] Phase 1 — Config-zone quick wins · **INLINE (orchestrator, $0 agents)**
Items: **A4, B3, F3, F4, F5, F6** (all under `~/.claude` → EM-mode exception; done-ness tracked HERE since they're outside the repo)
- A4: fix the stale "AVOIDs are off-dashboard" memory note → AVOID-tail on the sheet is correct/canonical.
- B3: in `reference-credentialed-substack-analysts.md`, tag global operators (kroker/schwar/heavymoat/undiscovered) as **watch-only / ETF-proxy**.
- F3: add to `~/.claude/skills/stock-onboarding-pipeline/SKILL.md` a named hard rule — **"a BUY must beat the ~10% Nifty IRR (opportunity-cost gate)."**
- F4: mark `stock-pick-ranker` (v1) SUPERSEDED/offline-only in its SKILL.md; repoint `reference-stock-pick-ranker-skill.md` memory to v2.
- F5: re-clone `obsidian-brain-eval` + `obsidian-graph-auditor` WITH git history (back up local edits first).
- F6: `reference-brain-query-server.md` → mark the align-incentives platform fix DONE; `feedback-watchlist-deepdive-rules.md` "dashboard 67" → 124.
- Gate: read-back each; `git -C ~/.claude/skills/obsidian-brain-eval log -1` works.
- Commit (in /invest, captures this tracker's checkbox): `build(phase 1): config-zone housekeeping (A4,B3,F3,F4,F5,F6)`

## [x] Phase 2 — A3 reconciliation regen · Data/AI Engineer · **Sonnet**
Items: **A3**
- Read the live Action Dashboard col-B (read-only) + `extracted/research/*grades*.json` → rewrite `extracted/research/reconciliation_148.json` + `.md` with true onboarded/remaining + per-writer counts.
- Gate: onboarded count == live-124 cross-ref; spot-check 5 names; remaining set internally consistent.
- Commit: `build(phase 2): regenerate reconciliation_148 vs live 124 (A3)`

## [x] Phase 3 — Brain cheap fixes · AI Engineer · **Sonnet** → review: Code Reviewer **Sonnet**
Items (edit order): **D1, D8, D9, D3, D4, D2**
- D1: append `launchctl kickstart -k gui/$(id -u)/com.invest.brain-server` to the end of `26_build_lancedb_index.py` (after table create).
- D8: grep callers; delete `mint_synthesis{,2,3}.py`, `_whisper_once.py`; confirm-then-delete `xsource_provenance.py`/`synthesis_depth.py`/`gapclose_provenance.py`; add 30-day `_backups/` prune note.
- D9: add a DEPRECATED header to `24_graph_metrics.py` (→ canonical `obsidian-graph-audit` CLI).
- D3: `~/Library/LaunchAgents/com.invest.brain-server.plist` ProcessType Background→Standard; reload.
- D4: `azure_llm.py` retry-with-backoff + log the failing raw path on timeout; thread into `15_distill_atomics_azure.py`.
- D2: repair `data/manifests/vault-gold-scoped.jsonl` (accept canonicals); re-run scoped eval.
- Gate (ONCE, after all edits): back up → reindex `26_…` → confirm daemon AUTO-reloaded (D1) → `obsidian-brain-eval` generic Recall ≥0.975 → scoped lift holds (D2) → `/health` ok → graph audit A.
- Commit: `build(phase 3): brain tech-debt D1-D4,D8,D9 (gates hold)`

## [⏸ DEFERRED 2026-06-16] Phase 4 — Brain ingestion (D5,D7) → Parking Lot (user call: low-ROI / blocked / Azure-expensive; brain already Recall 1.0 / graph A). **Resume SKIPS this → next actionable is Phase 5.**
Items: **D5, D7** (deferred; original plan kept for when we revisit)
- D5: 2020/21 AGM URL hunt; 10 single-session upgrades via `43_ingest_cnbc_agm_tier0.py --force`; 4 missing interviews.
- D7: ingest Munger Daily Journal meeting transcripts as `meeting_transcript`; resolve `seed_ingestion_failures.py` `pending_munger`.
- Gate: re-distill → reindex → reload → Recall holds + graph A.
- Commit: `build(phase 4): AGM/DJCO ingestion second pass (D5,D7)`

## [x] Phase 5 — Sheet tooling (future-add-only; NEVER the live sheet) · Senior Developer (JS) · **Sonnet** → review: **Sonnet**
Items: **E1, E3, E5, E2, E4**
- E1: widen hardcoded ranges (`republish.js` A4:P75, `lock-dashboard-style.js` BUFFER=75, `link-authors.js` legend row 72) to ≥ row 130 or auto-detect last row.
- E3: carry the exchange (NSE/BOM) in `multi_insert_dashboard.js buildNewRow` instead of hardcoding `NSE:`.
- E5: assert dashboard order excludes TOO_HARD (guard the two-rank split).
- E2: preserve col-B author HYPERLINKs in `republish.js`.
- E4: parameterize the `/tmp/order*` filenames + extract a shared formatting module.
- Gate: **zero writes to the live fileId `1N87…`.** Verify on a DUPLICATE spreadsheet copy (or dry-run printing row objects) + static range asserts; confirm hyperlinks (E2) + BSE exchange (E3) on the copy; trash the copy after.
- Commit: `build(phase 5): dashboard helper scripts E1-E5 (verified on copy, live sheet untouched)`

## [x] Phase 6 — C1 price-alert layer · design **Opus** (tiny) → build DevOps Automator · **Sonnet**
Items: **C1**
- Daily check (cron + the warm daemon) of the 9 watch names vs their buy-below → notify on a crossing.
- Gate: inject a fake sub-threshold price → alert fires; normal price → silent.
- Commit: `build(phase 6): IRR-beater price-alert layer (C1)`

## [x] Phase 7 — B1/B2 global + MF sleeve (full build) · spec **Opus** → build **Sonnet** → review **Opus**
Items: **B1, B2** (heaviest; sister tab ONLY — never touch the Action Dashboard)
- B1: map global-operator picks → investable India-domiciled vehicles (Motilal Nasdaq-100 / S&P-500 feeders, intl FoFs); apply the same IV/IRR + vault-consult discipline.
- B2: mutual-fund scope (passive-index core vs active eval) on a sister tab.
- Gate: vehicles pass IV/IRR; sister tab renders; **live Action Dashboard byte-unchanged** (diff check before/after).
- Commit: `build(phase 7): global ETF + mutual-fund sleeve (B1,B2) — sister tab`

---

## 🅿 Parking lot (deferred)
- **D5 + D7 (was Phase 4)** — brain wisdom-breadth ingestion: DJCO Munger meeting transcripts (`meeting_transcript`); 2020/21 AGM + 4 missing interviews (manual source-hunt); resolve `seed_ingestion_failures.py pending_munger`; optional 10 single-session AGM re-distills. Deferred 2026-06-16 (user call) — additive only, blocked/fuzzy, Azure-expensive; brain already passes its gate. Revisit in a dedicated vault-breadth session alongside D6.
- **D6** — embedding upgrade to `text-embedding-3-large` + query expansion + scoped+rerank retry. **Sonnet** exec → **Opus** keep-or-revert (revert instant via the body-hash sidecar). Gate: keep only if generic Recall ≥ current AND scoped improves.

## Model / token discipline (recap)
- **Inline:** Phase 1 only. **Sonnet:** phases 0,2,3,4,5, the 6/7 builds + all code reviews. **Opus:** C1 design (tiny), B1/B2 spec + final review, D6 verdict (parked). ~8–9 agents for 26 items; Opus on <15% of the work.
- Independent domains (brain / sheet / A3) MAY run in parallel for wall-clock, but the default is sequential for the cleanest commit-anchored recovery.
