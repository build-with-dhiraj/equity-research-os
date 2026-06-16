---
note_type: dossier
ticker: TICKER
company: "Full Company Name"
sector: ""
status: researching            # researching | conviction | bench | pass | owned
conviction_level: 0            # 1 (speculative) … 5 (lifetime conviction)
filter_1_circle: ""            # pass | fail | partial — Circle of Competence
filter_2_moat: ""              # pass | fail | partial — Durable Moat
filter_3_owner_earnings: ""    # pass | fail | partial — Owner Earnings & Quality
filter_4_management: ""        # pass | fail | partial — Management & Capital Allocation
filter_5_margin_of_safety: ""  # pass | fail | partial — Margin of Safety / IV
filter_6_opportunity_cost: ""  # pass | fail | partial — Opportunity Cost
intrinsic_value_estimate: 0.0
current_price: 0.0
margin_of_safety_pct: 0.0      # (IV - price) / IV * 100 ; negative = overvalued
cites_principles: []           # array of atomic-note wikilinks the verdict rests on
kill_criteria: []              # the specific events/metrics that would make this NOT a holding
created: 2026-06-11
---

# Full Company Name (TICKER)

> [!info] Dossier snapshot
> Status: researching · Conviction: 0/5 · Sector:
> Filters — 1 Circle: · 2 Moat: · 3 OwnerEarnings: · 4 Management: · 5 MoS: · 6 OppCost:
> Intrinsic value: 0.0 · Current price: 0.0 · Margin of safety: 0.0%

## One-line thesis

The single load-bearing sentence: *why this could be a lifetime holding* (or why it isn't). If you can't write it cleanly, you don't have conviction yet — keep studying.

## What the business actually does (in plain terms)

Explain how the company makes money to someone with no finance background. No jargon. This is the Filter-1 evidence: if you can't write this paragraph cleanly, the business is outside your circle and the dossier stops here.

## The 6-filter walk-through

Run the [[buffett-munger-checklist]] in order. Stop and mark Pass/Bench if a business filter (1–4) fails cleanly.

### Filter 1 — Circle of Competence
Evidence that you understand the long-run economics. Verdict (pass/fail/partial) + the principle it rests on, e.g. [[circle-of-competence]].

### Filter 2 — Durable Moat
Which of the four sources (intangibles / switching costs / network effects / cost advantage)? What would breach it? Verdict + cited principle, e.g. [[invest-in-businesses-with-durable-moats]] / [[recognize-the-limits-of-moats]].

### Filter 3 — Owner Earnings & Quality of Earnings
Does reported profit convert to owner cash? Returns on capital? Verdict + cited principle, e.g. [[owner-earnings-matter-more-than-reported-earnings]].

### Filter 4 — Management & Capital Allocation
Rational, owner-aligned capital allocation? Governance? Verdict + cited principle, e.g. [[judge-management-by-capital-allocation-and-owner-treatment]].

### Filter 5 — Margin of Safety / Intrinsic Value
(Covered in detail in the next section — record the pass/fail verdict here.)

### Filter 6 — Opportunity Cost
Is it clearly better than your next-best existing idea? Verdict + cited principle, e.g. [[opportunity-cost-as-investment-filter]].

## Intrinsic value & margin of safety

State the method (DCF / reverse-DCF / multiples), the key assumptions (discount rate, growth, terminal), the intrinsic-value estimate, the current price, and the resulting margin of safety %. If no quantitative valuation exists yet, reason it qualitatively and flag: **"to verify with a real DCF."** Cite [[margin-of-safety]] / [[intrinsic-value]].

## What would make me NOT own it (kill criteria)

Munger's inversion applied to your own thesis. The specific, observable events / metrics / management actions that would break the thesis and remove this from candidacy. Mirror these into the `kill_criteria` frontmatter array.

- Kill criterion 1
- Kill criterion 2
- Kill criterion 3

## Open questions to research next

The honest list of what you don't yet know — the gaps between "interesting" and "conviction." Be specific; this is the study queue.

- Open question 1
- Open question 2

## Verdict

**Lifetime candidate / Bench / Pass** + conviction level (1–5), with the reasoning. A lifetime candidate clears Filters 1–4 cleanly AND has margin of safety at the current price (per the [[buffett-munger-checklist]] verdict rule).

---

## Linked pipeline data

- 7-factor rubric scores + valuation verdict: `extracted/_principles_scores_v2.json` (or `extracted/_holdings_principles_scores.json` for owned names) → `TICKER`
- Pipeline rank: `extracted/_final_v2.json`
- Reverse-DCF / DCF read: `extracted/valuation/v2/*.json`
- Live financials: `extracted/enriched/batch_*.json`

> [!quote] Munger reminder
> "Invert, always invert." The kill-criteria section is the most important part of this dossier. If you can't name what would make you sell, you haven't understood the business well enough to buy it.
