# Project Kernel — Paise se Paisa (Dhiraj's Investing OS)
Last-Updated: 2026-06-16T05:56:10+0530
Kernel-Version: 1

## North Star
A personal equity-investing operating system for Dhiraj: find — through strict Buffett/Munger discipline — the small handful of businesses worth owning for life (ideally ONE more strictly-lifelong FOREVER hold beyond IGI & CAMS), study-first, concentrate, and never trade. Two assets power it: (1) the live "Paise se Paisa" Google Sheet **Action Dashboard** (124 hand-reviewed stocks), and (2) a Munger/Buffett wisdom **vault-brain** (LanceDB RAG, warm daemon) that acts as the BINDING CIO gating every verdict. ₹50L income, ~₹34.5L/yr investable, ~100% savings rate → capital is not the constraint; conviction is.

## Locked Decisions
- [2026-06-08] **Investment philosophy LOCKED** — Buffett/Munger long-term, study-first, concentrate in a few hand-picked companies; never push trading or early profit-taking. Treat Vaibhav & Gaurav Tambade as India's Buffett/Munger (India-growth lens blended with classic B/M).
- [2026-06-12] **v2 vault-aligned machinery is the binding ranking process** — rank key = (Verdict tier [FOREVER<COMPOUND<WATCH<AVOID<TOO_HARD], −Conviction, −MoS%); conviction = judgment-not-formula with hard gates; conservative IV range; conviction-scaled margin-of-safety vs opportunity cost. Supersedes the v1 7-factor/DCF "quant" approach.
- [2026-06-12] **IRR-beats-index is the binding opportunity-cost gate** — any BUY must clear the ~9–10% Nifty hurdle (rationale: capital has an index alternative).
- [2026-06-12] **Entity/MOC hub-notes must NOT be flat-indexed** into the LanceDB items table — they dilute Recall (0.975→0.925); they are graph-navigation + metadata-scoping structures only.
- [2026-06-13] **Daemon is scoped-by-default + atomic-floor blend; never stack scoped+rerank** (measured worse). Reranking is generic-route only.
- [2026-06-13/Chairman RULE 8] **WATCH/AVOID/TOO_HARD carry a NUMERIC Sell price (=IV-high); only FOREVER/COMPOUND say "DON'T SELL"/"∞ hold"** — never blank a non-FOREVER Sell/Upside.
- [2026-06-15] **Writer-expansion sourcing rule** — add credentialed (91capital, zennivesh) + tambade-method keepers (antifragilethinking/Sajal Kapoor standout, udaychandak); fund-house/product-funnel agenda = DISQUALIFIER (firstprinciplesinvesting, hiddengemsinvesting cut for selling). Tambades stay the strict-B/M purists. Capture & STORE article bodies + comment threads, not just names.
- [2026-06-12] **Penny stocks are NEVER removed from the deep-dive waitlist** — the machine (moat/FCF/MoS gates) filters them; inclusion costs nothing.
- [2026-06-16] **The Action Dashboard layout is LOCKED / canonical** — the sheet is perfect as-is; NEVER restructure, restyle, or re-order it from your own analysis. The live sheet is the source of truth: when memory or tooling disagrees with it, fix the memory/tool, not the sheet. The dashboard-tooling backlog (BACKLOG §E) applies ONLY to safely adding FUTURE stocks, never to changing the current 124-row layout. See [[feedback-sheet-is-locked]].

## Open Questions
- Is there a single strictly-lifelong **FOREVER hold beyond IGI & CAMS**? — blocking: the project's core goal. Across ~104 machine-reviewed writer names + watchlist Batch 1, ZERO new FOREVER/COMPOUND cleared. HUL/TITAN/NESTLE are the "FOREVER-in-waiting" trio (cv4, blocked on price only).
- How to give Dhiraj **global-market exposure via ETFs**? — blocking: the entire global/MF sleeve (B1/B2). Writers found (global operators) but no access vehicle mapped.
- **Banks/NBFCs need a separate framework** — the vault is THIN on bank-specific principles. Blocking: clean evaluation of CSBBANK/KOTAKBANK/HDFCBANK/UJJIVANSFB-type names.

## Active Artifacts
- Google Sheet "Paise se Paisa": fileId `1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY` — **Action Dashboard (gid 1722681272) = 124 stocks** (2 FOREVER: IGI, CAMS; 119 WATCH; 3 AVOID). Companion tabs ~125 (carry TOO_HARD). Edit via local google-drive MCP. Last touched: 2026-06-15.
- Vault-brain: LanceDB hybrid RAG at `/Users/pw/invest/vault/.lancedb` (2,751 rows) + warm daemon `33_brain_server.py` on :8077 (launchd `com.invest.brain-server`). Recall@10 = 1.0 generic / 0.88 scoped; graph Grade A. Binding consult gate = `data/scripts/32_consult_brain.py`. Last touched: 2026-06-15.
- `/Users/pw/invest/BACKLOG.md` — **the tracked to-do list** (`- [ ]` checkboxes, stable IDs, Dhiraj sets priority): A onboarding · B global/MF · C watch-list · D brain · E dashboard-tooling · F skills/versioning. Last touched: 2026-06-16.
- Memory files: `/Users/pw/.claude/projects/-Users-pw-invest/memory/` (consolidated 2026-06-16). Index = MEMORY.md.
- Skill `stock-onboarding-pipeline` (~/.claude/skills/) — the v2 machinery, encoded.
- Research captures: `extracted/research/` (grades, reconciliation, source_captures with article bodies + comments), per-stock dossiers in `vault/research/dossiers/`.

