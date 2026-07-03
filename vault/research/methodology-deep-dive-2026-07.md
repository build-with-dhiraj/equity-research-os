---
note_type: reference
title: "Methodology Deep-Dive — finance skills, director board, desk content, and a live Obsidian-tooling audit (PW-27 addendum)"
status: reviewed
created: 2026-07-03
authors: "4 deep-dive lenses (finance-skill-content, director-board-construction, desk-note-content, obsidian-tooling-live) + 1 independent re-reviewer — all claude-opus-4-8"
companion_to: "cto-cio-system-review-2026-07.md"
---

# Methodology Deep-Dive (PW-27 addendum)

A decision-grade addendum for the founder, companion to the earlier **[[cto-cio-system-review-2026-07]]** (PW-5's 5-lens system review). That brief audited the "Paise se Paisa" system across code & architecture, vault methodology, the live sheet, the onboarding↔news seam, and productization reality — but its methodology-vault lens only sampled `desk/` for *reachability* (whether an automated grade path could reach it). This addendum goes where PW-5 never did: it runs **four different lenses** and reads for *content quality and construction*, not just wiring —

1. a content-quality + wiring audit of the **8 custom finance skills** (`forensic-accounting-redflags`, `moat-analysis`, `capital-allocation-judge`, `valuation-dcf-longrunway`, `bank-valuation`, `decision-journal`, `portfolio-sizing`, `etf-reit-onboarding`);
2. a construction audit of the **56-director "democratic board"** — is it a real deliberative panel, and is the advisory-only claim actually true in code;
3. a content-quality **deep-read of the `vault/desk/`** knowledge notes (the analyst-desk atomics), grading each of the 8 roles;
4. a **live, tool-verified** audit that ran the founder's own four Obsidian audit skills (`obsidian-brain-eval`, `obsidian-graph-auditor`, `obsidian-vault-architect`, `obsidian-orphan-rescue`) against the real vault, read-only.

Everything here is transcribed faithfully from that run — every `file:line` citation, every number, and every quote is the readers' own. Nothing is softened, invented, or dropped. Where a finding *refutes* a prior belief (including one PW-5 carried forward), it is called out.

> [!warning] Corrections to prior beliefs (read this first)
> Three things the memory / prior sessions believed that this deep-dive proves false:
> 1. **Retrieval Recall@10 was never actually `1.0`.** The live `obsidian-brain-eval` run measures **0.9500** on the easy 40-question gold-set (PASS) and **0.6400** on the harder 25-question SCOPED gold-set (**FAIL**, below the 0.85 floor) — never the "1.0" the memory records. Graph topology *does* still grade A/100; the retrieval half of the "Recall@10 1.0 / graph A/100" memory claim was overstated.
> 2. **`--role` was never a working CLI flag.** Full git-history check of `32_consult_brain.py`: `add_argument("--role"...)` **never existed in any commit**. The `_role_admits()` function (commit `218a9fd4`) was built but the CLI flag the skills call was never wired. This is a half-shipped feature from day one — not a regression to revert — despite an older memory implying `--role` once worked.
> 3. **The vault is NOT thin on bank valuation.** PW-5's methodology lens flagged `banks/` as "admittedly thin"; the content deep-read *refutes* that — the 4 bank notes correctly carry the equity-side method (deposit-float, through-cycle provisioning, regulatory-capital reinvestment ceiling, re-rating skepticism) and explicitly state why FCFF/long-runway DCF breaks for a lender. The real, **narrower** gap is InvIT/REIT (no NDCF/yield note) and insurers (no embedded-value/VNB note) — entirely absent.

---

## 1. Finance-Skill Content + Wiring Audit

**Summary.** These 8 skills are genuinely well-built and, for 7 of 8, correctly wired into `stock-onboarding-pipeline` at the right stages — this is **not** a repeat of the PW-5 "architecturally unreachable" finding. The pipeline has an explicit FINANCE-DESK SPECIALISTS table (`SKILL.md:114–128`) mapping each specialist to its stage. The financial methodology is high-quality, non-generic, and philosophically consistent with the binding Munger/Buffett CIO. The one real shippable problem is a **runtime wiring bug**: 4 skills issue `32_consult_brain.py` commands with a `--role` flag the script does not accept (crashes with "unrecognized arguments"), and `valuation-dcf-longrunway` additionally passes an invalid `--step moat`. `bank-valuation` is worst-hit because it declares `--role banks` a mandatory "load-bearing hard rule," so an agent following it literally crashes at STEP 0 before producing a single bank IV. `etf-reit-onboarding` is intentionally **NOT** wired into the stock pipeline (it's the standalone fund-side sibling), so its absence is by-design, not orphaning.

| Skill | Content verdict | Wired into stock pipeline? | `--role` bug? |
|---|---|---|---|
| `forensic-accounting-redflags` | Strong India-specific governance gate (9 dimensions, CLEAN/CAUTION/RED); best-integrated | Yes (Stage 1 gate) | No |
| `moat-analysis` | Excellent 7-source taxonomy + durability test | Yes (Stage 3) | `--role moat` appears but flagged advisory-only known-gap; no hard crash |
| `capital-allocation-judge` | Rigorous 6-axis Thorndike *Outsiders* scorecard | Yes (Stage 3) | Correctly warns "do NOT lead with `--role capital-allocation`" |
| `valuation-dcf-longrunway` | Sound multi-stage DCF for compounders; false-precision veto standout | Yes (Stage 3 & 4) | **BUG:** line 51 `--step moat` invalid AND `--role moat` unrecognized |
| `bank-valuation` | Correct Damodaran equity-side method (justified-P/B, FCFE, Ke); fills a real vault hole | Yes (Stage 3 & 4; also `80_estimate_iv.py`) | **MOST-BROKEN:** makes `--role banks` a MANDATORY "load-bearing hard rule" (lines 20, 33, 108) that crashes `32_consult_brain.py` |
| `decision-journal` | Thoughtful process-vs-outcome / resulting / pre-mortem instrumentation | Yes (Stage 4) | Command-clean |
| `portfolio-sizing` | Kelly/half-Kelly + conviction ceilings + catastrophic-loss override for col M | Yes (Stage 4, col-M) | Mentions `--role sizing` only to say it'll miss canon math — advisory, sidesteps bug |
| `etf-reit-onboarding` | Full fund-side mirror pipeline for ETFs/REITs/InvITs | **No — BY DESIGN** (never referenced in either master skill; publishes to 🌍 tab, "LOCKED Action Dashboard is NEVER touched") | n/a |

**Findings (ranked).**

1. **[HIGH] `bank-valuation` mandates `--role banks`, which crashes `32_consult_brain.py`.** The argparse only defines `--company/--model/--step/--entities/--corpus/--k/--json/--json-out`; the smoke test confirms `error: unrecognized arguments: --role banks`. `_role_admits()` exists internally (line 317) but was never exposed on the CLI the skills call — it lives only on the separate `grill_query.py:212`. **Fix:** either add `--role` to `32_consult_brain.py` argparse and wire it, or rewrite the 4 skills to drop `--role`.
2. **[HIGH] `valuation-dcf-longrunway` line 51 passes `--step moat`** (invalid; valid is `--step conviction`) **AND `--role moat`.** One-line doc fix.
3. **[MEDIUM] `--role` is referenced inconsistently across the skills:** `bank-valuation` / `valuation-dcf-longrunway` *command* it; `capital-allocation-judge` / `portfolio-sizing` / `moat-analysis` *warn against* it. Latent authoring-era drift.
4. **[LOW] `etf-reit-onboarding` is never named in either master skill** — confirmed BY DESIGN (`73_refresh_held_universe.py:23` documents ETF/REIT as handled by the separate pipeline). Worth a one-line cross-link for discoverability, not a bug.
5. **[INFO] All 8 skills + the pipeline share mtime Jun 29 16:45** (one authoring batch, no version-skew from the v2 rubric they target).

No philosophy contradictions were found anywhere.

**Git-history follow-up** (done after this lens): the full git history of `32_consult_brain.py` was checked — `add_argument("--role"...)` **never existed in any commit**. The `_role_admits()` function (commit `218a9fd4`) was built but the CLI flag was never wired. This is **not a regression to revert** — it is a half-shipped feature from day one.

**Ticket-worthy items:**
- **PW-28** [human-in-loop → agent-ok] — fix the `--role`/`--step` bugs + decide the canonical `--role` stance.
- **PW-29** [agent-ok] — a skill-command smoke test guarding against argparse drift.

---

## 2. Director-Board Construction Audit

**Summary.** The board is a real, structurally diverse **56-persona roster** (2 mentors, 31 named perspectives, 15 canon texts, 8 desk seats, 1 rules-based Wealth Compass — `board_directors.json`) but **NOT a real deliberative panel**. No director runs an LLM consult — each "vote" is keyword-regex matching (`SELL_KW`/`HOLD_KW`/`DEFER_KW`/`TRIM_KW`) against the top-3 retrieved atomics from that director's own vault folder (`board_vote.py:25-40,177-213`). Signal independence is weak-to-moderate: **16 of 55** directors have ≤4 markdown notes (some just 3), voting at equal weight alongside Munger's 1,179-note corpus. The "advisory-only" claim is **TRUE, verified against current code**: no board path vetoes, flips, or blocks a col-N verdict or rank (traced through `79_publish_col_n.py`, `78_verify_dashboard_why.py`, `77_synthesize_dashboard_why.py`, `71_refresh_orchestrator.py`, `72_verify_refresh.py` — all five confirm advisory-only, quoting 79's own comment "BOARD_UNALIGNED... NO LONGER a publish veto"). The board's own cached decisions are stale (frozen 2026-06-20) and the full 56-director run is **not wired into the daily loop** — the loop only reads the frozen cache plus a cheap 3-director live panel (`coln_director_panel.py`).

**Advisory-only verification** (consumer | what a contradiction does | blocks verdict/col-N/rank?):

| Consumer | What a board contradiction does | Blocks? |
|---|---|---|
| `79_publish_col_n.py` (publisher) | Nothing; explicitly retained "but NO LONGER a publish veto" | **NO** |
| `78_verify_dashboard_why.py` (checker) | Records in `board_contradictions`; "no `fails.append` here" | **NO** |
| `77_synthesize_dashboard_why.py` (maker) | Appends "board" to `needs_review[]`; print-only counter | **NO** |
| `71_refresh_orchestrator.py` (IV-event re-grade) | Sets `needs_review=True`, routes to `pending_reviews/` for HUMAN review | **NO** auto-override, human-gated |
| `72_verify_refresh.py` (checker) | Gates loop "done-ness" of an already-human-gated proposal, not any published verdict | **NO** |

**Findings (ranked).**

1. **Directors don't reason — they regex-match.** "56 independent perspectives" overstates the signal. A director voting HOLD means "the top-3 retrieved chunks contained words like hold/forever/moat/quality," not real reasoning.
2. **16 of 55 vault-backed directors have ≤4 notes** — their vote is near-noise, yet carries the same one-vote weight as Munger's 1,179-note corpus.
3. **The board cache is stale (2026-06-20) and the full board is unscheduled** — `73_refresh_cycle.sh` never calls `run_democratic_board.py` / `aggregate_democratic_votes.py`. The loop reads a frozen cache plus a 3-director live panel.
4. **The founder's 14-row 2026-06-26 adjudication (`board_contradiction_adjudication.json`) is inert data** — zero code consumers anywhere in the repo. GODREJIND's re-derived NAV wasn't fully synced (col-E buy-below should be ₹554, col-H sell ₹1,421; Deep-Ranking col-D prose still says "₹786 / MoS -42.8%" — the file's own note flags this as "known_carry_staleness").
5. **Terminology drift: "56-director board" vs what actually runs.** `run_democratic_board.py` only votes tickers with `sell_pct>0` from a sell-sweep subset, never the full ~243 dashboard; new/unvoted names get a 3-director panel (Munger + Buffett + one model-matched perspective), not 56.

**Ticket-worthy items:**
- **PW-30** — scheduling/scope decision, thin-director gating, honest naming, and an advisory-only regression test.
- **PW-31** — sync or retire the stale GODREJIND cells.

---

## 3. Desk-Note Content-Quality Deep Read

**Summary.** `vault/desk/` is **30 atomic notes across 8 analyst roles** (banks / behavioral / capital-allocation / forensic / moat / primary-research / sizing / valuation). Contrary to the PW-5 "admittedly thin" flag, `banks/` is genuinely good, **NOT thin**: 4 notes correctly capture the equity-side bank-valuation method (deposit-float, through-cycle provisioning, regulatory-capital reinvestment ceiling, re-rating skepticism) and explicitly state why FCFF/long-runway DCF breaks for a lender. Content quality is high and unusually well-grounded: every note carries a "Source basis:" line tracing its claim to a real, verifiable mentor/canon/perspective atom (**119/124 wikilink targets resolved**). Claims are specific synthesis-level heuristics, not generic filler. Ranked best-to-worst (narrow spread, no weak role): **banks ≈ sizing ≈ valuation (strong) > forensic ≈ moat ≈ behavioral (strong) > capital-allocation ≈ primary-research (adequate)**. The two real defects are structural, not substantive: (1) all 31 notes cite a **phantom** `source_note: [[grilling-exercise-2026-06-17]]` that does not exist as a file; (2) all 31 are frozen at `status: draft`, never promoted to `reviewed` — exactly the mistake-fix #2 that `vault/CLAUDE.md:211` warns against.

| Role | Notes | Verdict | Example claim |
|---|---|---|---|
| banks | 4 | strong | "the forensic evergreening/under-provisioning screen must run BEFORE you normalize credit cost to mid-cycle" (`normalize-bank-provisioning-through-cycle.md:25`) |
| sizing | 4 | strong | "haircut the Kelly-implied size by an illiquidity-and-impairment factor (thin float, circuit filters, promoter pledge)" (`india-liquidity-haircut-on-kelly-size.md:24`) |
| valuation | 4 | strong | "the window length is a moat verdict, not a valuation input, and must be capped because even dominant moats erode" (`runway-length-equals-moat-durability.md:23`) |
| forensic | 4 | strong | "every forensic FLAG or HARD-FAIL must be written into the decision journal as an immutable kill-criterion" (`a-forensic-flag-must-become-an-immutable-kill-criterion.md:23`) |
| moat | 4 | strong | "if the financial signature is absent, weak, or only recently improving, the moat is narrative until proven" (`narrative-moat-fails-the-financial-signature-test.md:23`) |
| behavioral | 4 | strong | "the FOREVER tag is itself a behavioral hazard... a FOREVER holding must be periodically RE-decided as if it were a fresh purchase" (`forever-label-as-commitment-trap.md:25`) |
| capital-allocation | 3 (one fewer than every other role) | adequate | "the scorecard's bias toward visible reinvestment/buybacks can invert the grade" (`capital-light-vs-capital-heavy-allocation-is-not-a-style-score.md:24`) |
| primary-research | 4 | adequate, least differentiated | 3 notes circle the same contrarian-sentiment idea with heavy overlap |

**Findings (ranked).**

- **F1: every desk note's `source_note` back-reference is broken** — all 31 cite `[[grilling-exercise-2026-06-17]]`, which does not exist anywhere. The prose "Source basis:" lines DO resolve to real atoms (10/10 sampled verified) — only the machine-readable field dangles.
- **F2: all 31 notes are frozen at `status: draft`** (created 2026-06-17, never touched since) — verbatim mistake-fix #2 in `vault/CLAUDE.md:211`.
- **F3: `banks/` is NOT thin** — PW-5's flag is half-right / half-stale. Bank valuation methods ARE present and correct. The real, narrower gap is **InvIT/REIT** (no NDCF/yield-based valuation note) and **insurers** (no embedded-value/VNB note) — entirely absent.
- **F4: only 3 of 124 desk wikilink targets point to another desk note** — the 8 roles read as one coherent voice in prose but graph as near-silos; ~10 explicit prose bridges (e.g. "the forensic bridge of the moat call") were never converted to real wikilinks.
- **F5: `primary-research` has internal redundancy** (3 notes restate the same contrarian-sentiment idea); `capital-allocation` is one note short of every other role. No internal contradictions were found anywhere across all 30 notes.

**Non-findings (explicitly checked, refuted):** no staleness (no note references an outdated regime/regulation); no generic filler (every note has a specific operative rule, numeric thresholds in 6/30). Full philosophy alignment: zero contradictions with the binding CIO; desk claims map 1:1 onto the onboarding SKILL's step→lens map.

**Ticket-worthy items:**
- **PW-32** — graph hygiene: phantom `source_note`, wikilink bridges, dangling links.
- **PW-33** — promote `draft` → `reviewed`.
- **PW-34** — add InvIT/REIT + insurer desk notes (the real gap).

---

## 4. Live, Tool-Verified Obsidian Architecture Audit

**Summary.** Running the founder's own four skills against the real vault produced a materially more honest picture than prose or prior-session memory would have. The prior "Recall@10 1.0 / graph A/100" memory claim is **half-right and half-wrong.** Graph topology genuinely grades **A, 100/100** (fresh run) — but retrieval Recall@10 is **0.95** on the easy 40-question gold-set and only **0.64 (FAIL)** on the harder 25-question SCOPED gold-set, never the "1.0" the memory claimed. The tools independently corroborated PW-26's two hand-found problems (`positions/` silo, `_index.md` count-drift) with exact numbers, and added a third the manual review didn't quantify: retrieval quality falls off a cliff on paraphrased / deep-atomic queries — exactly the query shape the binding CIO gets asked. Net: the vault's graph is excellent; its retrieval is good-but-not-bulletproof and was being over-reported.

> [!note] Safety log
> `git status --short -- vault/` was clean BEFORE, clean after EVERY one of the 4 skill invocations, and clean at the FINAL check. **Zero vault files mutated. No reverts needed.** All output artifacts were routed to scratchpad, never the vault.

**Per-skill results:**

1. **`obsidian-graph-auditor` — TRUSTWORTHY, COMPLETE.** 9,081 notes, 104,042 edges, link density 11.46 (A), orphans 5 (0.06%, A), near-orphans 196 (2.16%, A), connected ≥2 96.44% (A), frontmatter-wikilink adoption 98.01% (A), top-hub `berkshire-hathaway` edge-share 0.77% (A), Louvain modularity 0.4509 (A), 22 communities. **OVERALL GRADE A, SCORE 100.00/100.**
2. **`obsidian-brain-eval` — TRUSTWORTHY** (hybrid backend); **INCOMPLETE** (BM25 baseline blocked, `ModuleNotFoundError: rank_bm25`, venv has no pip). 40q gold-set: **Recall@10 = 0.9500 (38/40), PASS** — 2 misses (`customer-love-as-moat.md`, `stocks-are-businesses.md`). SCOPED 25q gold-set: **Recall@10 = 0.6400 (16/25), BELOW 0.85 — FAIL.** 9 misses, all deep atomic / raw Munger/Buffett notes (`moats-in-commodity-businesses`, `conservative-insurance-reserving`, owner-earnings filter, GEICO evaluation, etc.). LanceDB table: 3,563 rows, gold-set 0/40 stale.
3. **`obsidian-vault-architect` — TRUSTWORTHY as methodology; CONFIRMS PW-26 + adds one.** Independently surfaced (from first principles, without seeing PW-26 first) BOTH the `positions/` orphaning (anti-pattern #7, "dead-end classification" — confirmed by hand: `positions/{RELIANCE,TRENT,IKS,WAAREERTL}.md` have 0 inbound backlinks) AND the `_index.md` count-drift (anti-pattern #1 — confirmed: `charlie-munger/_index.md` claims "272 raw + 2 atomic" vs 1,179 actual; `warren-buffett/_index.md` claims "300 raw + 5 atomic" vs 1,327 actual, ~4.3x drift, stamped `last_updated 2026-06-09`, self-described as "regenerated on milestone events, NOT auto-rebuilt"). Additional finding: its Phase-5 gate (Recall@10 target ≥0.85 overall AND on the formerly-orphaned subset) is the lens that flags the scoped-recall FAIL as a real regression signal, not a curiosity. Clean bill on two anti-patterns: no pipeline-state-in-frontmatter; positions notes correctly use frontmatter wikilinks (schema discipline intact, the problem is purely inbound-link absence).
4. **`obsidian-orphan-rescue` — TRUSTWORTHY** (diagnostic mode found + honored); read-only run achieved via the documented `--dry-run` flag ("Report-only. Writes nothing. SAFE to run on a real vault"). `resolve` mode: alias table 5,208 hubs / 5,150 entries (54 collisions); scanned 3,766 source notes; residual occurrences = 0 (every plain-string entity/topic reference already resolves to an existing wikilink hub). `anchor` mode: orphan candidates = 4, 0 thin-skipped, 0 anchored, 0 below-floor. Combined with graph-auditor's 5 deg-0 orphans, the true-orphan population is ~4-5 notes out of 9,081.

**Findings (ranked).**

1. **Retrieval fails on hard/paraphrased queries (Recall@10 = 0.64 scoped, FAIL)** — exactly the query shape the binding CIO answers at consult / onboarding time. **Fix:** add reranking (misses drift to ranks 7-10 where present) and/or re-embed the missed atomic notes.
2. **Prior-session metrics in memory were overstated** (graph A/100 matches; Recall claimed "1.0", actually 0.95 / 0.64).
3. **`_index.md` mentor counts ~4.3x stale** (`charlie-munger` 274 claimed vs 1,179 actual; `warren-buffett` 305 vs 1,327).
4. **`positions/` is a 20-note silo with 0 inbound links** (RELIANCE / TRENT / IKS / WAAREERTL each confirmed 0 backlinks).
5. **The 4 skills aren't installed as CLIs; the venv has no pip** — the BM25 baseline (the skill's own "beat BM25 or you're wrong" methodology gate) has never actually been run.

**Ticket-worthy items:**
- **PW-35** — install CLIs + restore pip.
- **PW-36** — lift scoped Recall@10 to ≥0.85.
- The `positions/`/`_index` findings were filed as a **refinement comment on the EXISTING ticket PW-26** (not a new ticket, since PW-26 already covers this from a prior hand-review — this lens just tool-confirmed it with exact numbers).

---

## Net Assessment

Across all four lenses, one honest one-line verdict holds: **the finance methodology is strong and mostly well-wired; the governance layer is more theater than panel but safely inert; and the vault's technical infrastructure has an excellent graph but an overstated retrieval score that needs fixing before it's trustworthy for the harder queries the system actually asks.** The 8 finance skills and the 30 desk notes are genuine, specific, philosophy-consistent methodology — 7 of 8 skills correctly wired, `banks/` refuted as "thin," the only real skill defect a half-shipped `--role` flag that crashes 4 consults (PW-28/29) and two structural desk-hygiene fixes (PW-32/33) plus the narrower InvIT/insurer gap (PW-34). The 56-director board is real as a roster but not as a deliberation — it regex-matches rather than reasons, 16 of 55 seats are near-noise, the full board isn't even scheduled, and the founder's own adjudication sits inert — yet its advisory-only claim is TRUE in code, so it is safe theater, not a live risk (PW-30/31). And the live tool run is the sharpest correction: the graph is genuinely A/100, but scoped Recall@10 is 0.64, not the 1.0 memory recorded, and it fails on precisely the deep-atomic CIO queries that matter most — the recall fix (PW-35/36) is the one item here that gates trustworthiness rather than merely tidiness.

---

## Provenance

- **Date:** 2026-07-03
- **Lenses:** 4 deep-dive readers (finance-skills, director-board, desk-content, obsidian-tooling) + 1 independent PW-20-style re-review — all `claude-opus-4-8`.
- **Cost:** ~560k subagent tokens across the 5.
- **Companion to:** `cto-cio-system-review-2026-07.md` (PW-5).
- **Write-back:** findings were written back to the Linear project "Invest OS — Productize to Firm" as **PW-28 … PW-36** plus refinement comments on PW-26.
