# Portfolio Rebalance Session — 9 June 2026

> **Purpose of this file**: Complete reference document of the equity-portfolio rebalance done on
> 9 June 2026. Designed so future-self (in a new Cursor chat, Claude Code session, or just reading
> later) can immediately:
> 1. Understand what was done and why
> 2. See exactly what was sold and what's still held
> 3. Re-evaluate any sold stock if it becomes interesting again
> 4. Reuse the frameworks and skill pipelines we built

---

## 0. TL;DR

- **Starting book**: 116 Indian-stock positions, Rs 11.91 L value (out of Rs 24.64 L net worth)
- **Trades executed**: 21 sells / 5 partial trims = **21 confirmed trades** (3 borderline names held)
- **Capital freed**: ~Rs 1.55 lakh (went into Liquid bucket)
- **Net realised P&L**: **+Rs 54,920** (Rs 60,492 gains − Rs 5,572 losses)
- **End book**: 100 IND_STOCK positions (89 direct stocks + 11 ETFs), cleaner concentration
- **Top 3 holdings now**: IKS (Rs 1.15 L) · IGI (Rs 1.12 L) · Titagarh (Rs 64 K)
- **Net worth before**: Rs 24,63,704 → **after**: Rs 24,71,040 (small uptick from realised gains)

---

## 1. Where We Started

### 1.1 Initial book (as of session start, 9 Jun 2026 morning)

| Asset class | Invested | Current value | P&L | % of net worth |
|---|---:|---:|---:|---:|
| Indian stocks (incl. ETFs) | Rs 10,94,409 | **Rs 11,90,979** | +Rs 96,570 (+8.8%) | 48.3% |
| Mutual funds | Rs 8,88,656 | Rs 9,29,906 | +Rs 41,250 (+4.6%) | 37.7% |
| EPF | Rs 2,72,709 | Rs 2,72,709 | 0 | 11.1% |
| Savings/Liquid | Rs 50,078 | Rs 50,078 | 0 | 2.0% |
| Bonds | Rs 20,000 | Rs 20,032 | +Rs 32 | 0.8% |
| **Total** | **Rs 23,25,852** | **Rs 24,63,704** | **+Rs 1,37,852 (+5.9%)** | 100% |

### 1.2 Direct-stock book composition (116 positions)

Segmented by current value:

| Tier | Positions | Total value | % of stock book |
|---|---:|---:|---:|
| **Tier 1** (≥ Rs 10K each) | 21 | Rs 7,85,347 | 78.3% |
| **Tier 2** (Rs 2-10K each) | 34 | Rs 1,66,444 | 16.6% |
| **Tier 3** (< Rs 2K each — noise/trackers) | 50 | Rs 50,824 | 5.1% |
| ETFs/REITs/Trusts (separate) | 11 | Rs 1,88,364 | — |

### 1.3 Key portfolio characteristics

- **Position fragmentation**: 105 direct-stock positions averaging ~Rs 9,500 each
- **50 positions under Rs 2,000** — bookmarks rather than positions
- **Sector tilts**: Financial Services 15%, Industrials 13%, Healthcare 13%, Technology 12%, Basic Materials 9%
- **Market cap tilt**: Small Cap 52%, Large 24%, Mid 14%, Others 10%

---

## 2. The Approach — What We Actually Did

This was an 8-round iterative decision process. Each round refined or stress-tested the previous one.

### Round 1 — Connect IndMoney MCP + Portfolio inventory

