# Project Kernel — Paise se Paisa (Dhiraj's Investing OS)
Last-Updated: 2026-06-16T23:55:00+0530
Kernel-Version: 1

## North Star
A personal equity-investing operating system for Dhiraj: find — through strict Buffett/Munger discipline — the small handful of businesses worth owning for life (ideally ONE more strictly-lifelong FOREVER hold beyond IGI & CAMS), study-first, concentrate, and never trade. Two assets power it: (1) the live "Paise se Paisa" Google Sheet **Action Dashboard** (124 hand-reviewed stocks), and (2) a Munger/Buffett wisdom **vault-brain** (LanceDB RAG, warm daemon) that acts as the BINDING CIO gating every verdict. ₹50L income, ~₹34.5L/yr investable, ~100% savings rate → capital is not the constraint; conviction is.

## Locked Decisions
- [2026-06-08] **Investment philosophy LOCKED** — Buffett/Munger long-term, study-first, concentrate in a few hand-picked companies; never push trading or early profit-taking. Treat Vaibhav & Gaurav Tambade as India's Buffett/Munger (India-growth lens blended with classic B/M).
- [2026-06-12] **v2 vault-aligned machinery is the binding ranking process** — rank key = (Verdict tier [FOREVER<COMPOUND<WATCH<AVOID<TOO_HARD], −Conviction, −MoS%); conviction = judgment-not-formula with hard gates; conservative IV range; conviction-scaled margin-of-safety vs opportunity cost. Supersedes the v1 7-factor/DCF "quant" approach.
- [2026-06-12] **IRR-beats-index is the binding opportunity-cost gate** — any BUY must clear the ~9–10% Nifty hurdle (rationale: capital has an index alternative). Now a named hard rule in the stock-onboarding-pipeline skill.
- [2026-06-12] **Entity/MOC hub-notes must NOT be flat-indexed** into the LanceDB items table — they dilute Recall (0.975→0.925); they are graph-navigation + metadata-scoping structures only.
- [2026-06-13] **Daemon is scoped-by-default + atomic-floor blend; never stack scoped+rerank** (measured worse). Reranking is generic-route only.
- [2026-06-13/Chairman RULE 8] **WATCH/AVOID/TOO_HARD carry a NUMERIC Sell price (=IV-high); only FOREVER/COMPOUND say "DON'T SELL"/"∞ hold"** — never blank a non-FOREVER Sell/Upside.
- [2026-06-15] **Writer-expansion sourcing rule** — add credentialed (91capital, zennivesh) + tambade-method keepers (antifragilethinking/Sajal Kapoor standout, udaychandak); fund-house/product-funnel agenda = DISQUALIFIER (firstprinciplesinvesting, hiddengemsinvesting cut for selling). Tambades stay the strict-B/M purists. Capture & STORE article bodies + comment threads, not just names.
- [2026-06-12] **Penny stocks are NEVER removed from the deep-dive waitlist** — the machine (moat/FCF/MoS gates) filters them; inclusion costs nothing.
- [2026-06-16] **The Action Dashboard layout is LOCKED / canonical** — the sheet is perfect as-is; NEVER restructure, restyle, or re-order it from your own analysis. The live sheet is the source of truth: when memory or tooling disagrees with it, fix the memory/tool, not the sheet. The dashboard-tooling backlog (BACKLOG §E) applies ONLY to safely adding FUTURE stocks, never to changing the current 124-row layout. See [[feedback-sheet-is-locked]].
- [2026-06-16] **Global / passive-base strategy** — INR-accessible (no-dollar-conversion) funds FIRST; the automatable anchor is a domestic **Nifty-500 index SIP** (uncapped, equity-taxed 12.5% LTCG), paired with manual lumpsum drips into the cheapest global wrapper (MO Developed-ex-US, 0.04% TER). US-direct via dollar/LRS is DEFERRED to Phase 2 (only after exhausting the no-conversion route). Lives in the `🌍 Global & Passive Base` tab. The passive base stays SMALL (must not crowd the conviction book); held global FoFs are mostly expensive/redundant → stop-add.
- [2026-06-16] **Dashboard C/J/K auto-color via native conditional formatting** — K & C (Company/Upside): GREEN when upside (H−G)/G > 50% OR Verdict∈{FOREVER,COMPOUND}, YELLOW at 30–50%; J (To buy): YELLOW when (E−G)/G ≥ −20% (in buy-zone); AVOID/TOO_HARD never colored; IFERROR-guarded; col F excluded. NEVER hand-paint C/J/K again — colors recompute from E/G/H. The "Green"/"Yellow" saved filter views are now VALUE-based CUSTOM_FORMULA filters. Spec: `dashboards/conditional-format-rules.md`.

