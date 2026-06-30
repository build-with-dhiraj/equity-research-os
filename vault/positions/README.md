# Positions

This folder holds **stock-thesis notes** — the integration layer between the wisdom vault and the parent investing workspace at `/Users/Dhiraj/dev/invest/`.

Every position you hold (or are seriously considering) gets a `<TICKER>.md` note here that cites the Munger/Buffett principles your thesis rests on.

> [!important] The load-bearing field is `cites_principles`
> A position note without ≥2 principle wikilinks is a *narrative*, not a *reasoned thesis*. The `_system/vault.base` dashboard has a "Positions without principles" view to surface incomplete ones.

## What a position note looks like

Use `_system/templates/position.md` as the starting point. Required frontmatter (see [[CLAUDE]] Section 4.2):

```yaml
---
note_type: position
ticker: TICKER
company: "Full Company Name"
sector: ""
date_opened: YYYY-MM-DD
avg_cost: 0.0
current_price: 0.0
market_value: 0.0
quantity: 0
master_score: 0                     # from extracted/_final_v2.json
cites_principles: []                # wikilinks to atomic notes — minimum 2
verdict: ""
status: draft
---
```

The body has 5 fixed sections (see template): Thesis · Principles this thesis rests on · What would invalidate the thesis · Sizing rationale · Linked pipeline data · Review log.

## Why this folder exists

The Connecting Dots and Council of Mentors vaults at `/Users/Dhiraj/dev/connecting-dots/` and `/Users/Dhiraj/dev/mentors/` did NOT have this layer. They had wisdom but no place to *operationalize* it.

The pattern here:

```mermaid
flowchart LR
    Position["positions/TICKER.md<br/>cites_principles:<br/>[[circle-of-competence]],<br/>[[margin-of-safety]]"]
    Theme["_moc/themes/circle-of-competence.md"]
    Atomic["mentors/MENTOR/atomic/principle.md"]
    Raw["mentors/MENTOR/raw/source.md"]
    Position -->|wikilink| Theme
    Position -->|wikilink| Atomic
    Atomic -->|themes:| Theme
    Atomic -->|source_note:| Raw
```

Result: every investment thesis is forensically traceable from ticker → principles → atomic notes → original verbatim source.

## Integration with the investing pipeline

The parent workspace has a mature pipeline at `/Users/Dhiraj/dev/invest/extracted/`. A position note links to the relevant JSONs:

| Pipeline file | What it gives you |
|---|---|
| `extracted/_final_v2.json` | The Substack-pipeline ranking and master score for any covered ticker |
| `extracted/enriched/batch_*.json` | Live financials (P/E, ROCE, OPM, D/E, promoter holding, etc.) per stock |
| `extracted/valuation/v2/*.json` | Reverse-DCF / forward DCF / EV-Sales / yield-based valuation reads |
| `extracted/_principles_scores_v2.json` | The 7-factor rubric scores (F1-F7) per stock |
| `extracted/_holdings_principles_scores.json` | The same applied to your actual holdings (from prior session) |
| `PORTFOLIO_REBALANCE_*.md` | Session-level rebalance decisions |

The position note's `cites_principles:` field is the wisdom-vault equivalent of the rubric's F1/F2 anchors. The pipeline says "F1 Moat = 4.5 / 5"; the position note says "the F1 score is high because of [[moats]] applied to <company>'s specific market structure, via [[atomic-note-about-moat-source]]."

## When to write a position note

| Situation | Position note appropriate? |
|---|---|
| You're considering a new stock seriously enough to research | Yes — write a `draft` note even before buying |
| You already own a position and the pipeline ranks it | Yes — backfill a note citing the principles you relied on |
| You're closing a position | Yes — update the existing note with a "post-mortem" section, move `status` to `evergreen` if the thesis played out as expected |
| You sold a tiny tracker position (<Rs 2K) on a portfolio-cleanup pass | No — not worth the overhead |
| You're idly curious about a stock | No — write atomic notes about *principles* instead, those are reusable |

