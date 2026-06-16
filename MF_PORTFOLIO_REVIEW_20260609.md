# MF Portfolio Review Session — 9 June 2026

> **Status**: ✅ Complete — live IndMoney MCP pull + 8-agent pipeline run.
> Artifacts: `extracted/mf/mf_book.json`, `_mf_principles_scores.json`, `overlap_matrix.json`, `global_sleeve.json`

---

## 0. TL;DR

| Metric | Value |
|---|---:|
| Net worth | **Rs 24.69 L** |
| MF book | **Rs 9.26 L** (+4.17%) · 37.5% of NW |
| Unique schemes | **37** (63 folio rows) — far above 8–12 target |
| Monthly SIPs | **Rs 40,500** across 20 funds |
| Global sleeve (MF) | **Rs 2.68 L** (28.9% of MF) + ~Rs 1.05 L US ETFs in stocks |
| Debt MF | **None** — liquid sits in STOCK_WALLET (Rs 1.56 L) |

**Three structural problems:**
1. **Fragmentation** — 37 schemes, many Rs 3–10K trackers with active SIPs
2. **Global FOF sprawl** — 9 international funds overlapping Mirae FANG/S&P ETFs
3. **Small-cap stacking** — 3 active small-cap funds + SC index + **52% direct small-cap book**

**Priority actions (no trades executed):**
1. **Consolidate small-cap MF** → keep Bandhan SC only; switch Quant + Invesco SC on weakness
2. **Freeze small-cap SIPs** — cancel Quant SC Rs 2.5K/mo; no new SC lumpsums
3. **Global consolidation** — keep HSBC Asia Pacific (Rs 49K, +17.9%); trim China/US FOF duplicates; route new US $ to Mirae ETFs
4. **Healthcare merge** — keep ICICI PHD (Rs 41K); stop SBI Healthcare + DSP SIPs after current cycle
5. **PSU merge** — keep SBI PSU (core hold); exit Invesco PSU + ABSL PSU trackers
6. **Trim underperformers** — Motilal Midcap (−10.9%), UTI Private Bank Index (−9.1%), Bandhan Value (−4.4%)

---

## 1. Book recon (Agent 1)

| Sleeve | Schemes | Value | % of MF |
|---|---:|---:|---:|
| Indian equity MF | 28 | Rs 6.58 L | 71.1% |
| Global equity FOF | 9 | Rs 2.68 L | 28.9% |
| Debt / liquid MF | 0 | — | — |

**Top 10 by consolidated value:**

| Scheme | Code | Value | P&L% | Tier |
|---|---|---:|---:|---|
| Bandhan Small Cap | 1005544 | Rs 71,397 | +2.0% | 1 |
| Parag Parikh Flexi Cap | 3229 | Rs 52,774 | −4.0% | 1 |
| Quant Small Cap | 611 | Rs 49,958 | +5.2% | 1 |
| HSBC Asia Pacific Ex-Japan | 5485 | Rs 49,496 | +17.9% | 1 |
| Edelweiss Greater China | 5470 | Rs 47,804 | +12.5% | 1 |
| Invesco Smallcap | 1002070 | Rs 47,105 | +4.7% | 1 |
| Motilal Oswal Midcap | 3113 | Rs 40,787 | **−9.4%** | 1 |
| Invesco Global Equity Income FOF | 5501 | Rs 40,782 | +13.3% | 1 |
| ICICI PHD Healthcare | 21388 | Rs 40,612 | +4.1% | 1 |
| SBI PSU | 3465 | Rs 39,123 | +4.3% | 1 |

---

## 2. Agent outputs

| Agent | File | Key finding |
|---|---|---|
| 1 Book Recon | `mf_book.json` | 37 schemes, Rs 9.26L, all Direct plan |
| 2 Fund Facts | `mf_enriched/*.json` | 20 top schemes enriched via `get_mf_funds_details` |
| 3 Holdings Quality | `mf_holdings_quality.json` | Top-10 overlap with direct book: Eternal, HDFC Bank, NMDC |
| 4 Overlap Mapper | `overlap_matrix.json` | 15 funds with ≥10% direct-stock overlap; 6 duplication groups |
| 5 Category Benchmarker | `category_benchmarks.json` | Bandhan SC #1/22 cost; PPFAS flexi mid-pack |
| 6 Cost & SIP Auditor | `cost_audit.json` | Rs 40.5K/mo SIP; Edelweiss China Rs 7.5K/mo highest |
| 7 Debt Sleeve | `debt_sleeve.json` | No debt MF; liquid in STOCK_WALLET |
| 8 Global Sleeve | `global_sleeve.json` | Rs 2.68L MF global + Rs 1.05L ETFs = **Rs 3.73L combined (15.1% NW)** |

