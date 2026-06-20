# Portfolio Consolidation — 19 June 2026

> **Purpose:** Concentrate the equity book into researched Action Dashboard names by selling small/unresearched positions and off-dashboard bets with poor MoS. Fifteen large off-dashboard holdings were onboarded to the dashboard via full v2 machinery.

---

## TL;DR

| Metric | Value |
|--------|------:|
| **IND_STOCK line items** | 107 (96 equities + 11 ETFs) |
| **On Action Dashboard (held)** | 43 names · ~₹6.0L |
| **Off dashboard (held)** | 53 names · ~₹4.5L |
| **Dashboard size (after publish)** | **209 stocks** (+15 new) |
| **Immediate sell sweep (Track A)** | 38 names · ~₹1.01L |
| **Trim on-dashboard micro (<₹5K)** | 28 names · ~₹0.49L |
| **T1 sell/trim after v2 (Track C)** | 11 names · ~₹2.71L |
| **Total capital if all recommended sells execute** | **~₹4.20L** |
| **ETFs/REITs** | 11 · ~₹1.81L — **held** (separate allocation) |

---

## What was done (machinery)

### Track A — Mechanical inventory
- [`extracted/portfolio/holdings_inventory_20260619.json`](extracted/portfolio/holdings_inventory_20260619.json) — INDmoney snapshot, ticker-mapped, tiered T1/T2/T3
- [`extracted/portfolio/sell_list_20260619.json`](extracted/portfolio/sell_list_20260619.json) — sell_now / trim / sell_after_triage buckets

### Track B — Full v2 onboarding (15 names)
**11 new dossiers:** TITAGARH, FEDERALBNK, TATACOMM, RAILTEL, RVNL, SWIGGY, STLTECH, NMDC, ZOMATO, TIMETECHNO, PARADEEP

**4 publish-only:** RELIANCE, HDFCBANK, RATEGAIN, ANGELONE (existing dossiers)

Fundamentals: [`extracted/portfolio/fundamentals_holdings_t1_20260619.json`](extracted/portfolio/fundamentals_holdings_t1_20260619.json)

### Track C — Re-grade & publish
- Full re-rank of **209** dashboard rows from dossier frontmatter
- Sheet backup: `extracted/dengine/backup_consolidation_20260619/`
- Dashboard + Conv + Deep tabs published
- P/Q/R multiples + avg cost filled for 15 new rows
- LanceDB reindexed (11 new dossier heads embedded)

---

## T1 off-dashboard — final sell/hold (post v2)

| Ticker | Value | Verdict | Action | Rationale |
|--------|------:|---------|--------|-----------|
| **TITAGARH** | ₹71K | AVOID | **SELL** | IV-high ₹520 vs live ~₹937; cyclical OEM, conv 2 |
| **FEDERALBNK** | ₹34K | WATCH | Hold, don't add | Fair bank; buy-below ₹172 vs live ~₹321 |
| **RELIANCE** | ₹33K | WATCH | **Sell or trim** | Live > IV-high ₹1,221; complex conglomerate conv 2 |
| **TATACOMM** | ₹33K | WATCH | **Sell or trim** | Live > IV-high; leverage + demanding multiple |
| **RAILTEL** | ₹32K | WATCH | **Sell or trim** | MoS −50%; PSU priced for perfection |
| **RVNL** | ₹25K | WATCH | **Sell or trim** | MoS −295%; order book ≠ owner earnings |
| **SWIGGY** | ₹20K | WATCH | **Sell or trim** | Loss-maker platform; MoS −55% |
| **ANGELONE** | ₹18K | AVOID | **SELL** | IV-high ₹175 vs live ~₹355 |
| **STLTECH** | ₹17K | AVOID | **Sell or trim** | P/E ~596; already trimmed 70% in Jun rebalance |
| **NMDC** | ₹12K | WATCH | Hold, don't add | Cyclical value; mid-cycle IV ~₹86 |
| **ZOMATO** | ₹11K | WATCH | **Sell or trim** | Profitless growth; live > reverse-DCF base |
| **TIMETECHNO** | ₹11K | WATCH | Hold, don't add | Modest +8% MoS to base IV; already on dashboard |
| **PARADEEP** | ₹10K | WATCH | Hold, don't add | Turnaround; FCF negative — don't add |
| **HDFCBANK** | ₹9K | WATCH | Hold, don't add | Buy-below ₹457 vs live ~₹781 |
| **RATEGAIN** | ₹9K | AVOID | **SELL** | IV-high ₹810 vs live ~₹825 |

Full machine-readable decisions: [`extracted/portfolio/sell_hold_decisions_20260619.json`](extracted/portfolio/sell_hold_decisions_20260619.json)

---

## Track A — Sell now (38 names · ~₹1.01L)

Off-dashboard positions **< ₹5K** or T2 **₹5–10K** without dossier — e.g. SUZLON, PAISALO, LEMONTREE, BEL, VEDL stubs, BAJFINANCE, AWL, and 30+ similar. See `sell_list_20260619.json` → `sell_now`.

---

## Trim — on-dashboard micro (< ₹5K · ~₹0.49L)

Sell to concentrate into meaningful positions: ECOS, PTC, NORTHARC, BIKAJI, PRAJIND, UJJIVANSFB, MARKSANS, etc. (28 names). Capital better deployed into sized winners.

---

## Reallocation priorities (Track D)

**Freed capital target:** ~₹4.2L if all sells execute (before tax).

### Tier 1 — add / size up (dashboard, near buy-below)