- Set up **IndMoney MCP** (https://mcp.indmoney.com/mcp) — registered for both:
  - Claude Code project scope: `/Users/Dhiraj/dev/invest/.mcp.json`
  - Cursor project scope: `/Users/Dhiraj/dev/invest/.cursor/mcp.json`
- OAuth completed via Cursor UI; 14 IndMoney tools became available
- Pulled `networth_snapshot` + `networth_holdings(IND_STOCK/MF/US_STOCK)`
- Cross-referenced top-25 Substack picks vs holdings (11 of 25 owned)

### Round 2 — Full Tier-1 principles + valuation

- Applied **7-factor stock-pick-ranker rubric** to all 21 Tier-1 holdings
- Enriched 18 missing names from Screener via subagent (saved to `extracted/enriched/batch_8_holdings.json`)
- Wrote scores to `extracted/_holdings_principles_scores.json`
- **Book-value-weighted principles score: 67.9 / 100** (vs Substack top-25 avg 70.3)

### Round 3 — Initial sell list (no entry-price lens)

- Identified 24 names to sell across 3 buckets:
  - **A: Overpriced** like STLTECH (8 names)
  - **B: Dead money** that won't compound (6 names)
  - **C: Noise/broken** positions (10 names)
- Projected: Rs 2.31 L freed, +Rs 58,041 realised

### Round 4 — STLTECH deep-research (regret-minimax)

User pushed back on STLTECH (+435%). I ran a **4-parallel-subagent deep-research** + DCF:

| Subagent | Scope | Output |
|---|---|---|
| Subagent A | Q4 FY26 + management commentary + SEBI clarification | $1.11B hyperscaler deal locked Mar-29; 6th consecutive margin-expansion qtr |
| Subagent B | Industry / OFC pricing / peer landscape | OFC pricing 5× off May-25 trough; STLTECH share 12%→8% but tech-leadership intact |
| Subagent C | Financial history FY18-26 + Vedanta governance | FY26 first pure-play optical year (Invenia demerged Apr-25); 8y median OPM 15%, ROCE 11.5% |
| Subagent D | Reddit / Substack / broker views | Broker median Rs 300 (−51%), only CLSA bullish at Rs 655; CRISIL Negative outlook |

Plus: forward DCF (4 scenarios) + reverse-DCF + regret-minimax position-sizing math.

**Outcome**: Reduced STLTECH from "sell all" to **sell 70 of 110** (regret-minimum action).

### Round 5 — Apply same framework to all 24 names

Dispatched **6 parallel deep-research subagents** for the remaining major candidates:

| Subagent | Stocks covered | Key finding |
|---|---|---|
| Wagons | Titagarh + JWL | Titagarh has dense 18-24mo catalyst stack — moved to HOLD; JWL confirmed sell |
| Tata Comm + Indus | TATACOMM, INDUSTOWER | TATACOMM trim 50% confirmed; Indus full exit confirmed |
| Eternal | Zomato/Blinkit | Blinkit HIT EBITDA BREAKEVEN Q4 FY26 — moved to HOLD partial |
| Angel One | ANGELONE | Trim 50% confirmed; Groww has overtaken on user base |
| Defense parabolics | MTAR + Netweb | MTAR confirmed sell (Bloom 60-70% concentration); Netweb borderline |
| Cyclical/mature | Laurus + Coal India + Castrol + KRBL | Laurus sell more (consensus TP below CMP); KRBL → HOLD until Jul-8 court catalyst |

**Outcome**: 3 names moved from SELL → HOLD (Titagarh, Eternal mostly, KRBL); 1 moved to SELL MORE (Laurus).

### Round 6 — User pushback on JWL/TATACOMM + loser triage

User asked to re-evaluate JWL/TATACOMM bull cases + triage big-loss positions. **2 parallel subagents**:

| Subagent | Scope | Finding |
|---|---|---|
| JWL stress test | Steelman the bull case | Global partner promised 10mo, undelivered; Nuvama's MRVC shortlist excludes JWL; Titagarh is better play. **SELL confirmed** |
| Loser triage (16 names) | Structural decline vs cyclical trough | **4 of my premises were factually wrong**: AWL (Adani EXITED, Wilmar sole promoter), Paradeep (already turning, PAT +50%), Lemon Tree ("best year in history"), RVNL (cyclical not structural). ONE new exit: **Shree Renuka Sugars** (negative net worth Rs −1,675 cr) |

**Outcome**: 4 names came OFF sell list; 1 added; TATACOMM trim reduced from 50% → 30%.

### Round 7 — Entry-price (buffer) lens

User asked: was I considering avg cost / entry price in the decision?  
**Answer**: realised-P&L numbers used avg cost; the sell/hold decision itself was forward-looking (FV vs CMP).

Added **buffer % column** for every position. Findings:
- HUGE buffer (>100%): STLTECH +435%, MTAR +308%
- BIG (40-100%): Laurus +82%, South Indian Bank +46%, Angel One +44%
- MODERATE (15-40%): TATACOMM +38%, Netweb +35%, BoM +33%, JP Power +22%, Coal India +22%
- THIN (0-15%): Indus +5%, Ashiana +3%
- LOSS (negative): 12 names

**Result**: Buffer analysis validated the sell logic — no changes to the list. But clarified that high-buffer sells are "safe" (even worst-case still in profit vs entry).

### Round 8 — Buffett/Munger 5-filter test

Applied 5 value-investing filters per name:

1. **Circle of competence** (do I understand it?)
2. **Durable moat** (10+ year competitive advantage?)
3. **ROIC × reinvestment runway** (high return on capital, deployable for years?)
4. **Honest & able management**
5. **Margin of safety at CMP**

**Finding**: 21 of 24 sells fail multiple filters → confirmed sell.  
**3 borderlines pass Buffett filters but are too small** (Castrol India, Coal India, Bikaji Foods) — user has a choice: sell to clean up OR size up to where it matters (≥ Rs 20K each).

### Round 9 — Execution

User executed 21 of 24 trades. The 3 borderlines (Castrol, Coal India, Bikaji) were intentionally kept.

---

## 3. Frameworks & Models Used

### 3.1 The 7-Factor Principles Rubric (`stock-pick-ranker` skill)

Each stock scored 1-5 (0.5 steps) on:

| Factor | Weight | What it measures | Source/Lineage |
|---|---:|---|---|
| **F1 Moat & Position** | 0.20 | Monopoly, certification, switching costs, regulatory barrier | Dhandho, Munger, Buffett |
| **F3 Capital Efficiency** | 0.20 | ROCE/ROE — 5 = ≥25-30%, 1 = <8% | Buffett quality, Greenblatt ROIC |
| **F2 Margin of Safety** | 0.15 | Price vs quality (PE, normalised); blended with valuation read | Graham, Marks, Greenblatt earnings-yield |
| **F4 Antifragility** | 0.15 | Net cash → 5; D/E >1 → 1; banks: CAR + GNPA | Taleb, Buffett-Guerin, Piotroski leverage |
| **F6 Management** | 0.10 | Owner-operator, promoter holding, zero pledge | Buffett integrity, Taleb skin-in-game |
| **F5 Asymmetry** | 0.10 | 5x/10x upside with limited downside | Taleb convexity, Dhandho "heads I win" |
| **F7 Convergence** | 0.10 | Multiple stacking tailwinds + variant perception | Munger Lollapalooza, Marks 2nd-level |

Score: `principles_score (0-100) = 20 × Σ(weight × factor)`

### 3.2 Buffett/Munger 5-Filter Test (applied in Round 8)

| Filter | Source | Question |
|---|---|---|
| F1 Circle of competence | Buffett | Do I understand what this company does? |
| F2 Durable moat | Buffett | 10+ year competitive advantage? |
| F3 ROIC × reinvestment | Munger | Can it keep deploying capital at high ROIC? |
| F4 Honest & able mgmt | Buffett | Trustworthy and capable? |
| F5 Margin of safety | Graham/Buffett | Is the price below intrinsic value *now*? |

A name passes "BUY MORE" only if ALL 5 are YES. Else: hold-at-size or sell.

### 3.3 Method-Appropriate Valuation (from `stock-pick-ranker` valuation reference)

| Stock type | Method | Why |
|---|---|---|
| Non-financial profitable | Forward DCF + Reverse-DCF | Project FCF, back out market-implied growth |
| Bank / NBFC | Justified P/B vs ROE | DCF wrong for banks |
| Loss-maker | EV / Sales | No earnings to discount |
| InvIT / REIT | Distribution yield vs required | Yield instruments |
| Cyclical commodity | Reverse-DCF on through-cycle margin (Low confidence) | Peak/trough distortion |

### 3.4 Regret-Minimax Position Sizing

For STLTECH and TATACOMM, built 5-scenario probability-weighted outcome trees and computed:
- Max regret per action (HOLD 100% / SELL 25/50/65/80/100%)
- Action that minimises maximum regret
- E.g. STLTECH: SELL 65% had max regret Rs 20,199 vs HOLD 100%'s Rs 40,425

### 3.5 Entry-Price Buffer Lens (Round 7)

| Band | % above/below entry | Interpretation |
|---|---|---|
| HUGE | +100% or more | Even −50% crash still leaves big gain |
| BIG | +40 to +100% | Bear case still above entry |
| MODERATE | +15 to +40% | Decent cushion |
| THIN | 0 to +15% | At/near entry |
| LOSS | negative | Already underwater |

### 3.6 Reliability-Weighted Valuation Blend

The reverse-DCF score blends into F2 (Margin of Safety) weighted by confidence:
- `w = 0.55` (reverseDCF, High conf, not artifact)
- `w = 0.40` (Med conf)
- `w = 0.20` (artifact or Low conf)
- `w = 0.45` (justifiedPB or yield method)
- `w = 0.25` (EV/Sales)

`F2' = w × valuation_score + (1−w) × F2_old`

### 3.7 Financial Models Run

1. **Forward DCF** — Sterlite Tech (4 scenarios: bear/base/bull/hyperbull); each scenario projected 5 years of revenue, EBITDA margin, capex, NWC; PV'd at WACC; terminal value via Gordon growth at 4.5%
2. **Reverse-DCF** — Sterlite Tech: solved for flat revenue growth that justifies CMP at 6 different EBITDA margin assumptions (13%, 15%, 17%, 20%, 22%, 25%) using binary search
3. **Scenario probability tree** — STLTECH and TATACOMM: 5-outcome 12-month price scenarios with subjective probabilities
4. **Regret matrix** — for STLTECH and TATACOMM: per-action × per-scenario regret (best-other-action minus this-action)
5. **Minimax regret optimisation** — chose action with smallest max-regret

**DCF engine used**: `/Users/Dhiraj/.claude/skills/creating-financial-models/dcf_model.py` (class `DCFModel` — depreciation decoupled from capex, terminal NWC normalised so equity value is monotonic in growth).

---

## 4. Skills & Subagents Deployed

### 4.1 Skills used

| Skill | Path | Purpose |
|---|---|---|
| **stock-pick-ranker** | `/Users/Dhiraj/.claude/skills/stock-pick-ranker/` | 7-factor rubric, method-appropriate valuation, ranking |
| **creating-financial-models** | `/Users/Dhiraj/.claude/skills/creating-financial-models/` | DCFModel class for forward + reverse DCF |
| **deep-research** | `/Users/Dhiraj/.claude/skills/deep-research/` | Multi-source research with citations (STLTECH dossier) |

### 4.2 Subagents dispatched (total: **13 parallel subagents**)

Round 4 (STLTECH deep-research) — **4 subagents**:
1. News + Q4 FY26 + management commentary + SEBI clarification
2. Industry / OFC pricing / competitive landscape
3. Financial history FY18-26 + Vedanta governance
4. Reddit / Substack / broker views

Round 2 (enrichment) — **1 subagent**:
5. Screener fundamentals for 18 Tier-1 holdings (batch_8_holdings.json)

Round 5 (Tier-1 deep dive) — **6 subagents**:
6. Titagarh + Jupiter Wagons (rail capex thesis)
7. Tata Communications + Indus Towers
8. Eternal (Zomato/Blinkit)
9. Angel One (post-F&O regulation)
10. MTAR + Netweb (parabolic check)
11. Laurus Labs + Coal India + Castrol + KRBL (cyclicals)

Round 6 (pushback) — **2 subagents**:
12. JWL bull-case stress test
13. Loser triage (16 names: structural decline vs cyclical trough)

### 4.3 MCP / Tools used

| Tool | Server | Use |
|---|---|---|
| `networth_snapshot` | IndMoney MCP | Portfolio overview |
| `networth_holdings(asset_type)` | IndMoney MCP | Holdings per asset class |
| `lookup_ind_keys` | IndMoney MCP | Resolve stock names → identifiers |
| `get_indian_stocks_details` | IndMoney MCP | Live LTP, analyst targets, news |
| `get_indian_stocks_ohlc` | IndMoney MCP | 1-year daily OHLC for STLTECH |
| `WebSearch` | Cursor built-in | News, broker reports, sentiment |
| `WebFetch` | Cursor built-in | Screener, Tickertape, broker PDFs |
| `Read`, `Write`, `Grep`, `Glob` | Cursor built-in | File I/O |
| `Shell` (with `/usr/bin/python3`) | Cursor built-in | DCF runs, calculations |

---

## 5. The 21 Confirmed Trades Executed

### 5.1 Trade-by-trade

| # | Stock | Ticker | Avg cost | LTP | Buffer | Action | Qty | Realises | Realised P&L | P&L % | Why sold |
|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---|
| 1 | Sterlite Technologies | STLTECH | 109.89 | 588.30 | +435% | TRIM (sold 84/110) | 84 | 49,417 | +40,186 | +435% | P/E 603 on ROCE 7.7%; broker median Rs 300; CRISIL Negative |
| 2 | Jupiter Wagons | JWL | 285.25 | 275.65 | −3% | EXIT all 100 | 100 | 27,565 | −960 | −3% | Order book shrinking; "global partner" undelivered 10mo; Titagarh is better wagon play |
| 3 | Tata Communications | TATACOMM | 1,380 | 1,905.80 | +38% | TRIM (sold 8/25) | 8 | 15,246 | +4,206 | +38% | D/E 3.55x, PAT −46%; max broker target Rs 2,600 = +31% only |
| 4 | Angel One | ANGELONE | 226.05 | 325.70 | +44% | TRIM (sold 50/100) | 50 | 16,285 | +4,982 | +44% | SEBI F&O reforms; Groww overtook on user base |
| 5 | Laurus Labs | LAURUSLABS | 772.83 | 1,404.70 | +82% | TRIM (sold 6/10) | 6 | 8,428 | +3,791 | +82% | Consensus TP Rs 1,130 *below* CMP; FY26 PAT recovery off trough, 3Y CAGR only 4% |
| 6 | MTAR Technologies | MTARTECH | 1,727.80 | 7,052.00 | +308% | EXIT all 1 | 1 | 7,052 | +5,324 | +308% | 230x trailing PE; Bloom Energy = 60-70% concentration |
| 7 | Eternal (Zomato) | ETERNAL | 270.13 | 248.30 | −8% | TRIM (sold 25/69) | 25 | 6,208 | −546 | −8% | Trim only — Blinkit hit EBITDA breakeven, Zepto IPO July catalyst; kept 44 sh |
| 8 | Shree Renuka Sugars | RENUKA | 32.88 | 21.95 | −33% | EXIT all 253 | 253 | 5,553 | −2,765 | −33% | NET WORTH NEGATIVE Rs 1,675 cr; dilution coming |
| 9 | Netweb Technologies | NETWEB | 3,155 | 4,264.50 | +35% | EXIT all 1 | 1 | 4,264 | +1,110 | +35% | 64x forward PE; single share = noise |
| 10 | Bank of Maharashtra | MAHABANK | 59.64 | 79.61 | +33% | EXIT all 29 | 29 | 2,309 | +579 | +33% | PSU bank cyclical bounce |
| 11 | South Indian Bank | SOUTHBANK | 29.92 | 43.79 | +46% | EXIT all 52 | 52 | 2,277 | +721 | +46% | Sub-scale, sub-15% ROE |
| 12 | Indus Towers | INDUSTOWER | 406 | 426.15 | +5% | EXIT all 5 | 5 | 2,131 | +101 | +5% | UBS Sell Rs 395 same day; VI overhang unresolved |
| 13 | Sterling & Wilson Renewable | SWSOLAR | 314.25 | 196.67 | −37% | EXIT all 10 | 10 | 1,967 | −1,176 | −37% | SP Group governance, chronic loss-maker |
| 14 | Greenlam Industries | GREENLAM | 251.24 | 229.79 | −9% | EXIT all 5 | 5 | 1,149 | −107 | −9% | Noise position, mid-tier laminates |
| 15 | Jaiprakash Power | JPPOWER | 15.15 | 18.51 | +22% | EXIT all 34 | 34 | 629 | +114 | +22% | JP Group distressed |
| 16 | Mishtann Foods | MISHTANN | 6.08 | 3.93 | −35% | EXIT all 147 | 147 | 578 | −316 | −35% | **SEBI fraud orders** against promoters |
| 17 | NBCC (India) | NBCC | 115.09 | 103.46 | −10% | EXIT all 5 | 5 | 517 | −58 | −10% | PSU EPC tracker, no edge |
| 18 | Elecon Engineering | ELECON | 647.60 | 521.10 | −20% | EXIT all 1 | 1 | 521 | −126 | −20% | Noise position |
| 19 | Ashiana Housing | ASHIANA | 349.70 | 359.45 | +3% | EXIT all 1 | 1 | 359 | +10 | +3% | Noise position |
| 20 | Indian Hume Pipe | INDIANHUME | 401 | 290.80 | −27% | EXIT all 1 | 1 | 291 | −110 | −27% | Tiny tracker, declining niche |
| 21 | Reliance Power | RPOWER | 67.50 | 27.25 | −60% | EXIT all 1 | 1 | 27 | −40 | −60% | Anil Ambani / ADAG group broken |
| | **TOTAL** | | | | | | | **Rs 1,52,773** | **+Rs 54,920** | | |

### 5.2 Three borderline names kept (Buffett-pass, but too small)

These passed Buffett's 5-filter test but are too small to matter. **Decision pending**: sell to clean up OR size up to ≥Rs 20K each.

| Stock | Position | P&L | Buffett verdict |
|---|---:|---:|---|
| **Castrol India** (CASTROLIND, 20 sh) | Rs 3,665 | −13% | Brand business (BP-owned); ROCE ~50%; EV-fear discount = opportunity |
| **Coal India** (COALINDIA, 5 sh) | Rs 2,319 | +22% | Statutory monopoly; ROCE 28%; 3.7% dividend yield |
| **Bikaji Foods** (BIKAJI, 1 sh) | Rs 651 | −8% | Branded ethnic FMCG — See's Candies template; ROCE ~25% |

---

## 6. Final Book State (Post-Trades)

### 6.1 Asset-class summary

| Bucket | Before | After | Change |
|---|---:|---:|---:|
| Indian Stocks (IND_STOCK) | Rs 11.91 L | **Rs 10.47 L** | −Rs 1.44 L (the freed capital) |
| Mutual Funds | Rs 9.30 L | Rs 9.26 L | small drift |
| EPF | Rs 2.73 L | Rs 2.73 L | unchanged |
| **Liquid (savings)** | Rs 0.50 L | **Rs 2.06 L** | **+Rs 1.56 L ← parked freed capital here** |
| Bonds | Rs 0.20 L | Rs 0.20 L | unchanged |
| **Total net worth** | **Rs 24.64 L** | **Rs 24.71 L** | +Rs 7K (net of realised gain + market drift) |

### 6.2 Stock book composition after trades

| Tier | Positions | Total value |
|---|---:|---:|
| Tier 1 (≥ Rs 10K) | 19 | Rs 6.60 L |
| Tier 2 (Rs 2-10K) | 30 | Rs 1.52 L |
| Tier 3 (< Rs 2K) | 40 | Rs 0.43 L |
| ETFs/REITs (separate) | 11 | (unchanged) |
| **Direct stocks total** | **89** | **Rs 10.47 L** |

### 6.3 Tier-1 holdings (the meaningful positions you still own)

| Stock | Qty | Cur Value | P&L % | Verdict from session |
|---|---:|---:|---:|---|
| Inventurus Knowledge Solutions (IKS) | 69 | 1,15,237 | +4% | CORE — Princ 76.6/100 |
| International Gemological Institute (IGI) | 310 | 1,11,894 | +0% | CORE — Princ 88.1/100 (Undemanding val) |
| Titagarh Rail Systems | 76 | 64,053 | +9% | HOLD — Jefferies BUY Rs 990; 18-24mo catalysts |
| KFin Technologies | 50 | 41,822 | −7% | HOLD — duopoly with CAMS, ROCE 30% |
| Tata Communications | 17 | 33,522 | +43% | HOLD remainder — AI infra exposure |
| Trent | 12 | 33,426 | −12% | HOLD — Tata retail, 27% ROCE compounder |
| Waaree Renewable Technologies | 35 | 33,310 | +3% | HOLD — solar EPC, 83% ROCE |
| Federal Bank | 105 | 32,634 | +9% | HOLD — mid-tier private bank, Kerala NRI franchise |
| Reliance Industries | 25 | 31,582 | −6% | HOLD — Jio listing optionality |
| Railtel Corporation | 100 | 30,845 | +17% | HOLD — PSU railway telecom, ROCE 23%, debt-free |
| Rail Vikas Nigam (RVNL) | 101 | 23,407 | −23% | HOLD — cyclical OPM (not structural per loser triage) |
| Billionbrains Garage (Groww) | 100 | 19,060 | −10% | HOLD — recent IPO, financialization play |
| Angel One | 50 | 16,460 | +46% | HOLD remainder — AMC/wealth optionality |
| Sterlite Technologies | 26 | 15,698 | +449% | HOLD remainder — AI-DC lottery ticket |
| HDFC Life Insurance | 25 | 14,046 | −6% | HOLD — bancassurance leader |
| NMDC | 133 | 11,870 | +26% | HOLD — PSU iron-ore, P/E 11, yield 3.7% |
| Eternal (Zomato) | 44 | 10,727 | −10% | HOLD remainder — Zepto IPO July catalyst |
| Dabur India | 25 | 10,604 | +0% | HOLD — FMCG quality compounder |
| Time Technoplast | 60 | 10,301 | −23% | HOLD — quality industrial at trough |

---

## 7. Watch List — Things Sold That Could Become Buy-Backs

This is the most important section for future-self. If any of these stocks shifts on the specific trigger, **re-evaluate via the same framework** (don't just buy back on hype).

### 7.1 Stocks where I'd reconsider BUY-BACK on specific triggers

| Stock | Sold at | Re-buy trigger | What to verify before buying back |
|---|---:|---|---|
| **STLTECH** | Rs 588 | Pullback to Rs 300-350 + Q1 FY27 confirming 20% EBITDA glide-path | Check OFC pricing cycle still up; AI-DC contract on track; Vedanta governance clean |
| **Eternal (Zomato)** | Rs 248 (partial) | After Zepto IPO (July 2026) — if Zepto prices weakly | Blinkit margin trajectory; Amazon Now / Flipkart Minutes competitive intensity |
| **TATACOMM** | Rs 1,906 (partial) | Pullback to Rs 1,500 + clear deleveraging milestone (ND/EBITDA <1.5x) | STT GDC IPO progress; Vayu GPU-aaS uptake; Tata Sons strategic events |
| **Titagarh** | (kept actually) | Re-evaluate after Q1 FY27 results | Wagon tender wins (Rs 40,000 cr Indian Railways); Vande Bharat prototype delivery |
| **Laurus Labs** | Rs 1,405 (partial) | Pullback to Rs 1,000-1,100 + 2 consecutive quarters of normalised PAT growth | CDMO order book conversion; biologics plant ramp |
| **Angel One** | Rs 326 (partial) | If SEBI announces stable F&O framework (no further tightening for 2 quarters) + AMC AUM crosses Rs 5,000 cr | Groww comparison stays favorable |
| **MTAR** | Rs 7,052 | If Bloom Energy concentration drops below 40% via diversification (nuclear, defence, space orders) | Q1/Q2 FY27 prints; revenue diversification visible |
| **NMDC** | (kept actually) | After iron-ore cycle resets (typically every 3-4 years) | Cycle position; export-duty policy stable |
| **Coal India** | (kept) | Reconsider at size-up if user wants yield-monopoly exposure | Decline rate of coal demand vs current 3.7% yield |
| **Castrol India** | (kept) | Reconsider at size-up for branded consumer exposure | ICE vehicle parc growth in India; brand pricing power |
| **Bikaji Foods** | (kept) | Reconsider at size-up for ethnic FMCG brand exposure | Premiumisation trajectory; ROCE sustenance |

### 7.2 Stocks that are unlikely to come back as buys (avoid)

These are structurally impaired or noise — keep off the list permanently unless something fundamentally changes (e.g., new ownership, regulatory clearance, acquisition):

- **Mishtann Foods** — accounting fraud (SEBI orders against promoters)
- **Reliance Power** — ADAG group, decade of value destruction
- **Shree Renuka Sugars** — negative net worth; dilution will follow
- **Sterling & Wilson Renewable** — SP Group governance issues
- **Jaiprakash Power** — JP Group distressed
- **NBCC, Elecon, Greenlam, Bikaji-at-1-share, Indian Hume Pipe, Ashiana, Indus Towers** — sub-scale or no edge; not worth tracker positions

### 7.3 Names that came OFF the sell list during deep research (currently HELD — monitor these)

These passed deep research; don't be tempted to sell on temporary weakness:

| Stock | Why holding | Watch for |
|---|---|---|
| Titagarh Rail Systems | Catalyst-dense 18-24mo | Wagon tender awards |
| Eternal (44 sh remainder) | Blinkit breakeven hit | Zepto IPO outcome July |
| KRBL (in book separately) | P/E 12x cheap; PMLA hearing Jul 8 | Tribunal outcome |
| AWL Agri | Adani exit removed overhang; Wilmar sole promoter | FMCG share recovery |
| Paradeep Phosphates | FY26 PAT +50%, MCL merger | Fertilizer subsidy clarity |
| Lemon Tree Hotels | Mgmt: "best year in history" | Occupancy & ARR continuing trends |
| RVNL | OPM 4% is cyclical (KRCL receivable) | OCF turn positive |

---

## 8. Tools / Files on Disk (for future reference)

### 8.1 Workspace files created/updated this session

| File | Purpose |
|---|---|
| `/Users/Dhiraj/dev/invest/.cursor/mcp.json` | Cursor MCP config (IndMoney) |
| `/Users/Dhiraj/dev/invest/.mcp.json` | Claude Code MCP config (IndMoney) |
| `/Users/Dhiraj/dev/invest/extracted/enriched/batch_8_holdings.json` | Enriched fundamentals for 18 Tier-1 holdings |
| `/Users/Dhiraj/dev/invest/extracted/_holdings_principles_scores.json` | 7-factor scores for 21 Tier-1 holdings |
| `/Users/Dhiraj/dev/invest/PORTFOLIO_REBALANCE_20260609.md` | **This file** |
| `/Users/Dhiraj/Documents/STLTECH_Research_20260609/REPORT.md` | STLTECH deep-research report |
| `/Users/Dhiraj/Documents/STLTECH_Research_20260609/scenario_analysis.json` | STLTECH scenario + regret matrix |
| `/Users/Dhiraj/Documents/STLTECH_Research_20260609/run_manifest.json` | Research run metadata |

### 8.2 Existing pipeline files referenced (don't change unless re-running pipeline)

| File | What it contains |
|---|---|
| `/Users/Dhiraj/dev/invest/extracted/_final_v2.json` | Final ranked Substack pick universe (45 stocks) |
| `/Users/Dhiraj/dev/invest/extracted/_principles_scores_v2.json` | Substack-pick factor scores |
| `/Users/Dhiraj/dev/invest/extracted/_consolidated.json` | Per-stock thesis (across authors) |
| `/Users/Dhiraj/dev/invest/extracted/_frequency_themes.json` | Cross-author theme clustering |
| `/Users/Dhiraj/dev/invest/extracted/valuation/v2/*.json` | Per-stock reverse-DCF (groups g1-g6) |
| `/Users/Dhiraj/dev/invest/Substack_Stock_Picks.xlsx` | 9-sheet workbook (the renderable deliverable) |

### 8.3 Skill files used

| Skill | Key file |
|---|---|
| `/Users/Dhiraj/.claude/skills/stock-pick-ranker/SKILL.md` | Pipeline definition |
| `/Users/Dhiraj/.claude/skills/stock-pick-ranker/references/rubric.md` | 7-factor rubric anchors |
| `/Users/Dhiraj/.claude/skills/stock-pick-ranker/references/valuation.md` | Method-by-type valuation |
| `/Users/Dhiraj/.claude/skills/creating-financial-models/dcf_model.py` | DCFModel class (fixed: dep ≠ capex, terminal NWC normalised) |
| `/Users/Dhiraj/.claude/skills/deep-research/SKILL.md` | Deep-research methodology |

---

## 9. What's Still Pending (Next-Session To-Do)

1. **Decide on the 3 borderlines** (Castrol, Coal India, Bikaji):
   - Option A: Sell to finish clean-up (~Rs 6,635 freed)
   - Option B: Size up to ≥Rs 20K each (~Rs 53K of fresh capital needed)
   - Option C: Hybrid — keep Coal India + Castrol for yield/brand themes; sell Bikaji
2. **Decide on the Rs 2.06 L Liquid bucket** (Rs 1.55 L of freed capital + existing Rs 50 K):
   - Park in a liquid mutual fund (5.5-6.8% annual, instant redeem)
   - OR deploy into 2-3 high-conviction names from the Substack pipeline (Altius InvIT, ECOS Mobility, Sharda Cropchem, top up HDFC Bank / Bajaj Finance)
3. **Tier 3 cleanup (40 positions, Rs 43K)** — apply buffer-aware sweep:
   - Most are sub-Rs-2K, can't move the needle
   - Many overlap with Substack pipeline top-25 (PTC India, VA Tech Wabag, Northern Arc, Radiant Cash, ECOS Mobility) — these should be sized up, not consolidated away
   - Pure noise (no thesis) can be swept
4. **Set calendar reminders** for upcoming binary catalysts:
   - **16 Jun 2026** — STLTECH Rs 2,000 cr QIP/ECB e-voting closes
   - **8 Jul 2026** — KRBL PMLA Tribunal hearing
   - **~Jul-Aug 2026** — Zepto IPO pricing (affects Eternal)
   - **Q1 FY27 results (Jul-Aug 2026)** — Titagarh / Eternal / Angel One re-evaluation

---

## 10. The 8 Rounds, In One Diagram

```mermaid
flowchart TD
    R1[Round 1: Connect IndMoney MCP<br/>Pull holdings] --> R2[Round 2: Score 21 Tier-1 names<br/>on 7-factor principles rubric]
    R2 --> R3[Round 3: Initial 24-name sell list<br/>3 buckets: overpriced/dead/noise]
    R3 --> R4[Round 4: STLTECH deep-research<br/>4 parallel subagents + DCF + regret-minimax<br/>→ Reduce sell from 100% to 65%]
    R4 --> R5[Round 5: Apply deep research<br/>to all 24 names<br/>6 parallel subagents]
    R5 -->|3 names off list,<br/>1 added| R6[Round 6: User pushback<br/>JWL/TATACOMM stress test +<br/>Loser triage 2 subagents]
    R6 -->|4 names off list,<br/>Shree Renuka added,<br/>TATACOMM trim 50→30| R7[Round 7: Entry-price buffer lens]
    R7 -->|no change in list,<br/>validates logic| R8[Round 8: Buffett/Munger 5-filter test]
    R8 -->|21 confirmed,<br/>3 borderline| Exec[Round 9: Execute<br/>21 trades done<br/>3 borderlines held]
    Exec --> END[End state:<br/>Rs 1.55L freed to Liquid<br/>+Rs 54,920 realised<br/>Cleaner book]
```

---

## 11. The Single Most Important Insight From This Session

> **The market overpays for stories. Value investors trim into the story.**

Most of the 21 sells were stocks that had run up (STLTECH +435%, MTAR +308%, Angel One +44%, Laurus +82%, TATACOMM +38%) or were noise positions that should never have been at the size they were. The 4 trades that were genuine *losses* realised (Shree Renuka, JWL, Eternal partial, Sterling Wilson) were structural failures — not cyclical weakness.

Holding 105 direct-stock positions averaging Rs 9.5K each was the underlying problem — most positions couldn't move the needle even if they 3x'd. The session was as much about **portfolio attention** as about valuation. Selling the noise + the overpriced winners freed up both *capital* and *attention*.

The 3 borderlines (Castrol/Coal India/Bikaji) are the cleanest illustration of this: they're good *businesses* (pass Buffett's filters) but at 1-5 share positions, they're *not portfolio positions* — just bookmarks. The real choice on these isn't "buy or sell" — it's "commit or close."

---

*Session conducted: 9 June 2026, ~3.5 hours of iterative analysis. Stocks valued at LTPs as of 8 Jun 2026 close (Rs 588.30 for STLTECH etc); live data pulled via IndMoney MCP. All decision logic re-runnable from `/Users/Dhiraj/dev/invest/extracted/` + the IndMoney MCP connection.*
