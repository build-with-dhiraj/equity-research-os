# Substack Stock Picks — Project Context & Resume Guide

> **Purpose:** Handoff document for Cursor Cloud / Desktop / Claude Code sessions working on the same `/Users/Dhiraj/dev/invest` workspace. Read this **before** editing `Substack_Stock_Picks.xlsx` or running the ranking pipeline.
>
> **Last updated:** 2026-06-11 (assembled from workspace files, agent transcripts, and restored `extracted/` JSON)

---

## North Star

Build a **repeatable Indian-equity research pipeline** that:

1. Scrapes **Substack investor newsletters** for stock picks + thesis
2. Enriches each name with **live FY26 financials** (Screener.in primary)
3. Scores on a **7-factor Munger/Buffett principles rubric** (mapped to vault themes)
4. Values with **method-appropriate** forward + reverse DCF (or P/B, EV/Sales, yield)
5. **Re-ranks the full universe** (ranking is relative — never append-only)
6. Publishes to **`Substack_Stock_Picks.xlsx`** (human-readable deliverable)

The workbook is a **rendering**. The JSON under `extracted/` is the **source of truth**.

---

## Master deliverable

| Artifact | Path | Status (Jun 11) |
|----------|------|-----------------|
| Excel workbook | `/Users/Dhiraj/dev/invest/Substack_Stock_Picks.xlsx` | **Present** — last modified **Jun 8 07:24** |
| Pipeline skill | `~/.claude/skills/stock-pick-ranker/SKILL.md` | Canonical workflow + hard rules |
| DCF engine | `~/.claude/skills/creating-financial-models/dcf_model.py` | Bug-fixed model (dep ≠ capex; terminal WC fix) |
| JSON truth | `/Users/Dhiraj/dev/invest/extracted/` | **Restored Jun 11** from `~/.Trash/invest/extracted/` (was missing) |

### Workbook — 9 sheets (45 stocks in v2 ranking)

| Sheet | Rows (approx) | Role |
|-------|---------------|------|
| Stock Picks | 46 | Author-reported thesis snapshot per pick |
| Principles (MindSnacks) | 9 | Philosophy reference (MindSnacks essays) |
| Appendix | 39 | Excluded / paywalled / thematic posts |
| Master Ranking | 50 | Pure principles score + hotness (pre-valuation blend) |
| What's Hot | 66 | Cross-author theme frequency |
| Live Financials (Jun 2026) | 46 | Screener-sourced hard data |
| Valuation (DCF) | 18 | Forward-DCF detail (subset) |
| Final Ranking | 50 | **Superseded** v1 ranking |
| **Final Ranking v2** | 50 | **Definitive** — rank + valuation verdict |

Schema details: `~/.claude/skills/stock-pick-ranker/references/workbook-schema.md`

---

## How the workbook was built (pipeline stages)

Built primarily **Jun 7–8, 2026** in a long Claude Code session (before most Cursor transcripts). Hardened into the `stock-pick-ranker` skill afterward.

| Stage | What | Output |
|-------|------|--------|
| **1 — Scrape** | 6 Substack authors via public JSON API (`scripts/substack_fetch.py`) | `extracted/<author>.json` |
| **2 — Consolidate** | Dedup to one row per stock; merge multi-author picks | `_consolidated.json` |
| **3 — Themes** | Cross-author frequency / theme clustering | `_frequency_themes.json` |
| **4 — Enrich** | Live financials per stock (High confidence rule) | `enriched/batch_*.json` |
| **5 — Score** | 7 factors F1–F7, 1–5 each | `_principles_scores_v2.json` |
| **6 — Master rank** | 85% principles + 15% hotness | `_ranked_v2.json` |
| **7 — Value** | Forward + reverse DCF by stock type | `valuation/v2/g*.json` + runners |
| **8 — Final rank** | Reliability-weight valuation into F2 (MoS) | `_final_v2.json` |
| **9 — Publish** | Append data sheets; recompute ranking sheets | `Substack_Stock_Picks.xlsx` |

### Substack sources scraped (6 authors)

