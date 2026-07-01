---
note_type: reference
title: "Super-plan — make the daily news pull valuable to a one-man value AMC"
status: proposed
created: 2026-06-26
authors: "4-agent design panel (value-desk + macro-desk + loop-architect + data-engineer), synthesized"
---

# Make the Daily News Pull Extremely Valuable — Super-Plan

## The core reframe (what we're building)
The loop becomes a **smoke alarm with an inverted‑loudness DIGEST** — a new read‑only surface that sits *beside* the LOCKED dashboard and shouts about the two things value returns actually come from, while staying quiet about the market's daily chatter.

**Three hard rules carried from the existing system, unchanged:**
- The **LOCKED 🎯 Action Dashboard is never touched** by any new signal. All new output goes to a Markdown digest (+ optional new "📡 Signals" tab). The only writer to the dashboard stays the guarded `82_rerank_guard` earning‑power path.
- **IV stays earning‑power‑only + price‑independent.** Dislocation and macro are *price‑aware by design* but live in a **separate plane** — they never feed `80_estimate_iv`.
- **Never trade, never fabricate, maker≠checker, binding CIO unchanged.** New signals are advisory; grade changes still route through `71→82` or the human gate; dead sources degrade loudly.

**The principle in one line:** *what the market shouts about (flows, ratings, price action) goes quiet; what the market is silent about (a wonderful business on sale, a moat quietly eroding) goes loud.*

---

## The 4 new signal families

### ① BUY‑DISLOCATION — "wonderful business, now cheap" (the #1 missing signal)
Load‑bearing fact: `buy_below (col E) = iv_base × (1 − required_mos[conviction])`, and `required_mos = {5:10%, 4:15%, 3:25%, 2:40%, 1:55%}`. So **the conviction‑scaled margin of safety is already baked into buy_below** — `price ≤ buy_below` means the MoS is met *by construction*. Because IV is price‑independent, a crash moves nothing frozen; the dislocation is real and pre‑authorized the moment `G ≤ E`. Today it only whispers in one live cell on a 241‑row sheet. This makes it the headline.

**Firing rule (all AND‑ed):** `live_price ≤ buy_below` · `conviction ≥ 3` · `verdict ∈ {FOREVER,COMPOUND,WATCH}` (never AVOID) · fundamentals unchanged since grade · not a value‑trap.
**Tiers (reuse the existing col‑I bands):** 👀 WATCH (≤E×1.25) · 🟡 APPROACHING (≤E×1.10 → pre‑decide tranche size) · 🟢 ACT‑NOW (≤E, all guards pass → deploy the cash this was for) · 🔶 RE‑GRILL‑FIRST (cheap but a trap flag is live → re‑grill, don't buy the number).

### ② VALUE‑TRAP discriminator (what makes ① safe)
The price fall is identical for a bargain and a trap — the *only* separator is the fundamental‑delta join. **Intact vitals = BUY; deteriorating vitals = TRAP.** Block ① (downgrade to RE‑GRILL‑FIRST / VALUE_TRAP) if any of: ROIC down >~300bps since grade · gross/EBIT margin down materially · FCF‑conversion broken · leverage blowing out · a GOVERNANCE‑RED event since grade · a *down‑direction* earning‑power event since grade · stale grade (>90d) · `filter_4_management`/`filter_5_margin_of_safety` not a clean pass · an open erosion crack (§③). Needs an **at‑grade fundamentals snapshot** to compare "since grade" precisely.

### ③ SLOW EROSION — the decay the event‑detector structurally can't see
Moat/ROIC decay has *no headline* — "no event" is its signature, so the event‑gate never fires on it. Only a time‑series trend catches it. **Metrics per held / conviction≥3 name:** ROIC trend, gross & EBIT margin trend, FCF conversion (CFO/PAT), **incremental ROIC** (the compounding test), revenue‑growth quality, + a judgment‑only capital‑allocation scorecard (Outsiders lens). **Crack = streak + slope + delta‑vs‑3y‑avg together** (not one bad quarter): flag when ≥2 vitals crack, or ROIC collapses >500bps with a declining streak, or incremental ROIC turns negative while the firm keeps reinvesting. Tiers: WATCH_EROSION / EROSION / SEVERE_EROSION. A confirmed crack is the SELL mirror of ① and routes through the existing L2 path.

### ④ MACRO layer — a thermometer, never a forecast
Three jobs, each public‑data arithmetic (zero brain‑consult cost):
- **(a) IV‑regime context** — watches the inputs to `80_estimate_iv` (`RF=6.9%`, `ERP=5.5%`, `KE_FLOOR=11%`). 10yr G‑sec ±50bps (amber)/±100bps (red) vs model RF, repo, CPI band‑breach → a **re‑EXAMINE flag** naming the *category* to revisit (longest‑duration compounders + tight‑(Ke−g) banks). **Never an auto‑IV change** — a human edits the constants → normal L2 re‑rank.
- **(b) Market‑wide dislocation** ("blood in the streets" → hunt your watchlist): Nifty PE percentile (<25th), Buffett indicator (mcap/GDP), India VIX (>25 & >2× median), breadth (% >200DMA <20%), drawdown depth, FII net flows, AAA credit spread. Fire `hunt_now` when **≥3 trigger** (down‑weighted if mcap/GDP still >105%). Points you at your *existing* onboarding process — never names a stock.
- **(c) Sector‑cycle context** — commodity‑vs‑mid‑cycle, capacity utilization, credit‑cycle stage → feeds the cyclical/bank **normalized‑EPS** so they're not graded on peak/trough earnings (replaces `80`'s blind 0.80 spot‑haircut with a cycle‑aware anchor).