## Open Questions
- Is there a single strictly-lifelong **FOREVER hold beyond IGI & CAMS**? — blocking: the project's core goal. Across ~104 machine-reviewed writer names + watchlist Batch 1, ZERO new FOREVER/COMPOUND cleared. HUL/TITAN/NESTLE are the "FOREVER-in-waiting" trio (cv4, blocked on price only).
- **Global-market exposure** → INR-accessible sleeve BUILT 2026-06-16 (🌍 tab). OPEN follow-ons: US-direct via dollar/LRS (Phase 2, deferred per Dhiraj); execute the held-FoF stop-add/exit; confirm where the now-empty US_STOCK sleeve (~₹1.05L) went.
- **Banks/NBFCs need a separate framework** — the vault is THIN on bank-specific principles. Blocking: clean evaluation of CSBBANK/KOTAKBANK/HDFCBANK/UJJIVANSFB-type names.

## Active Artifacts
- Google Sheet "Paise se Paisa": fileId `1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY` — **Action Dashboard (gid 1722681272) = 124 stocks** (2 FOREVER: IGI, CAMS; 119 WATCH; 3 AVOID), LOCKED/canonical. Companion tabs ~125 (carry TOO_HARD). **NEW: `🌍 Global & Passive Base` (gid 1626172876)** — INR-accessible global/passive sleeve (Nifty-500 SIP core + cheap global wrappers + held-FoF verdicts). Edit via local google-drive MCP. Last touched: 2026-06-16.
- Vault-brain: LanceDB hybrid RAG at `/Users/pw/invest/vault/.lancedb` + warm daemon `33_brain_server.py` on :8077 (launchd `com.invest.brain-server`, ProcessType=Standard). Recall@10 = 1.0 generic / 0.92 scoped; graph Grade A. `26_build_lancedb_index.py` AUTO-reloads the daemon after reindex. Binding consult gate = `data/scripts/32_consult_brain.py`. Last touched: 2026-06-16.
- `/Users/pw/invest/.kernel/BUILD-PLAN.md` — the resumable build tracker. The 2026-06-16 build (Phases 0–7) is COMPLETE except Phase 4 (deferred) + D6 (parked).
- `/Users/pw/invest/BACKLOG.md` — **the tracked to-do list** (`- [ ]` checkboxes, stable IDs, Dhiraj sets priority): A onboarding · B global/MF · C watch-list · D brain · E dashboard-tooling · F skills/versioning.
- Memory files: `/Users/pw/.claude/projects/-Users-pw-invest/memory/` (consolidated 2026-06-16). Index = MEMORY.md.
- Skill `stock-onboarding-pipeline` (~/.claude/skills/) — the v2 machinery, encoded.
- Research captures: `extracted/research/` (grades, reconciliation_148 [52/96], global_mf_sleeve_spec.md, source_captures), dossiers in `vault/research/dossiers/`.
- `/Users/pw/invest/dashboards/conditional-format-rules.md` — canonical record of the dashboard auto-coloring rules (C/J/K conditional-format thresholds, CF rule indices, value-based filter views). As-of 2026-06-16, commit `72e0fc5`; backup `extracted/dengine/backup_condformat_20260616_2345/`.
- `/Users/pw/invest/SOURCE_AUDIT.md` — verified provenance of every stock source (who suggested what · in-sheet / reviewed-AVOID / not-reviewed) + the multi-writer convergence table (max 3: BLUEJET, IEX). As-of 2026-06-16; refresh after onboarding. Built by 2 gatherers + an independent verifier (caught 5 count errors).