| File | Handle (approx) |
|------|-----------------|
| `dhruva.json` | Dhruva |
| `gauravtambade.json` | Gaurav Tambade |
| `karanshah137.json` | Karan Shah |
| `mindsnacksblog123.json` | MindSnacks |
| `themegatrendinvestor.json` | The Megatrend Investor |
| `vaibhavtambade.json` | Vaibhav Tambade |

Paid post bodies are paywalled — user must paste manually. **Never invent financial figures.**

### Cross-author themes (8 canonical groups)

From `_frequency_themes.json`:

1. Financial Infrastructure & Lenders (RTAs, cash logistics, NBFCs, banks)
2. Power, Grid & Transformers
3. Recycling & Circular Economy
4. Energy-Transition Materials / EV & BESS / Battery Chemicals
5. Specialty Manufacturing & Capital Goods
6. AI Data Centers & Compute
7. Healthcare (distribution & health-IT)
8. Consumer / D2C / Brands

---

## Scoring & ranking math (v2 — current)

### 7-factor rubric (weights)

| Factor | Weight | Theme / source |
|--------|--------|----------------|
| F1 Moat | 0.20 | `vault/_moc/themes/moats.md` |
| F3 Capital efficiency | 0.20 | `capital-allocation.md` |
| F2 Margin of safety | 0.15 | `margin-of-safety.md` (+ valuation blend) |
| F4 Antifragility | 0.15 | `temperament-and-patience.md` |
| F6 Management | 0.10 | skin-in-game |
| F5 Asymmetry | 0.10 | |
| F7 Convergence | 0.10 | 2nd-level thinking |

Full anchors: `~/.claude/skills/stock-pick-ranker/references/rubric.md`

### Master score

- `principles_score` = weighted F1–F7 → /100
- `hotness` = theme heat + cross-author overlap + corpus mentions
- `master` = **85%** principles + **15%** hotness
- After valuation: `f2_blended` replaces raw F2 using reliability-weighted `valuation_score_1to5`
- `master_new` → `new_rank` in `_final_v2.json`

Implemented in: `~/.claude/skills/stock-pick-ranker/scripts/rank.py`

### Valuation methods by stock type

| Type | Method | Notes |
|------|--------|-------|
| Profitable non-financial | Forward DCF + reverse DCF | Set `depreciation_percent` ≈ true D&A |
| Bank / NBFC / power-trading | Justified P/B vs ROE | No DCF |
| Loss-maker | EV/Sales | No DCF |
| InvIT | Distribution yield vs required | |
| Cyclical / commodity | Reverse DCF on through-cycle margin | Flag Low confidence |

Reliability blend weights (valuation → F2): High ~0.55, Med ~0.40, artifact/Low ~0.20, EV/Sales ~0.25, P/B/yield ~0.45.

Details: `references/valuation.md` + `scripts/valuation_runner.py`

### v2 universe snapshot (45 stocks, Jun 8 build)

**Top 10 by `new_rank`:**

| Rank | Company | Master v2 | Valuation verdict |
|------|---------|-----------|-------------------|
| 1 | International Gemmological Institute (IGI) | 84.6 | Undemanding |
| 2 | MSTC Limited | 80.8 | Heroic |
| 3 | Shilchar Technologies | 79.0 | Heroic |
| 4 | CAMS | 78.0 | Heroic |
| 5 | Ajax Engineering | 73.0 | Heroic |
| 6 | IKS Health | 73.0 | Demanding |
| 7 | Sharda Cropchem | 72.6 | Heroic |
| 8 | ECOS Mobility & Hospitality | 72.5 | Undemanding |
| 9 | Hindustan Copper | 70.6 | Heroic |
| 10 | Waaree Renewable Technologies | 70.5 | Undemanding |

**Verdict distribution:** Heroic 32 · Undemanding 7 · Demanding 3 · others 3

**Methods:** reverseDCF 31 · forward+reverse DCF 8 · justifiedPB 3 · EV/Sales 2 · yield 1

Interpretation baked into the pipeline: **quality is the backbone; valuation is an overlay** (~15% of rank move). Many high-quality picks show **Heroic** reverse-DCF because FY26 India small/mid-cap rally priced in aggressive growth.

