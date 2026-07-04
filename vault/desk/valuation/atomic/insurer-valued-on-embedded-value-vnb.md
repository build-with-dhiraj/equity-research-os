---
note_type: atomic
kind: technical
mentor: desk-synthesis
themes: ["[[intrinsic-value]]", "[[owner-earnings]]", "[[margin-of-safety]]"]
source_note: "[[damodaran-banks-source]]"
status: reviewed
created: 2026-07-03
distillation_path: pw-34-fund-valuation
source_layer: desk-synthesis
source_origin: "PW-34 — grounded directly in damodaran-banks canon, not a 2026-06-17 grilling product"
analyst_role: valuation
canon_weight: 0.9
applies_to_model: ["insurance"]
related:
  - "[[excess-return-model-for-equity-valuation]]"
  - "[[book-value-vs-market-value-caution]]"
  - "[[return-on-equity-growth-linkage]]"
  - "[[deposit-franchise-is-bank-float]]"
  - "[[regulatory-capital-is-forced-reinvestment]]"
---

# Insurer Valued on Embedded Value and VNB

A life insurer is valued on its Embedded Value (EV = adjusted net worth + the present value of the in-force book) and its Value of New Business (VNB and VNB margin), NOT on a P&L-based DCF of reported earnings. Statutory (regulatory) accounting front-loads new-business acquisition costs against first-year premium, so reported earnings systematically MISSTATE the economics — a fast-growing insurer can look loss-making in GAAP/statutory terms precisely because it is writing profitable long-duration business whose value accrues over the policy life. The earning-power signals are therefore the actuarial ones: persistency (do policies stay on the books), mortality/morbidity experience versus the assumptions priced in, and the trend in VNB margin. The multiple discipline is Price-to-Embedded-Value (P/EV) — the insurance analogue of justified P/B — read together with the VNB growth trajectory, not a P/E on distorted statutory profit.

**Dedup note:** This shares the excess-return / financial-firm machinery with the four banks-desk notes but is a distinct instrument for a distinct entity. The EV structure — adjusted net worth PLUS the present value of the in-force book — IS the excess-return model of [[excess-return-model-for-equity-valuation]] applied to an insurer (current equity + PV of future excess returns), so P/EV is to an insurer what justified P/B is to a bank. It is NOT the deposit-franchise-float claim of [[deposit-franchise-is-bank-float]]: an insurer's float is real, but the value driver graded here is VNB margin and in-force PV, not a low-cost-deposit moat. And unlike [[regulatory-capital-is-forced-reinvestment]] (bank growth capped by the regulatory-capital retention ceiling), the insurer's binding number is new-business margin capitalized into EV; the shared caution is only that statutory/model-based book figures must not be taken at face value — the point of [[book-value-vs-market-value-caution]].

**Source basis:** EV = adjusted net worth + PV of in-force, valued as current equity plus the PV of future excess returns: vault/canon/damodaran-banks/atomic/excess-return-model-for-equity-valuation.md (applies_to_model includes insurance). Statutory/model accounting misstates economic value (do not equate reported book with economic worth): vault/canon/damodaran-banks/atomic/book-value-vs-market-value-caution.md. VNB / new-business growth mechanics (expected growth = ROE × retention, i.e. the new-business margin reinvested): vault/canon/damodaran-banks/atomic/return-on-equity-growth-linkage.md, with regulatory-capital reinvestment tracked per vault/canon/damodaran-banks/atomic/reinvestment-rate-estimation-for-banks.md. Method canon: Damodaran financial-firm valuation, applied to insurers by the `bank-valuation` skill (its `--model bank` path covers insurers such as HDFCLIFE). The specific Indian embedded-value / VNB-margin actuarial reporting conventions (IEV, persistency ratios) are the standard life-insurance disclosure framework — no dedicated vault atom yet, flagged for canon ingestion.

## Links

- [[excess-return-model-for-equity-valuation]]
- [[book-value-vs-market-value-caution]]
- [[return-on-equity-growth-linkage]]
- [[deposit-franchise-is-bank-float]]
- [[regulatory-capital-is-forced-reinvestment]]