## Threats & Landmines
- **Git is LIVE (2026-06-16)** — `/Users/pw/invest` + the `~/.cursor/mcp-servers/google-drive` MCP are version-controlled; secrets gitignored. Commit per change; the build trail is in `.kernel/BUILD-PLAN.md`. (Memory edits under `~/.claude` are outside the repo — tracked by the BUILD-PLAN instead.)
- **The sheet is LOCKED / canonical** — the user considers the dashboard perfect as-is. Do NOT restructure, restyle, or re-order it from your own analysis; memory and tooling bend to the sheet, never the reverse (Locked Decision 2026-06-16 + `feedback-sheet-is-locked`). §E tooling fixes are future-add-only. (The new 🌍 tab was added without touching the Action Dashboard — keep that discipline.)
- **Sheet cols E/F/G/H must be NUMBERS** — a row-delete once flattened them to text and killed the GOOGLEFINANCE/Status/sparkline engine. **Cols C/J/K are now conditional-format-driven (2026-06-16)** — do NOT manually paint them; their GREEN/YELLOW colors recompute from E/G/H via 5 CUSTOM_FORMULA rules (CF idx 9–13). Manual fills will be overwritten/inconsistent.
- **Reindex drops+recreates the LanceDB table** → `26_build_lancedb_index.py` now AUTO-reloads the daemon at the end (D1). If you reindex by other means, still `launchctl kickstart -k gui/$(id -u)/com.invest.brain-server`.
- **Sheet helper scripts** (`~/.cursor/mcp-servers/google-drive`) — E1/E2 fixed 2026-06-16 (hyperlinks preserved, ranges widened, shared `lib/dashboard-format.js`, unit-tested). Their next real run is against the LOCKED sheet — verify on a copy if heavily changed; prefer the `multi_insert_*.js` trio for inserts.
- **Never fabricate financial numbers** — record only what the source states; use free preview + comments for paywalled posts.
- **Don't re-grill existing dashboard names** — always re-rank the WHOLE set, never re-onboard a name already present.
- **stock-pick-ranker (v1) is SUPERSEDED** — do not use it; use stock-onboarding-pipeline (v2). v1 "looked Buffett but ranked like a quant desk."
- Don't relitigate: D-Engine (volatility≠risk, demoted); the Tambades did NOT pick BSE Ltd (resolved); UNIECOM is WATCH not COMPOUND (value-trap, demoted on inversion).

## Pending Hand-offs
**The working to-do list is `BACKLOG.md`** — checkboxes + stable IDs; **Dhiraj sets the priority, don't impose order.**

**The 2026-06-16 build is COMPLETE** (`.kernel/BUILD-PLAN.md`): Phases 0–3, 5, 6, 7 done + reviewed — git safety net (F1/F2), config housekeeping (A4,B3,F3,F4,F5,F6), reconciliation regen (A3 → 52 onboarded/96 remaining), brain hardening (D1-D4,D8,D9; Recall 1.0 held), sheet-tooling future-proofing (E1-E5, live sheet untouched), price-alert layer (C1), and the **🌍 Global & Passive Base tab** (B1/B2). Each phase = a `build(phase N)` git commit.

**Remaining (future sessions):**
1. **A1 — INDmoney watchlist Batch 2** (20 HELD quality names: TRENT, DABUR, GILLETTE, ZYDUSLIFE, VIJAYA, ASTERDM, POLYMED, MARKSANS, KRBL, VGUARD, GODREJIND, ASTRAL, HAVELLS, KPRMILL, MSUMI, METROPOLIS, LALPATHLAB, BHARTIARTL, BEL) one-at-a-time → then Batches 3–5. Largest open onboarding queue.
2. **A2 — 96 remaining writer-hunt names** (Sajal ~40, Tomar ~17, FirstPrinciples ~22 mostly stale-skip, Neel ~8, Manthan ~7, Uday ~2).
3. **Parked (dedicated session):** D5/D7 brain wisdom-breadth ingestion + D6 embedding upgrade.
4. **User actions:** activate alerts `launchctl load -w ~/Library/LaunchAgents/com.invest.price-alerts.plist`; confirm where the now-empty US_STOCK sleeve (~₹1.05L) went; decide held-FoF cleanup (stop-add/exit PGIM EM/Global, Kotak, Edelweiss US-Tech + China).