---

## JSON file map (`extracted/`)

| File | Role |
|------|------|
| `<author>.json` | Raw scraped picks per publication |
| `_consolidated.json` | 45 deduped stocks + appendix + principles refs |
| `_frequency_themes.json` | Theme heat map |
| `enriched/batch_1.json` … `batch_7_topup.json` | Live financials batches |
| `_principles_scores.json` | v1 scores (kept for diff) |
| `_principles_scores_v2.json` | **v2 scores** |
| `_ranked.json` / `_ranked_v2.json` | Pre/post valuation master ranks |
| `_final.json` | v1 final (superseded) |
| `_final_v2.json` | **v2 final ranking** ← render Final Ranking v2 from this |
| `valuation/v2/g1.json` … `g6.json` | Per-group reverse-DCF outputs |
| `valuation/v2/run_g1.py` … `run_g5.py` | Group valuation runners |

### Parallel artifacts (NOT Substack pipeline — related work)

| File | Added | Purpose |
|------|-------|---------|
| `enriched/batch_8_holdings.json` | Jun 10 | Live enrichment for 18 **portfolio** holdings |
| `_holdings_principles_scores.json` | Jun 10 | 21 Tier-1 holdings scored on same rubric |
| `extracted/mf/*` | Jun 9–10 | Mutual fund deep-dive (separate pipeline) |

---

## Hard rules (do not break)

1. **No fabricated numbers** — cite Screener/Moneycontrol or leave blank
2. Use **`/usr/bin/python3`** for numpy/pandas/openpyxl (other Pythons on this Mac lack them)
3. **Import** `creating-financial-models/dcf_model.py` — do not reimplement DCF
4. **Re-rank entire universe** when adding stocks
5. **Preserve workbook** — append data sheets, recompute derived sheets; never wipe unrelated content
6. **Paid Substack** = user paste only
7. Parallel subagents for scrape/enrich/score/valuate (~6–8 stocks per batch)

---

## Environment & tooling

```bash
# Python for pipeline scripts
/usr/bin/python3 ~/.claude/skills/stock-pick-ranker/scripts/rank.py ...
/usr/bin/python3 ~/.claude/skills/stock-pick-ranker/scripts/append_workbook.py ...

# Project MCP (live portfolio cross-check)
# .cursor/mcp.json and .mcp.json → https://mcp.indmoney.com/mcp (OAuth)
```

Whitelisted domains in `.claude/settings.local.json`: screener.in, tickertape, moneycontrol, substack.com, etc.

---

## What happened after the workbook (Jun 9–11 sessions)

The workbook build **completed Jun 8**. Subsequent Cursor agent work **used** the ranking output but did not extend the sheet:

### Agent chat index (28 transcript files in this project)

| Chat ID | Focus | Relevance to sheet |
|---------|-------|-------------------|
| [Main invest session Jun 9](3cf329b7-c4b5-46fc-b9f5-f7296a2d50da) | Workspace study, INDmoney MCP, holdings analysis, STLTECH deep dive, MF pipeline, vault MOCs | Cross-referenced `_final_v2.json` with live holdings; scored portfolio on same rubric |
| [Rebalance §9 continuation](35494f08-12c1-4bdc-a394-0014bc96bc52) | Portfolio rebalance §9 continuation | Used Substack ranks for ECOS/Radiant/PTC deploy plan |
| [Workspace + INDmoney report](595a7521-4b93-41c8-bf5c-69e60b0947a0) | Workspace deep study + INDmoney investment report | Linked sheet to live portfolio |
| Subagents | Vault personas/MOCs, STLTECH research, loss triage, MF enrichment | Adjacent; rubric alignment |

### Portfolio integration (Jun 9)