**Anti‑forecasting guardrails (Munger‑compliance contract):** no directional verbs (banned‑phrase lint: will/expect/forecast) · macro writes ONLY `macro_state.json` + digest lines, never IV/verdict/rank · never names a stock · percentile‑based (describes today), never level‑prediction · **symmetric on greed** — an expensive market only *suppresses* false buy‑alerts, never triggers a sell (we sell on thesis‑break, never on "market looks toppy") · cooldowns (re‑examine on regime shifts, not ticks) · degrade loudly.

---

## The harness — cadence tiers + the digest surface

| Tier | Cadence | What runs | Home |
|---|---|---|---|
| T0 Hygiene | daily 10:00 | L0 stamp + detect + ingest (`70`) | existing `73` |
| T1 Governance smoke | daily 10:00 | GOVERNANCE‑RED escalation (`71` RED path) | existing `73` |
| T2 Dislocation scan | daily 10:00 | price vs frozen buy_below + trap test → ①② | NEW stage in `73` (cheap, price‑only, no brain) |
| T2‑event Crossing | intraday (piggyback the 16:00 price run) | alert the moment a dislocation/RED crosses | NEW thin trigger on `44_price_alerts` |
| T3 Erosion drift | weekly (Mon) | diff fundamentals time series → ③ | NEW `com.invest.value-watch.plist` |
| T4 Thesis‑review prompt | quarterly | "re‑defend the thesis" prompt per FOREVER/COMPOUND/conv‑4+ | NEW (calendar‑gated) |
| T5 Macro‑regime | weekly | refresh `macro_state.json`, flag on regime *transition* | NEW plist |

**Detection is daily/cheap; attention is materiality‑gated** — this reconciles "daily pull" with "match cadence to the ~quarterly event‑rate." Weekly/quarterly work goes on a **separate LaunchAgent** so the daily cron stays cheap and never eats the 200k/day token budget.

**The inverted‑loudness DIGEST** (`DIGEST.md` + append‑only `value_digest.jsonl`, optional "📡 Signals" tab — never the dashboard), priority order:
1. 🟥 **Market‑wide dislocation** (rarest, most valuable) → 2. 🟩 **Wonderful business now cheap** → 3. 🟧 **Thesis erosion** → 4. 🟫 **Governance‑RED** → 5. ⬜ Earning‑power re‑grade (informational, sheet already moved) → 6. **silent**: stake deltas / ratings / price chatter.

**Boring‑day affirmation (required, doubles as a liveness heartbeat):**
> ✅ All clear. 241 names swept · 0 dislocations · 0 erosion cracks · governance quiet. Nearest opportunity: CAMS still +X% above its ₹273 buy‑below. *"It's waiting that helps you as an investor." — Munger*

Silence from the loop now means "healthy + boring," distinguishable from "loop died." Dedup/snooze (reuse `price_alert_state.json`): alert once on crossing, snooze while in‑zone, re‑alert only on re‑cross or a materially deeper move.

---