**✅ DONE (2026-06-16): FOREVER-30 (26 WATCH) + P2 (19) PUBLISHED — dashboard now 169 stocks.**
- FOREVER-30: 26 WATCH (GILLETTE #6, TRENT #7, KFINTECH #26, CDSL #29…), 4 AVOID dossier-only. 0 FOREVER.
- **P2 surfaced the FIRST COMPOUND: INDIAMART (#3, conv 4)** — clears MoS (16.6%>15% req) + beats index (IRR ~14%) + live ₹2,090 < buy-below ₹2,125 → **the FIRST and ONLY name in 🟢 BUY-ZONE across the whole hunt.** NOT FOREVER (Opus inversion held it: contestable classifieds moat + FY26 EBIT/PAT −9%/−14%). It's a buy-*candidate*, not a blind buy — re-verify before acting (study-first).
- 18 P2 WATCH (3MINDIA #4 the best, all ⏳ WAIT), ZOTA AVOID dossier-only. P2 ran as a loop-engineered gentle-waved Workflow after a maker-burst API throttle; maker≠checker caught 2 data errors (no verdict change).
- Existing rows byte-intact each publish; reindexed (2801 notes). **FOREVER set still IGI & CAMS.**

**🎯 FOREVER hunt (the core mission) — search space now FULLY ENUMERATED (2026-06-16):** all writer archives scraped (567 posts, paywall-honest, 268 honest drops). Clean unreviewed FOREVER pool = ~18 held moat-shaped P1 (**KFINTECH = CAMS-twin, run FIRST**, then TRENT, DABUR, GILLETTE, HAVELLS, ASTRAL, LALPATHLAB, METROPOLIS, VIJAYA, ZYDUSLIFE…) + **CDSL** + the new enumeration finds (**CMSINFO, HCG** [2-writer], INDGN, TATATECH, AXISCADES, GLENMARK, EMMBI, BAJAJCON…). KEY: **IGI & CAMS (your only FOREVERs) are both Vaibhav Tambade picks** — his reading-list is the best FOREVER-finder. Run P1 one-at-a-time via stock-onboarding-pipeline (vault = binding CIO). Full pool: `BACKLOG.md` + `SOURCE_AUDIT.md` §8.

**Monitoring:** watch the only IRR-beaters for a dip — PFC (buy<₹362), RECLTD (<₹300), NEWGEN (<₹400); and the FOREVER-in-waiting trio HUL/TITAN/NESTLE for a 30–70% correction. Verify NESTLEIND live price (col G) — was blank at grading.

## Historical Context (compacted)
Built June 2026. Began as an offline Substack→xlsx pick aggregation (v1, 7-factor + DCF) — now superseded. Remediated a 659-raw-note Munger/Buffett Obsidian vault from graph-health **F→A** (theme-link resolution, MOC hubs, synthesis bridges), then built a LanceDB hybrid RAG (BAAI/bge-small via fastembed) and **densified it L1–L5** (typed edges, 5,203 entity hubs, scope-tags, dedup) → Recall@10 1.0, graph A/100. Stood up an always-on **warm daemon** (:8077) and wired it as the binding CIO into stock onboarding. Reformed the ranking into the **v2 vault-aligned machinery**. Ran a multi-stage **writer-expansion hunt**: 11 Indian-investor Substacks vetted, ~104 picks machine-reviewed (each source-captured), ~57 WATCH published → **dashboard 67→124, ZERO forced buys**. Only IGI & CAMS remain FOREVER. **2026-06-16 hardening build (Phases 0–7):** put the project under git, fixed brain/sheet/skill tech-debt, regenerated the reconciliation, added a price-alert layer, and built the INR-accessible global/passive-base sleeve — all reviewed, the locked Action Dashboard never touched. Full memory: `~/.claude/projects/-Users-pw-invest/memory/`.

## Resume Protocol
If you are reading this at session start: brief the user with the North Star (1 line), the most recent Locked Decision, the top Open Question, the Pending Hand-off, and the Fork Checkpoint (if present). End with: "Continue from hand-off, or pivot?"
