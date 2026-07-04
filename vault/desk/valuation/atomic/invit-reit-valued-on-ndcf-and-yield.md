---
note_type: atomic
kind: technical
mentor: desk-synthesis
themes: ["[[intrinsic-value]]", "[[owner-earnings]]", "[[capital-allocation]]"]
source_note: "[[damodaran-reits-source]]"
status: reviewed
created: 2026-07-03
distillation_path: pw-34-fund-valuation
source_layer: desk-synthesis
source_origin: "PW-34 — grounded directly in damodaran-reits canon, not a 2026-06-17 grilling product"
analyst_role: valuation
canon_weight: 0.9
applies_to_model: ["invit", "reit"]
related:
  - "[[cash-flow-estimation-for-real-estate]]"
  - "[[cap-rate-as-inverted-multiple]]"
  - "[[terminal-value-multiple-approaches]]"
  - "[[regulatory-capital-is-forced-reinvestment]]"
  - "[[reinvestment-rate-is-a-capital-allocation-judgment]]"
---

# InvIT/REIT Valued on NDCF and Yield

A pass-through trust (InvIT/REIT) is valued on its distributable cash flow (Net Distributable Cash Flow, NDCF) and its distribution yield judged against a risk-appropriate hurdle — the risk-free rate plus an asset-specific spread — NOT on an ROCE- or FCF-style DCF built around retained-earnings compounding. Because the structure must distribute the large majority of NDCF to unitholders, almost nothing is retained, so the "reinvest at high incremental returns for many years" engine that drives a compounder's intrinsic value simply does not operate; growth comes instead from acquisitions and rights/unit issuances and must therefore be judged dilution-aware (per-unit NDCF accretion, not headline AUM). Critically, the trust's "terminal value" is often a WASTING concession, not a perpetuity: a toll-road or transmission InvIT owns a concession that depletes toward a finite end date, so the runway is capped by concession life and the valuation must model asset depletion rather than assume a going-concern perpetuity.

**Dedup note:** This is the *pass-through / mandatory-distribution* reason the long-runway DCF machinery is the wrong instrument, and it is distinct from the two banks/valuation siblings it links. [[regulatory-capital-is-forced-reinvestment]] says a *bank* cannot be valued on FCFF/long-runway DCF because regulation FORCES retention (g ≤ ROE × retention); this note says an *InvIT/REIT* cannot, for the opposite reason — regulation FORCES near-total distribution, so there is no retention to compound. [[reinvestment-rate-is-a-capital-allocation-judgment]] treats the reinvestment rate b as a capital-allocation quality judgment for a normal firm; for a pass-through b is structurally ~0 and growth is externally funded, so the judgment shifts to whether acquisitions are per-unit accretive. This note is not a real-estate DCF how-to (that is Damodaran canon); it is the desk rule for which lens to reach for.

**Source basis:** NDCF build (project lease/toll/transmission income net of operating cost, tax, and capex to the distributable figure): vault/canon/damodaran-reits/atomic/cash-flow-estimation-for-real-estate.md. Yield-vs-hurdle discipline (the distribution yield is the inverse of a value-to-income multiple): vault/canon/damodaran-reits/atomic/cap-rate-as-inverted-multiple.md. Wasting-asset terminal value (finite-concession, not perpetuity): vault/canon/damodaran-reits/atomic/terminal-value-multiple-approaches.md, supported by vault/canon/damodaran-reits/atomic/real-estate-dcf-valuation-parity.md and vault/canon/damodaran-reits/atomic/liquidity-discount-for-illiquid-assets.md. Method canon: Damodaran financial-firm / real-asset valuation (`bank-valuation` and `etf-reit-onboarding` skills apply this to fund-type instruments). The specific ~90%-of-NDCF mandatory-distribution rule and concession-life mechanics are the standard SEBI InvIT/REIT regulatory framework — no dedicated vault atom yet, flagged for canon ingestion.

## Links

- [[cash-flow-estimation-for-real-estate]]
- [[cap-rate-as-inverted-multiple]]
- [[terminal-value-multiple-approaches]]
- [[regulatory-capital-is-forced-reinvestment]]
- [[reinvestment-rate-is-a-capital-allocation-judgment]]
