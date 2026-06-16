# CSB Bank (CSBBANK) — Source Capture

**Ticker:** CSBBANK (NSE: CSBBANK.NS / BSE: CSBBANK.BO) · **Brain model:** `bank`
**Pitched-by claim:** antifragilethinking
**Capture date:** 2026-06-15
**Capture status:** NEGATIVE — no CSB Bank article found in the claimed source.

---

## 1. Provenance / Capture Result

| Field | Value |
|---|---|
| Source writer | antifragilethinking (`https://antifragilethinking.substack.com`) |
| Article pitching CSB Bank | **NONE FOUND** |
| Audience | n/a |
| Body / preview | n/a — no post exists |
| Comments | n/a — no post exists |

### What was searched (exhaustive)
1. **Full archive pagination** — `/api/v1/archive?sort=new&offset={0,50,100,150,200,250,300}&limit=50`.
   - Retrieved **323 posts**, full date range **2025-03-30 → 2026-06-14** (the writer's entire publishing history).
2. **Metadata grep** — searched title + subtitle + description + every JSON field of all 323 posts for `csb` / `csb bank` / `catholic syrian`.
   - 3 substring "hits" (`jubilant-pharmova-3x-in-3-years-from`, `iex-monopoly-and-compounding-machine`, `cognitive-heuristic-the-genius-inside`) — **all false positives**: the literal string `csb` appears only inside base64/hashed image-asset URL tokens (e.g. `...0csb2abbp...`, `...xcsbml6x7p...`), never in CSB-Bank content.
3. **Substack body-search API** — `/api/v1/post/search?query=...` for `CSB Bank`, `CSB`, `Catholic Syrian`, `csbbank`.
   - **0 results** on every query. This endpoint searches post bodies, so even a passing mention inside a paywalled article would surface — it does not.
4. **Bank / roundup / Q&A scan** — manually reviewed every post whose title implies banking or a multi-company basket (HDFC Bank note, "9 Companies in PF", "4 Unique Companies", all monthly Q&A threads, "show of hands" polls). None reference CSB Bank.

### Conclusion on the pitch claim
**antifragilethinking has never written about CSB Bank.** This author is a pharma / CDMO / specialty-chemicals / precision-engineering specialist (Divi's, Laurus, Neuland, Navin Fluorine, Sansera, MTAR, Aarti, Biocon, etc.). The **only** bank he has covered is **HDFC Bank** ("HDFC Bank: When Reputation Speaks Louder Than Truth", 2026-03-20, paid). The CSBBANK→antifragilethinking attribution in the task appears to be a **mis-attribution**. No thesis or comment signals can be captured because no source post exists.

---

## 2. Web + Fundamentals (gathered independently, yfinance, 2026-06-15)

| Metric | Value |
|---|---|
| Name | CSB Bank Limited |
| Price (NSE) | **₹372.8** |
| 52-week High / Low | ₹574.4 / ₹324.8 |
| **% off 52w high** | **−35.1%** (near the low end of its range — unusual vs most names) |
| Trailing P/E | **10.2x** |
| Forward P/E | ~6.0x |
| **Price / Book** | **1.32x** |
| Book value / share | ₹282.1 |
| Market cap | ₹6,318 Cr (~₹63.2bn) |
| EPS (ttm) | ₹36.5 |
| Net profit margin | ~23.8% |
| Dividend yield | none reported |

### History (FY, ₹ Cr) — banks have no FCF; PAT/ROE/ROA used instead
| FY (Mar) | Total Income | PAT | ROE | ROA |
|---|---|---|---|---|
| FY23 | 1,650 | 547 | 17.1% | — |
| FY24 | 2,061 | 567 | 14.9% | — |
| FY25 | 2,448 | 594 | 13.2% | — |
| FY26 | 2,897 | 633 | 12.9% | ~1.2% |

**Quarterly PAT (₹ Cr):** Q1FY26 119 → Q2 160 → Q3 153 → Q4 202 (latest, Mar-26). Sequential recovery into the latest quarter.

### Valuation context & key risks
- **Cheap and beaten down:** 1.3x book, 10x earnings, −35% off highs is a "maximum-pessimism"-type setup. **However**, the cheapness coincides with a **falling ROE/ROA trend** (17% → 13%), i.e. profitability is compressing as the bank grows — the market may be re-rating *down* for a reason, not handing out a free lunch.
- **Risks:** (i) **ROA ~1.2%** is mediocre for a "high-quality" small private bank (HDFC-tier banks run ~1.8–2%); the franchise quality is not yet proven. (ii) Historically **gold-loan-heavy book** → cyclical/collateral-price sensitivity. (iii) Small-cap private bank → deposit-franchise and low-cost-funding moat is **unproven** vs incumbents. (iv) Management/strategy-in-transition; growth-vs-discipline tension is exactly what the brain warns about for banks.

---

## 3. Brain Consult (`:8077`, model `bank`) — binding CIO principles

All four steps returned `route: scoped`, `degraded: false`. Cited slugs only.

**Conviction** — what makes a bank durable + how to judge management/returns:
- `[[skin-in-the-game-mortgage-lending]]` — retaining originated loans aligns lender/borrower, curbs reckless lending.
- `[[prioritize-corporate-culture-and-morality]]` (Munger) — superior culture/morality is the key differentiator that makes some banks far better long-term holds.
- `[[discipline-in-lending-creates-extraordinary-returns]]` (Munger) — discipline in lending + capital ratios is what produces extraordinary ROC.
- `[[skin-in-the-game-in-lending]]` — shared downside encourages responsible lending.

**Margin-of-Safety:**
- `[[discipline-in-lending-creates-extraordinary-returns]]`, `[[avoid-fads-and-bad-loans-in-banking]]` — consistently avoiding fads/bad loans is the whole game.
- `[[avoid-easy-lending-bubbles]]`, `[[leverage-increases-risk-and-expected-returns]]`, `[[limit-leverage-and-complexity-in-banking]]` — beware easy-lending bubbles; leverage cuts both ways.
- `[[understand-statistics-behind-ratings]]`, `[[prefer-strong-counterparties-and-avoid-cheap-risk-transfer]]`, `[[capitalize-on-cheap-funding-for-hard-assets]]`.

**Opportunity-Cost:**
- `[[greater-due-diligence-required-for-financials]]`, `[[complexity-increases-risk-of-error-and-fraud]]` — banks are opaque; demand extra skepticism before tying up capital here vs a simpler business.
- `[[leverage-increases-risk-and-expected-returns]]`, `[[avoid-easy-lending-bubbles]]`, `[[beware-risky-derivatives]]`, `[[yield-curve-shape-signals-economic-cycle]]`, `[[understand-statistics-behind-ratings]]`, `[[capitalize-on-cheap-funding-for-hard-assets]]`.

**Inversion** (how this fails):
- `[[culture-controls-risk]]`, `[[align-incentives-with-downside-risk]]` — failure mode = weak culture + management without personal downside.
- `[[prioritize-corporate-culture-and-morality]]`, `[[skin-in-the-game-mortgage-lending]]`, `[[skin-in-the-game-in-lending]]`, `[[limit-leverage-and-complexity-in-banking]]`, `[[complexity-increases-risk-of-error-and-fraud]]`, `[[beware-risky-derivatives]]`.

---

## 4. Bottom line for the pipeline
- **Source-capture: FAILED (negative).** No antifragilethinking CSB Bank article exists → no writer thesis, no comment signals. Treat the CSBBANK↔antifragilethinking pairing as mis-attributed; the writer's actual bank pick is HDFC Bank.
- **Fundamentals captured anyway:** genuinely cheap (1.3x BV, 10x PE, −35% off high) **but** ROE/ROA are *declining* (17%→13% / ~1.2% ROA) — cheapness may be a value trap, not a margin of safety. Per the brain, a small private bank's moat (low-cost deposit franchise, lending discipline, culture) is **unproven** here and demands `greater-due-diligence-required-for-financials`.