## The build (new scripts, numbered in the 70‑88 family; ~12–15 eng‑days)

| # | Script | Role | Effort |
|---|---|---|---|
| 84 | `84_fetch_fundamentals_timeseries.py` | fork `fetch_fundamentals_sweep` → multi‑period (yfinance already returns 5 annual/6 quarterly) + trends + erosion_flag → `fundamentals_timeseries.json` | M |
| 85 | `85_compute_dislocation.py` | join live price + frozen grade + erosion vitals + events → `dislocation_signals.json` (DISLOCATION/VALUE_TRAP/…); the trap discriminator + `_event_direction` | M |
| 86 | `86_fetch_macro_state.py` | India macro multi‑source → `macro_state.json` + rolling `macro_history.jsonl` (percentiles) | L (riskiest: external endpoints) |
| 87 | `87_build_digest.py` | assemble the Markdown digest from 84/85/86 + event_index | S |
| 88 | `88_write_signals_tab.mjs` | OPTIONAL new "📡 Signals" tab (new gid; dashboard never in range) | M |
| — | at‑grade hook | freeze `fundamentals_at_grade.json` on each re‑grade (into `71`) | S |
| — | `event_taxonomy.json` v1.4 | additive direction tags (up/down) for the trap test | S |

**Phasing:**
- **Phase 1 — MVP (~5d): 84 → 85 → 87 + at‑grade hook + taxonomy v1.4 + inverted‑loudness ordering + boring‑day affirmation.** This alone makes the loop *speak* about dislocation + erosion (the two silent things), reusing ~90% of existing infra. Highest value first.
- **Phase 2 (~5–6d): 86 macro pipeline** + wire the regime banner + `hunt_now` + the IV‑revisit prompt + sector‑cycle into the cyclical/bank re‑grade.
- **Phase 3 (~2d): 88 Signals tab + T2‑event crossing trigger + quarterly thesis‑review prompt + the weekly `value-watch` plist + optional screener.in fallback.**

**Integration invariants (verified against the code):** dislocation/erosion/macro never call `80_estimate_iv`, never enter the `82` path, never write the dashboard. `72` stays the independent checker (+ a digest self‑check: every alert has a dated source + a dossier‑grounded IV). Grade changes still go `71→82` or human gate. All `82` guarantees (backup/checksum/auto‑revert/Recall) untouched.

---

## What changes for you, day‑to‑day
- **Most days:** one green line — "all clear, nothing on sale, nothing eroding, here's the nearest opportunity + your cash." Boring = the strategy working.
- **A wonderful business falls into its buy zone:** the loudest line on the surface, with the MoS, the trap‑check result, and "deploy your pre‑decided tranche." The thing that was invisible becomes the headline.
- **A thesis starts to rot (no headline):** a weekly erosion flag on a name you hold, before any "event" — the SELL signal that today never fires.
- **The market panics:** a 🩸 "hunt your watchlist" banner — the rare Buffett window, surfaced.
- **Rates move materially:** a "re‑examine your discount‑rate assumptions on these names" nudge — never an auto‑re‑price.
- **Stake deltas / ratings / price chatter:** demoted to a silent dated note. The noise stops competing for your attention.

## Two housekeeping fixes the panel surfaced
1. `Agents/loop-engineering-architect.md` has **stale REQUIRED‑READS paths** (point to non‑existent dirs; the live corpus is `~/.claude/skills/loop-engineering/`) — fix so future loop dispatches load the corpus.
2. **Cadence drift:** `news-results-refresh/SKILL.md` says "~17:00 IST" but the live plist runs **10:00**; the price run is 16:00 (the T2‑event trigger should hang off it). Reconcile the stated cadence.

---

## Revision v2 — after binding-vault consult + public-API survey (2026-06-26)

### Binding Munger/Buffett vault verdict (7 scoped consults, real slugs, 0 generation)
**Right per the canon:** inverted-loudness (temperament), price-independent IV, slow-erosion as a *primary* monitorable (`[[avoid-low-or-declining-return-on-equity]]`), macro-as-thermometer, value-trap discriminator (`[[buy-quality-businesses-over-cheap-assets]]`).