## When NOT to use this folder

This folder is for **stock theses**. It is NOT for:

- Market commentary, macro views (use `_moc/themes/` instead)
- General "investing journal" entries (use `/Users/Dhiraj/dev/invest/` root-level docs)
- Munger/Buffett wisdom (use `mentors/<slug>/atomic/`)
- The session log (lives at `/Users/Dhiraj/dev/invest/PORTFOLIO_REBALANCE_*.md`)

## Naming convention

`<TICKER>.md` — uppercase ticker as the filename. Examples:
- `STLTECH.md`
- `IGIL.md`
- `IKS.md`
- `TRENT.md`

For non-ticker investments (InvITs, mutual funds, bonds): use the closest-equivalent identifier — `ALTIUS-INVIT.md`, `BOND-NCD-2027.md`, etc.

## Linking from a position note

Two link patterns matter:

1. **To atomic principles** (what the thesis rests on) — these go in `cites_principles:` frontmatter array AND in the "Principles this thesis rests on" section body.

2. **To pipeline data files** — use Markdown links, not wikilinks, since these aren't vault notes:
   ```markdown
   See `/Users/Dhiraj/dev/invest/extracted/enriched/batch_8_holdings.json` for FY26 fundamentals.
   ```

## Maintenance

| Cadence | What |
|---|---|
| When opening a position | Write a `draft` note |
| Monthly | Review draft notes; promote to `reviewed` once the thesis is read end-to-end and pressure-tested |
| When closing a position | Add post-mortem section; transition to `evergreen` if the thesis played out as expected (intellectual honesty matters more than the financial outcome) |
| Weekly | Open `_system/vault.base` "Positions without principles" view; force-close any thesis you can't anchor in ≥2 principles |

## Example position note (hypothetical, illustrative only)

Here's what a complete position note looks like — DO NOT take this as real investment guidance; it's only a structural example:

```markdown
---
note_type: position
ticker: EXAMPLE
company: "Example Corp"
sector: "Consumer Discretionary"
date_opened: 2026-06-09
avg_cost: 100.0
current_price: 150.0
market_value: 15000.0
quantity: 100
master_score: 75
cites_principles:
  - "[[example-atomic-on-brand-moat]]"
  - "[[example-atomic-on-circle-of-competence-test]]"
verdict: "Buy and hold for 5+ yr compounding"
status: draft
created: 2026-06-09
---

# Example Corp (EXAMPLE)

## Thesis (one paragraph)

Example Corp has a category-defining brand in a growing consumer market;
the brand is decades old, sticky with consumers, and the moat is widening
as competitors fragment. Capital allocation is owner-mindset (founder still
on the board). Trading at 25x earnings vs. likely 12% compound earnings
growth over a decade — fair price for a wonderful business.

## Principles this thesis rests on

- [[example-atomic-on-brand-moat]] — the brand IS the moat; switching costs
  are emotional, not contractual, which makes them harder to disrupt
- [[example-atomic-on-circle-of-competence-test]] — I have used the product
  for 10 years; I understand the customer relationship

## What would invalidate the thesis

- Founder departs without a clear successor with similar capital-allocation track record
- Brand surveys show declining preference among <30-year-olds
- Margins compress despite revenue growth (signal of pricing power loss)

## Sizing rationale

This is a 3% portfolio position because it's quality-at-fair-price, not
quality-at-discount. If it drops 30% on a transient issue, I'd consider sizing up
to 5%.

## Linked pipeline data

- `extracted/_final_v2.json` → EXAMPLE → master_new: 75
- `extracted/enriched/batch_8_holdings.json` for FY26 fundamentals

## Review log

| Date | What happened | Action | Thesis intact? |
|---|---|---|---|
| 2026-06-09 | Position opened at avg 100 | — | yes |
```

That's the shape. Empty section text gets filled as you research; the integration is automatic via Obsidian backlinks once the wikilinks are populated.