## Threats & Landmines
- **`/Users/pw/invest` is UNVERSIONED (no git)** — any overwrite/delete is unrecoverable. Top infra risk (BACKLOG F1).
- **Reindex drops+recreates the LanceDB table** → the running daemon serves a stale/blind handle until `launchctl kickstart -k gui/$(id -u)/com.invest.brain-server`. Reload after EVERY reindex (still manual — D1).
- **The sheet is LOCKED / canonical** — the user considers the dashboard perfect as-is. Do NOT restructure, restyle, or re-order it from your own analysis; memory and tooling bend to the sheet, never the reverse (see Locked Decision 2026-06-16 + `feedback-sheet-is-locked`). §E tooling fixes are future-add-only.
- **Sheet cols E/F/G/H must be NUMBERS** — a row-delete once flattened them to text and killed the GOOGLEFINANCE/Status/sparkline engine.
- **`republish.js` strips author-hyperlinks + has stale ranges** (reads A4:P75; sheet is 124 rows) — use the `multi_insert_*.js` trio; re-run `link-authors.js` after any republish; widen ranges before next publish (E1).
- **Never fabricate financial numbers** — record only what the source states; use free preview + comments for paywalled posts.
- **Don't re-grill existing dashboard names** — always re-rank the WHOLE set, never re-onboard a name already present.
- **stock-pick-ranker (v1) is SUPERSEDED** — do not use it; use stock-onboarding-pipeline (v2). v1 "looked Buffett but ranked like a quant desk."
- Don't relitigate: D-Engine (volatility≠risk, demoted); the Tambades did NOT pick BSE Ltd (resolved); UNIECOM is WATCH not COMPOUND (value-trap, demoted on inversion).

## Pending Hand-offs
**The working to-do list is `BACKLOG.md`** — checkboxes + stable IDs (D1, F1…); **Dhiraj sets the priority, don't impose order.** Mark `[~]` in-progress / `[x]` done as we go. Suggested-P1 starting set:
1. `git init` the project + `.gitignore` (.venv/.lancedb/secrets/_backups), initial commit (F1). Version the google-drive MCP, gitignore `credentials.json`/`gcp-oauth.keys.json` (F2).
2. Automate daemon-reload at the end of `26_build_lancedb_index.py` (D1).
3. Widen the 3 stale-range sheet scripts (`republish.js` A4:P75, `lock-dashboard-style.js` BUFFER_END_INDEX=75, `link-authors.js` legend row 72 — all now inside the 124-row block) BEFORE the next publish (E1).
4. Resume **INDmoney watchlist Batch 2** (20 HELD quality names: TRENT, DABUR, GILLETTE, ZYDUSLIFE, VIJAYA, ASTERDM, POLYMED, MARKSANS, KRBL, VGUARD, GODREJIND, ASTRAL, HAVELLS, KPRMILL, MSUMI, METROPOLIS, LALPATHLAB, BHARTIARTL, BEL) one-at-a-time (A1), after regenerating `reconciliation_148` vs the live 124 (A3).
5. Scope the **global-ETF + mutual-fund sleeve** (B1/B2) — the one product gap Dhiraj explicitly flagged.

**Monitoring:** watch the only IRR-beaters for a dip — PFC (buy<₹362), RECLTD (<₹300), NEWGEN (<₹400); and the FOREVER-in-waiting trio HUL/TITAN/NESTLE for a 30–70% correction. Verify NESTLEIND live price (col G) — was blank at grading.

## Historical Context (compacted)
Built June 2026. Began as an offline Substack→xlsx pick aggregation (v1, 7-factor + DCF) — now superseded. Remediated a 659-raw-note Munger/Buffett Obsidian vault from graph-health **F→A** (theme-link resolution, MOC hubs, synthesis bridges), then built a LanceDB hybrid RAG (BAAI/bge-small via fastembed) and **densified it L1–L5** (typed edges, 5,203 entity hubs, scope-tags, dedup) → Recall@10 1.0, graph A/100. Stood up an always-on **warm daemon** (:8077, scoped consult ~140ms, streaming, terse) and wired it as the binding CIO into stock onboarding. Reformed the ranking into the **v2 vault-aligned machinery**. Ran a multi-stage **writer-expansion hunt**: 11 Indian-investor Substacks vetted, ~104 picks machine-reviewed (each source-captured with article + comments), ~57 WATCH published across batches → **dashboard 67→124, with ZERO forced buys** — the discipline (IRR + MoS + moat + inversion gates) held the entire way. Only IGI & CAMS remain FOREVER. Full memory: `~/.claude/projects/-Users-pw-invest/memory/`.

## Resume Protocol
If you are reading this at session start: brief the user with the North Star (1 line), the most recent Locked Decision, the top Open Question, the Pending Hand-off, and the Fork Checkpoint (if present). End with: "Continue from hand-off, or pivot?"