**Portfolio gates triggered:**
- GLOBAL: intl FOF >28% of MF book
- FRAGMENTATION: 37 schemes (target 8–12)

---

## 3. Duplication map

| Group | Funds | Combined | Keeper | Action |
|---|---|---:|---|---|
| Small-cap active | Bandhan SC, Quant SC, Invesco SC, JioBlackRock SC index | Rs 1.78 L | **Bandhan SC** | Switch Quant + Invesco; stop SC index SIP |
| Global FOF | HSBC Asia Pacific, Edelweiss China, Axis China, Edelweiss US Tech, Invesco Global Income, PGIM EM/Global, Kotak Global, Franklin US | Rs 2.68 L | **HSBC Asia Pacific** + Mirae ETFs for US | Exit trackers <Rs 12K; cut China duplication |
| Healthcare | ICICI PHD, SBI Healthcare, DSP Healthcare | Rs 0.79 L | **ICICI PHD** | Stop SBI + DSP SIPs |
| PSU | SBI PSU, Invesco PSU, ABSL PSU, Bharat 22 FOF | Rs 0.74 L | **SBI PSU** + Bharat 22 | Exit Invesco + ABSL PSU |
| Infra/logistics | ICICI Infra, Bandhan Infra, ICICI Transport, UTI Transport | Rs 0.57 L | **ICICI Infra** | Exit transport funds |
| Flexi cap | PPFAS, JioBlackRock Flexi, HDFC Flexi | Rs 0.66 L | **PPFAS** | Exit JioBlackRock + HDFC trackers |
| Value | Bandhan Value, HSBC Value, Invesco Contra | Rs 0.63 L | **HSBC Value** (5★) | Trim Bandhan Value; hold Contra |

---

## 4. SIP rebalancing plan

**Current: Rs 40,500/mo** — too fragmented across 20 funds.

| Action | Fund | Current SIP | New SIP |
|---|---|---:|---:|
| **Keep** | HSBC Asia Pacific Ex-Japan | 4,000 | 4,000 |
| **Keep** | ICICI PHD Healthcare | 2,000 | 2,000 |
| **Keep** | SBI PSU | 2,500 | 2,500 |
| **Keep** | ICICI Bharat 22 FOF | 1,000 | 1,000 |
| **Reduce** | Edelweiss Greater China | 7,500 | 2,500 |
| **Stop** | Quant Small Cap | 2,500 | 0 |
| **Stop** | Edelweiss US Tech | 3,000 | 0 → Mirae ETF |
| **Stop** | Kotak Global Innovation | 3,000 | 0 |
| **Stop** | HSBC Value | 2,500 | 0 (lumpsum only) |
| **Stop** | SBI Healthcare | 2,000 | 0 |
| **Stop** | DSP Healthcare | 2,500 | 0 |
| **Stop** | PGIM EM + Global | 3,000 | 0 |
| **Stop** | Invesco PSU | 1,000 | 0 |
| **Stop** | Transport + Flexi trackers | 4,000 | 0 |

**Target SIP: ~Rs 10–12K/mo** (core sleeves only) + deploy freed Rs 28K/mo to direct equity picks from Section 9 or Mirae US ETFs.

---

## 5. Target end-state (8 sleeves)

| Sleeve | Target fund | Target % of MF |
|---|---|---:|
| Core flexi | Parag Parikh Flexi Cap | 12% |
| Small-cap (single) | Bandhan Small Cap | 10% |
| Mid-cap | Invesco Mid Cap | 8% |
| Global — Asia ex-Japan | HSBC Asia Pacific | 8% |
| Global — US | Mirae FANG+ / S&P 500 ETF (stocks) | 8% |
| Sector — Healthcare | ICICI PHD | 8% |
| Sector — PSU | SBI PSU | 8% |
| Sector — Infra | ICICI Infrastructure | 5% |
| **Cash/liquid** | Liquid MF or STOCK_WALLET | 15% |

