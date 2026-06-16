# Mutual Fund Holdings — 6-Factor Evaluation Rubric

> Adapted from the equity `stock-pick-ranker` 7-factor rubric + Buffett/Munger filters.
> Applied per-scheme to the user's actual MF book via IndMoney MCP `get_mf_funds_details`.

## Weights (sum = 1.00)

| Factor | Weight | Equity analogue | What it measures |
|---|---:|---|---|
| **M1 — Manager & Process** | 0.20 | F6 Management | Consistency of investment philosophy, manager tenure, style drift |
| **M2 — Cost Efficiency** | 0.15 | F3 Capital Efficiency | Expense ratio vs category median; direct vs regular; turnover tax |
| **M3 — Risk-Adjusted Return** | 0.20 | F1 + F4 blend | 3Y/5Y CAGR vs benchmark + category; Sharpe/Sortino; max drawdown vs peers |
| **M4 — Portfolio Quality** | 0.20 | F1 Moat (via holdings) | Top-10 holdings quality: ROCE, leverage, governance; overlap with direct-stock book |
| **M5 — Fit & Role** | 0.18 | F7 Convergence | Does this fund fill a distinct sleeve? Or duplicate direct stocks / other MFs? **Raised for small-cap-heavy book** |
| **M6 — Valuation / Entry** | 0.07 | F2 Margin of Safety | Current NAV vs own 3Y median P/B or P/E (equity funds); yield vs required (debt). Tie-breaker only |

## Scoring anchors (0–5 per factor)

### M1 — Manager & Process
- **5**: Same manager 5Y+; clear philosophy (value/quality/GARP); minimal style drift; AMFI/VR Gold/Silver
- **3**: Manager change <2Y ago but stable process; moderate drift in one dimension (cap/size)
- **1**: Frequent manager churn; thematic chasing; process unclear

### M2 — Cost Efficiency
- **5**: Direct plan; ER bottom quartile of category; no regular-plan leak
- **3**: Direct plan; ER near category median
- **1**: Regular plan OR ER top quartile with no performance justification

### M3 — Risk-Adjusted Return
- **5**: Top-quartile 5Y vs benchmark + category; lower max drawdown than peers
- **3**: 2nd/3rd quartile; in-line with benchmark
- **1**: Bottom quartile 3Y AND 5Y; persistent underperformance vs benchmark

### M4 — Portfolio Quality (holdings-level)
- **5**: Top holdings avg ROCE >20%, low D/E, no governance red flags; holdings align with Substack-quality names
- **3**: Mixed quality; some cyclicals/speculative names in top 10
- **1**: Concentrated in weak balance sheets, PSU turnaround bets, or stocks on permanent-avoid list

### M5 — Fit & Role
- **5**: Unique sleeve (e.g. global FOF, debt ballast, ELSS tax slot) with no >30% overlap to rest of book
- **3**: Some overlap with direct stocks but serves as core/satellite anchor
- **1**: Duplicates existing position (same stocks in direct book + MF + another MF); sub-Rs-5K tracker SIP

### M6 — Valuation / Entry
- **5**: Equity: fund's implied portfolio P/E below 5Y median; Debt: YTM > category avg + 50bps
- **3**: Fair vs history
- **1**: Stretched (small-cap fund after 3Y rally with no margin); or buying at category-high valuations

## Verdict bands (blended score /100)

| Score | Verdict | Action lens |
|---:|---|---|
| ≥75 | **Core hold** | Continue SIP; top-up on weakness |
| 60–74 | **Hold** | No new lumpsum; monitor quarterly |
| 45–59 | **Trim candidate** | Stop new SIP; consider switch on tax-efficient window |
| <45 | **Exit candidate** | Switch to better peer or consolidate |

## Overlap rules (load-bearing)

1. **Direct stock + MF**: If a stock is ≥3% of MF AND held directly ≥Rs 20K → flag **double-count risk**
2. **MF + MF**: If two funds share ≥40% of top-10 holdings → **consolidate** the weaker scorer
3. **MF + ETF (as stock)**: Mirae FANG / S&P 500 ETFs in IND_STOCK book count as global equity — don't add overlapping international FOF

## Data sources (via IndMoney MCP)

- `networth_holdings(asset_type=MF)` — positions, XIRR, P&L
- `get_mf_funds_details` — NAV, returns, ER, AUM, sector/allocation, top holdings, peer rank
- `mf_sips` — active SIPs, next dates, gain %
- `networth_allocation_breakdown` — MF cap/style split
