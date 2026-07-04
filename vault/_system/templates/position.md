---
note_type: position
ticker: TICKER
company: "Full Company Name"
sector: ""
date_opened: 2026-06-09
avg_cost: 0.0
current_price: 0.0
market_value: 0.0
quantity: 0
master_score: 0
cites_principles: []
verdict: ""
status: draft
created: 2026-06-09
---

# Full Company Name (TICKER)

> [!warning] RETIRED template (PW-26, 2026-07-03)
> The `position` note type and the `positions/` folder are **retired** (never integrated; superseded v1 7-factor rubric). Do **not** author new stock theses from this template. The canonical stock-thesis carrier is now the **dossier** — use `_system/templates/candidate-dossier.md`, which writes `research/dossiers/<TICKER>.md` (`note_type: dossier`). See `vault/CLAUDE.md` §3 and `_archive/positions/README.md`. This template is kept only so archived `_archive/positions/*.md` notes remain interpretable.

> [!info] Position snapshot
> Quantity: 0 · Avg cost: 0.0 · Current price: 0.0 · Market value: 0.0 · P&L %: 0.0%
> Master score (from pipeline): 0 · Sector: 
> Date opened: 2026-06-09 · Status: draft

## Thesis (one paragraph)

A 3-5 sentence "why I own this" stated in your own words. This is the load-bearing claim. If you can't write it cleanly, you don't have conviction.

## Principles this thesis rests on

The integration layer with the wisdom vault. Each bullet links to an atomic principle and explains in one phrase WHY this principle is decisive for this position.

- [[ATOMIC-PRINCIPLE-SLUG]] — how this principle applies to this company (one phrase)
- [[ANOTHER-PRINCIPLE]] — how it applies
- [[A-THIRD-PRINCIPLE]] — how it applies

Minimum: 2 principles. If you can't cite 2, your thesis is narrative, not reasoned.

## What would invalidate the thesis

The bear case you'd actually respect. Munger's inversion principle applied to your own position. Name the specific events / metrics / management actions that would make you sell.

- Trigger 1
- Trigger 2
- Trigger 3

## Sizing rationale

Why is this position the size it is? Connect to portfolio-level concentration discipline.

## Linked pipeline data

- Substack consensus & master score: see `extracted/_final_v2.json` for `TICKER`
- Live financials: `extracted/enriched/batch_*.json`
- Valuation read: `extracted/valuation/v2/*.json`
- Stock-pick-ranker rubric scores: `extracted/_principles_scores_v2.json`

## Review log

| Date | What happened | Action taken | Thesis still intact? |
|---|---|---|---|
| 2026-06-09 | Position opened | — | yes |

## Status transitions

- `draft` — thesis written but not yet pressure-tested
- `reviewed` — read end-to-end, principles vetted against atomic notes, bear case considered honestly
- `evergreen` — held through ≥1 macro shock without thesis change; OR position closed and post-mortem written

---

> [!quote] Munger reminder
> "Show me the incentive and I'll show you the outcome." This applies to YOUR incentives as much as management's. What would make you blind to a thesis breakage?