| Priority | Ticker | Verdict | Conv | Live vs buy-below | Held? | Suggested max size |
|----------|--------|---------|------|-------------------|-------|--------------------|
| 1 | **INDIAMART** | COMPOUND | 4 | **In buy zone** (~₹2,105 vs ₹2,125) | No | **3–5%** of equity book |
| 2 | **REPCOHOME** | WATCH | 2 | **Below buy-below** (~₹393 vs ₹444) | Yes | **2–3%** (size up) |
| 3 | **JYOTHYLAB** | WATCH | 3 | At buy-below (~₹202) | Yes | Hold / small add |
| 4 | **IKS** | WATCH | 4 | Research core | Yes | Hold; trim only on thesis break |
| 5 | **IGI** | WATCH | 4 | Research core | Yes | Hold; largest position OK if thesis intact |

### Tier 2 — watchlist adds on dips (not at buy-below yet)

DAMCAPITAL, PFC, RECLTD, NEWGEN, UNIECOM — conv 3, within 12–20% of buy-below.

### Do NOT recycle proceeds into

- New off-dashboard themes until they clear dashboard bar
- Rail PSU cluster (RAILTEL, RVNL, TITAGARH) — duplicate thesis, all failed MoS
- Loss-making platforms at heroic prices (SWIGGY, ZOMATO) unless burn inflects and price resets

### ETFs (~₹1.81L)

Default **hold** gold/silver/nifty sleeves unless you explicitly want a 100% direct-equity book.

---

## Execution checklist

1. **Execute Track A sells** in INDmoney (~₹1.5L freed incl. trims)
2. **Execute T1 SELLs:** TITAGARH, ANGELONE, RATEGAIN (clear AVOID)
3. **Execute T1 trims/sells:** RELIANCE, TATACOMM, RAILTEL, RVNL, SWIGGY, STLTECH, ZOMATO (~₹2.1L)
4. **Hold** FEDERALBNK, NMDC, TIMETECHNO, PARADEEP, HDFCBANK until buy-below (or sell if you want zero off-dashboard)
5. **Deploy** into INDIAMART (priority 1) + size REPCOHOME + existing IKS/IGI on weakness

---

## Track D — Held34 study-list onboarding (19 Jun 2026, same day)

**Goal:** Add all held equities not on the Action Dashboard (33 tickers) with full v2 machinery — study-list coverage, not buy signals. Sell lists updated in parallel.

| Metric | Value |
|--------|------:|
| **Added to dashboard** | **33** tickers (32 new dossiers + LEMONTREE publish-only) |
| **Excluded** | CASTROLIND (already on sheet); PARASDEF (covered by PARAS row) |
| **Dashboard size after publish** | **241** ranked stocks |
| **Held equities on dashboard** | **~91/92** unique tickers (~99% by count) |
| **New dossiers** | 32 (`vault/research/dossiers/*.md`) with binding `32_consult_brain.py` |
| **Verdict mix (held34 batch)** | Mostly **AVOID** (legacy micro bets); WATCH: BAJFINANCE, SUZLON, PAISALO, ASHOKA, FINCABLES, PNBHOUSING, JKIL |
| **Sheet backup** | `extracted/dengine/backup_held34_20260619_131151/` |
| **Post-publish audit** | 0 not-rankable · 0 sheet↔dossier drift |
| **Sell refresh** | `extracted/portfolio/sell_list_held34.json` (45 sell_now after v2 grades) |

**Scripts:** `build_held34_preflight.py` → `run_held34_dossier_batch.py` (W1–W3) → `build_consolidation_publish.py --tag held34` → `multi_insert_*` → `refresh_sell_lists_held34.py`

---

## Artifacts index

| File | Purpose |
|------|---------|
| `extracted/portfolio/holdings_inventory_20260619.json` | Full holdings map |
| `extracted/portfolio/sell_list_20260619.json` | Mechanical sell buckets |
| `extracted/portfolio/stage0_scope_t1_20260619.json` | T1 scope + models |
| `extracted/portfolio/v2_regrade_20260619.json` | All 209 dashboard grades |
| `extracted/portfolio/consolidation_order_20260619.json` | Publish order |
| `extracted/portfolio/sell_hold_decisions_20260619.json` | Final sell/hold matrix |
| `extracted/dengine/backup_consolidation_20260619/` | Pre-publish sheet backup |
| `extracted/portfolio/stage0_scope_held34.json` | Held34 scope (33 tickers, waves) |
| `extracted/portfolio/holdings_inventory_held34.json` | Latest INDmoney holdings map |
| `extracted/portfolio/dashboard_order_held34.json` | 241-row publish order |
| `extracted/portfolio/sell_list_held34.json` | Post-held34 sell buckets |
| `extracted/dengine/backup_held34_20260619_131151/` | Pre-held34 sheet backup |
| `data/scripts/run_held34_dossier_batch.py` | Brain-bound dossier batch runner |
| `data/scripts/build_consolidation_publish.py` | Re-grade builder |
| `data/scripts/build_consolidation_companion.py` | Conv/Deep companion builder |

---

## CIO note

Your math is right: a ₹1,000 position that 10× yields only ₹9,000. At **₹5K minimum**, even a 5× is ₹25K — still noise in a ₹10L+ book. The dashboard is now the single research surface (**241 names** after Track D); concentration belongs in **INDIAMART (COMPOUND)**, **IKS/IGI/REPCOHOME**, and names at or below buy-below — not in 50+ tracker lines or duplicate rail PSUs priced for hope.
