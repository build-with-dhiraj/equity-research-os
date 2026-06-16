# MF Portfolio Deep-Dive — Methodology (9 Jun 2026)

> Parallel to equity rebalance session. 8 specialized subagents + parent synthesizer.
> **Completed**: 9 Jun 2026 — live IndMoney MCP pull + pipeline run.

## Book context

| Metric | Value |
|---|---:|
| MF book | Rs 9.30 L (37.7% of net worth) |
| MF invested | Rs 8.89 L (+4.64%) |
| Direct stocks | Rs 11.9 L, **52% small-cap** |
| Global equity | Mirae FANG+ / S&P 500 ETFs held as **IND_STOCK**, not MF |

## 8 parallel subagents

| # | Agent | Scope | Output |
|---|---|---|---|
| 1 | Book Recon | `networth_holdings(MF)` + `mf_sips` | `mf_book.json` |
| 2 | Fund Facts | `get_mf_funds_details` × N | `mf_enriched/{slug}.json` |
| 3 | Holdings Quality | Top-20 → Screener enrich | `mf_holdings_quality.json` |
| 4 | Overlap Mapper | MF × direct × ETF | `overlap_matrix.json` |
| 5 | Category Benchmarker | Per-category peer tables | `category_benchmarks.json` |
| 6 | Cost & SIP Auditor | TER, plan type, SIP efficiency | `cost_audit.json` |
| 7 | Debt & Liquid Sleeve | YTM, duration, credit | `debt_sleeve.json` |
| 8 | Global Sleeve | Intl FOF vs Mirae ETFs | `global_sleeve.json` |

**Parent synthesizer** → `MF_PORTFOLIO_REVIEW_20260609.md` + `_mf_principles_scores.json`

## Portfolio gates (after per-fund scoring)

| Gate | Trigger | Action |
|---|---|---|
| Overlap | Effective overlap >40% | Downgrade weaker fund one band |
| Concentration | Single fund >25% of MF book | Flag; cap new SIPs |
| Cap-bucket | Combined small-cap >55% of equity | Freeze small-cap MF SIPs |
| Global | Intl FOF + US ETFs >15% NW | Consolidate to lower-cost ETF |

## Buffett 5-filter (MF-adapted)

1. **Circle** — Can you explain the fund's strategy and drawdown behaviour?
2. **Moat** — Process moat (manager/process) + portfolio-quality moat (top-10 holdings)
3. **Management** — Manager tenure, AMC integrity, direct-plan availability
4. **Margin of safety** — TER vs peers; implied portfolio valuation vs history
5. **Fit** — Distinct sleeve with <30% overlap to rest of book

## Data fetch order

1. `networth_holdings(MF)` → positions
2. `mf_sips` → SIP map
3. `lookup_ind_keys` → fund IDs
4. `get_mf_funds_details` (all includes) → enrichment
5. `get_mf_by_category` → peer context
6. AMFI/mfdata.in → validate NAV, TER, Sharpe, drawdown gaps

## This-book pre-computed risks

- **High**: Small-cap MF duplicates 52% direct small-cap sleeve
- **Medium**: Intl FOF duplicates Mirae FANG / S&P 500 ETFs
- **Medium**: Mid-cap MF overlaps direct mid/small winners