**3 gaps to fix (priority order):**
1. **[#1 MISS] Portfolio-level opportunity-cost ledger.** Every signal today evaluates a stock *in isolation* (price vs its own buy_below). The canon deploys capital *relatively* — `[[compare-intrinsic-value-to-risk-free-alternative]]` + "add to your best existing idea." ADD a standing DIGEST section ranking all conviction≥3 names by discount-to-IV (price ÷ frozen IV) against the risk-free hurdle, so the line reads "your next rupee's best home today is ___, and here's how the rest of the book ranks behind it." Converts a per-name smoke alarm → a **capital-allocation compass**. For a one-man AMC deploying ~₹34.5L/yr into a concentrated book, this ranking *is* the job. **Promote into Phase 1** — it's cheap (a ranking over data we already have) and it's the canon's #1.
2. **Capital allocation as a FIRST-CLASS signal family** (not a sub-bullet of erosion). `[[capital-allocation-is-key]]`, `[[charge-cost-of-capital]]`. Track value-destructive M&A / buyback-above-IV / $1-retained-<-$1-created as a distinct event — it moves IV directly and is separate from moat erosion.
3. **Symmetric sell-gate + system inversion.** The canon sells RARELY, only on durable thesis-break, not metric-streaks (`[[patience-with-wonderful-businesses-pays]]`). A 2-vitals erosion crack must route through an explicit human "is the thesis actually broken, or just 1-2 soft quarters?" gate before any L2 demotion — the mirror of the RE-GRILL-FIRST buy gate. Add a one-time **pre-mortem/inversion on the alert system itself** (`[[inversion-and-avoiding-stupidity]]`): "how would a system that PRODUCES bad investor behavior look — where does ours resemble it?" Plus a **circle-of-competence exit flag** (`[[stick-to-understandable-investments]]`): when a signal shows a business has moved outside the circle → TOO_HARD/re-grill, not just a vitals number.

**Over-built — trim (the canon would drop as noise dressed as rigor):**
- §④b macro: collapse the 7-indicator "≥3 trigger" dashboard to **ONE composite extreme-dislocation flag.** None of it moves a business's IV; its only legitimate output is the rare "blood-in-the-streets, go hunt" banner.
- §① buy tiers: keep **ACT-NOW + RE-GRILL-FIRST + one APPROACHING**; drop the extra gradations (they generate looking-at-it activity vs the ~quarterly true event-rate; mild `[[avoid-activity-bias]]` tension).
- **DROP the T2-event intraday crossing trigger** — run the dislocation scan DAILY at most. Intraday precision buys a forever-holder nothing and courts the itch-to-act.

### Public-API survey verdict (data layer — the plan's assumptions are essentially right)
public-apis is US-centric: **0 Indian-equity-fundamentals APIs, 0 Indian-news APIs** (only 3 India entries total: mfapi.in, Razorpay-IFSC, SmartAPI). Concrete source decisions:
- **Lagging India macro → FRED** (apiKey, free, reliable): 10yr G-sec `INDIRLTLT01STM`, CPI `INDCPIALLMINMEI`, GDP. **Keyless cross-check/fallback: Econdb + DBnomics** (DBnomics re-serves RBI/MOSPI — likely home for the repo/WPI FRED lacks; verify series IDs first).
- **Market-microstructure macro** (Nifty PE+percentile, India VIX, mcap/GDP, FII/DII, AAA spread, breadth, repo) → **NO API EXISTS → keep the NSE/screener SCRAPE, built degrade-loudly.** Riskiest part of `86`; no API rescue.
- **Fundamentals → yfinance primary** (already returns 5y/6q); **Alpha Vantage thin per-name fallback only** (apiKey, ~25/day, unreliable India). No clean free official Indian-fundamentals API.
- **News → INDmoney + screener.in primary; NewsData.io optional breadth** (apiKey, `country=IN`, but dev-tier/throttled/headline-only). No reliable free Indian-equity-news API.
- **FX → optional keyless Frankfurter / exchangerate.host** for INR/USD.
- **NEVER wire a broker API (SmartAPI/Kite/Breeze) into the cron** — interactive per-session 2FA/TOTP. The GOOGLEFINANCE/yfinance path correctly avoids this.

### Net revised shape
Phase 1 = dislocation + erosion + digest **+ the opportunity-cost ledger** (promoted in). Phase 2 = macro (collapsed to one flag) + **capital-allocation events** + the rate-regime nudge. Phase 3 = Signals tab + quarterly thesis prompt (no intraday). Data sources locked per the survey; sell-side gets a symmetric human gate.