- Cross-referenced **top-25 Substack picks** vs INDmoney `IND_STOCK` holdings
- Applied same 7-factor rubric to **21 Tier-1 holdings** → `_holdings_principles_scores.json`
- Major rebalance session: `PORTFOLIO_REBALANCE_20260609.md`
- Section 9 pending items analyzed: `SECTION_9_CONTINUATION_20260609.md`, `CATALYST_CALENDAR_20260609.md`
- **Recommended deploys from Substack pipeline:** ECOS (#8 Undemanding), Radiant (#18), PTC (#15), HDFC Bank anchor — **awaiting user trade confirmation**

### STLTECH case study (Jun 9)

Deep research on Sterlite Technologies using same DCF engine + rubric. Output: `/Users/Dhiraj/Documents/STLTECH_Research_20260609/REPORT.md`. Verdict: partial trim (60–65% sell), not full exit. **STLTECH is not in the Substack top-25** — it was an existing holding.

### MF pipeline (Jun 9–10)

Separate from the Excel workbook: `extracted/mf/` — overlap matrix, cost audit, principles scores for 37 MF schemes. See `MF_PORTFOLIO_REVIEW_20260609.md` if present.

---

## Known gaps & landmines

| Issue | Detail |
|-------|--------|
| **JSON was in Trash** | On Jun 11, pipeline JSON lived only in `~/.Trash/invest/extracted/` — restored to workspace. If files vanish again, check Trash first. |
| **Documents/invest duplicate** | Some Jun 9 files were written to `/Users/Dhiraj/Documents/invest/` when workspace path was ambiguous. Canonical workspace is `/Users/Dhiraj/dev/invest/`. |
| **Heroic verdict overload** | 32/45 names Heroic — reverse-DCF reflects market-implied growth in a hot market; don't misread as "bad business" |
| **MSTC #2 but Heroic** | High principles + extreme valuation = classic pipeline tension |
| **Final Ranking sheet** | v1 superseded; use **Final Ranking v2** only |
| **Valuation (DCF) sheet** | Only 18 rows — not every stock has forward-DCF detail row |
| **Paid Substack gaps** | Some author picks may be missing from scrape |

---

## Resume protocol — what to do next

### If adding new stocks or Substack authors

1. Read `~/.claude/skills/stock-pick-ranker/SKILL.md`
2. Run stages 1–8 (scrape → enrich → score → value → `rank.py`)
3. Merge into existing JSON; **re-rank all 45+ stocks**
4. `append_workbook.py` + verify 9 sheets
5. Cross-check vs INDmoney holdings if MCP connected

### If refreshing financials only

1. Re-enrich all stocks (new `Live Financials (<month>)` sheet — don't overwrite history sheet per schema)
2. Re-score + re-value + full re-rank
3. Re-render workbook

### If user asks "which Substack picks do I own?"

1. `extracted/_final_v2.json` for ranks
2. INDmoney `networth_holdings` asset_type `IND_STOCK`
3. Fuzzy match company names (see transcript 3cf329b7 smoke-test logic)

### Pending user decisions (from rebalance, not sheet work)

- Sell 3 borderlines (Castrol, Coal India, Bikaji)?
- Deploy Rs 2.06L liquid per Section 9.2 plan?
- Tier-3 sweep vs size-up Substack overlaps?

---

## Quick commands

```bash
cd /Users/Dhiraj/dev/invest

# Inspect workbook
/usr/bin/python3 -c "
import openpyxl
wb = openpyxl.load_workbook('Substack_Stock_Picks.xlsx', read_only=True, data_only=True)
for s in wb.sheetnames:
    ws = wb[s]
    print(s, ws.max_row, 'x', ws.max_column)
"

# Top 15 from JSON truth
/usr/bin/python3 -c "
import json
for r in sorted(json.load(open('extracted/_final_v2.json'))['final_v2'], key=lambda x: x['new_rank'])[:15]:
    print(r['new_rank'], r['company'][:40], r['master_new'], r.get('v2_verdict'))
"
```

---

## For Cloud / Desktop agents

**Paste this at session start:**

> Read `/Users/Dhiraj/dev/invest/SUBSTACK_STOCK_PICKS_CONTEXT.md` and `~/.claude/skills/stock-pick-ranker/SKILL.md`. The Excel workbook is a rendering of `extracted/_final_v2.json`. JSON source of truth was restored Jun 11. Do not edit the xlsx without re-running the full re-rank pipeline. Portfolio rebalance decisions are in `PORTFOLIO_REBALANCE_20260609.md` §9.