Everything else → switch out over 2–3 quarters (tax-aware).

---

## 6. Per-fund analysis

| Scheme | Value | P&L% | M1 | M2 | M3 | M4 | M5 | M6 | Score | Verdict | Action |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| Bandhan Small Cap | 71,397 | +2.0 | 4.8 | 5.0 | 4.0 | 4.0 | 2.0 | 3.0 | 77.6 | **Core hold** | Keep; only SC active fund |
| SBI PSU | 39,123 | +4.3 | — | — | — | — | — | — | 75.1 | **Core hold** | Continue Rs 2.5K SIP |
| Invesco Mid Cap | 36,713 | +1.4 | — | — | — | — | — | — | 75.8 | **Core hold** | Hold; overlaps Eternal in direct book |
| ICICI Bharat 22 FOF | 13,163 | +1.3 | — | — | — | — | — | — | 76.3 | **Core hold** | Continue Rs 1K SIP |
| Invesco Smallcap | 47,105 | +4.7 | 4.2 | 5.0 | 4.3 | 3.5 | 2.0 | 3.0 | 74.4 | Hold → **Trim** | Switch to Bandhan SC |
| ICICI PHD Healthcare | 40,612 | +4.1 | — | — | — | — | — | — | 73.5 | Hold | Continue Rs 2K SIP; sole healthcare fund |
| PGIM Emerging Markets FOF | 26,388 | +26.6 | — | — | — | — | — | — | 72.6 | Hold → **Trim** | Exit; overlaps global sleeve |
| ABSL PSU | 10,705 | +7.1 | — | — | — | — | — | — | 72.9 | Hold → **Exit** | Merge into SBI PSU |
| Quant Small Cap | 49,958 | +5.2 | 4.3 | 3.0 | 4.0 | 4.0 | 2.5 | 3.0 | 71.4 | Hold → **Trim** | Stop SIP; switch to Bandhan |
| Parag Parikh Flexi Cap | 52,774 | −4.0 | 3.4 | 4.0 | 3.7 | 3.5 | 2.0 | 2.5 | 65.1 | Hold | No new lumpsum; core flexi anchor |
| Motilal Oswal Midcap | 40,787 | **−9.4** | 4.0 | 4.0 | 3.0 | 3.0 | 2.2 | 2.5 | 62.0 | **Trim** | Stop SIP; switch to Invesco Mid Cap on recovery |
| Bandhan Value | 38,528 | −4.4 | — | — | — | — | — | — | 67.2 | **Trim** | Switch to HSBC Value |
| UTI Private Bank Index | 6,619 | **−9.1** | — | — | — | — | — | — | 67.3 | **Exit** | Switch to Invesco Mid Cap or exit |
| JioBlackRock Flexi Cap | 7,667 | −6.6 | — | — | — | — | — | — | 63.7 | **Exit** | Too small; switch to PPFAS |
| HDFC Flexi Cap | 5,742 | −6.9 | — | — | — | — | — | — | 63.7 | **Exit** | Switch to PPFAS |
| UTI Transport & Logistics | 3,687 | −7.8 | — | — | — | — | — | — | 60.1 | **Exit** | Duplicate theme; exit |
| ICICI Transport & Logistics | 4,979 | −3.1 | — | — | — | — | — | — | 60.8 | **Exit** | Cancel Rs 1K SIP; exit |
| HSBC Asia Pacific Ex-Japan | 49,496 | +17.9 | 2.5 | 4.0 | 5.0 | 4.0 | 2.0 | 2.0 | 68.0 | Hold | Continue Rs 4K SIP; best global performer |
| Edelweiss Greater China | 47,804 | +12.5 | 3.8 | 3.0 | 4.7 | 4.0 | 2.0 | 2.0 | 69.0 | Hold | Reduce SIP Rs 7.5K → Rs 2.5K |
| Edelweiss US Tech FOF | 35,340 | +21.2 | — | — | — | — | — | — | 68.4 | Hold → **Trim** | Stop SIP; use Mirae FANG ETF |
| Invesco Global Equity Income | 40,782 | +13.3 | — | — | — | — | — | — | 66.2 | Hold → **Trim** | Consolidate into HSBC Asia Pacific |
| Axis Greater China FOF | 33,732 | +13.1 | — | — | — | — | — | — | 66.2 | **Exit** | Duplicate of Edelweiss China |
| Invesco Contra | 19,932 | −5.8 | — | — | — | — | — | — | 65.7 | Hold | Watch; value exposure |
| SBI Healthcare | 25,038 | +9.8 | — | — | — | — | — | — | 69.7 | **Trim** | Stop Rs 2K SIP; merge to PHD |
| DSP Healthcare | 13,493 | +6.3 | — | — | — | — | — | — | 64.4 | **Trim** | Stop Rs 2.5K SIP; merge to PHD |
| HSBC Value | 22,499 | 0.0 | — | — | — | — | — | — | 64.4 | Hold | 5★ rated; stop SIP, hold position |
| Bandhan Infrastructure | 14,515 | −3.2 | — | — | — | — | — | — | 64.4 | Hold | Complements ICICI Infra |
| Invesco PSU | 13,033 | −0.7 | — | — | — | — | — | — | 64.4 | **Exit** | Cancel SIP; merge to SBI PSU |
| ICICI Infrastructure | 33,114 | +0.4 | — | — | — | — | — | — | 66.6 | Hold | Keep as infra sleeve |
| Kotak Global Innovation | 16,504 | +11.3 | — | — | — | — | — | — | 62.6 | **Exit** | Stop Rs 3K SIP; global sprawl |
| PGIM Global Equity Opps | 12,164 | +12.8 | — | — | — | — | — | — | 62.6 | **Exit** | Stop Rs 1K SIP |
| Franklin US Opportunities | 5,471 | +13.9 | — | — | — | — | — | — | 66.2 | **Exit** | Tracker; switch to Mirae ETF |
| JioBlackRock SC 250 Index | 9,758 | +2.4 | — | — | — | — | — | — | 64.4 | **Exit** | Stop Rs 1K SIP; redundant with Bandhan SC |
| JioBlackRock Midcap 150 Index | 9,516 | −0.5 | — | — | — | — | — | — | 68.0 | Hold → **Exit** | Redundant with Invesco Mid Cap |
| ABSL Defence Index | 10,087 | +0.9 | — | — | — | — | — | — | 68.0 | **Exit** | Thematic tracker; no SIP |
| Mirae Large & Midcap | 9,617 | −3.8 | — | — | — | — | — | — | 68.0 | **Exit** | Redundant; overlaps midcap sleeve |
| Invesco Technology | 7,866 | −4.1 | — | — | — | — | — | — | 68.0 | **Exit** | Small tracker |

*M1–M6 shown in full for top 10 enriched schemes; remainder scored from book-level heuristics. Full scores: `extracted/mf/_mf_principles_scores.json`.*

---

## 7. Cross-link with equity Section 9

| Equity Section 9 action | MF interaction |
|---|---|
| Rs 1L liquid MF from STOCK_WALLET | Prefer single liquid fund (not 37-scheme sprawl) |
| Deploy Rs 50K ECOS, Rs 18K Radiant, etc. | Pause new MF lumpsums until consolidation done |
| Borderline sells (Castrol, Coal India, Bikaji) | Frees capital; don't recycle into duplicate sector MF |
| 52% direct small-cap | **Freeze all small-cap MF SIPs** until direct book rebalanced to <45% |

---

## 8. Execution sequence (when you say go)

1. **Week 1** — Cancel 12 redundant SIPs (saves Rs ~28K/mo)
2. **Week 2** — Switch trackers <Rs 10K (UTI Transport, Franklin US, ABSL Defence, JioBlackRock indices)
3. **Month 1** — Switch Quant SC + Invesco SC → Bandhan SC (STCG if <1Y units; else FIFO)
4. **Month 2** — Exit Axis China, Invesco PSU, ABSL PSU; trim Motilal Midcap
5. **Ongoing** — Route freed SIP + liquid bucket into 8-sleeve target

---

*Session completed: 9 June 2026. Pipeline: `scripts/run_mf_pipeline.py`. Equity reference: `PORTFOLIO_REBALANCE_20260609.md`.*
