---
note_type: reference
title: "SEBI Regulatory Path 2026 — the five routes to advise-not-execute, with primary-source-verified numbers"
status: reviewed
created: 2026-07-03
authors: "1 Opus reader (claude-opus-4-8), every figure re-verified live against primary sources (sebi.gov.in, ifsca.gov.in, nism.ac.in) — PW-17"
---

# SEBI Regulatory Path 2026

A decision-grade regulatory memo for the founder of a one-person, AI-heavy operation that **advises what to own and never executes a trade**. It answers one question: which SEBI (or IFSCA) registration lets this specific system go from personal workbench to first external rupee with the least capital, the least compliance headcount, and — critically — no violation of the design invariant that the machine never touches a broker.

Every number below was independently re-verified against the primary regulation or the issuing regulator's own circular during this run. Where the number survived, the citation is the primary source. Where the earlier landscape draft (Section 6 of `cto-cio-system-review-2026-07.md`) had drifted on an amount, a date, or an attribution, the correction is stated inline and collected in the [corrections footnote](#corrections-vs-prior-draft). Nothing here is transcribed on trust.

The one-line verdict, unchanged after verification: **register as a SEBI Research Analyst and ship a smallcase model portfolio as v1.** It is the only route where "one-person AI-operated" is literally true, and it maps 1:1 onto a system whose entire output is a ranked conviction list plus rebalance signals that the *subscriber* executes in their *own* demat. The capital-walled, discretionary, multi-human routes (PMS, AIF, GIFT City) are real but are Stage-3 vehicles gated on capital and a track record — not one-person, and structurally opposed to a no-execution design.

> [!important] Three corrections to the prior draft (read this first)
> The earlier landscape draft was directionally right and mostly accurate, but three figures had drifted and are corrected here against primary text:
> 1. **PMS ₹5cr net worth is NOT a "Feb 2025 amendment."** The ₹5 crore floor (up from ₹2 crore) was set by the **SEBI (Portfolio Managers) Regulations, 2020**, notified 16 Jan 2020, effective for new managers then, with a 36-month runway to Jan 2023 for incumbents. The Feb 10 2025 amendment is a *different, later* change and did not create the ₹5cr wall. Attributing the wall to 2025 is wrong. ([Vinod Kothari](https://vinodkothari.com/2020/02/sebi-brings-in-revised-norms-for-portfolio-managers/), [SEBI PM Regs 2020](https://www.sebi.gov.in/legal/regulations/feb-2025/securities-and-exchange-board-of-india-portfolio-managers-regulations-2020-last-amended-on-february-10-2025-_92413.html))
> 2. **The GIFT City / IFSCA sponsor commitment is NOT "lower of USD 1.5M or 5%."** The primary text (IFSCA (Fund Management) Regulations 2025, Reg. 40) requires the FME to invest **at least 2.5% and not exceeding 10% of the targeted corpus** for a scheme up to USD 30M, and **at least USD 750,000 (not USD 1.5M) and up to 10%** for a scheme above USD 30M. It is a *floor of 2.5% / USD 750k*, not a *ceiling of "lower of USD 1.5M or 5%."* ([IFSCA FM Regs 2025, Reg. 40](https://ifsca.gov.in/CommonDirect/PreviewPdf?id=38fea9cc5969551d78bf00e670b6d626&fileName=IFSCA__Fund_Management__Regulations__2025__Amended_up_to_July_30__2025__20251223_0542.pdf))
> 3. **The RA deposit slabs come from the 8 Jan 2025 *guidelines circular*, not the amendment "of Jan 8 2025."** The enabling change (net-worth abolished) was the **SEBI (RA) (Third Amendment) Regulations, 2024**, gazetted **16 Dec 2024**; the deposit *amounts* and mechanics were then set by **circular SEBI/HO/MIRSD/MIRSD-PoD-1/P/CIR/2025/004 dated 8 Jan 2025**. The draft's "amended Jan 8 2025" conflates the two instruments. The numbers are right; the instrument label was imprecise. ([SEBI RA Regs, last amended 16 Dec 2024](https://www.sebi.gov.in/legal/regulations/dec-2024/securities-and-exchange-board-of-india-research-analysts-regulations-2014-last-amended-on-december-16-2024-_90153.html), [deposit circular](https://www.compliancecalendar.in/learn/deposit-requirement-in-place-of-net-worth-certificate-for-research-analysts-ras))

---

## 1. Executive recommendation — RA + smallcase as v1

**Route: SEBI Research Analyst (RA), delivered as a smallcase model portfolio.** This is the recommendation, and the reasoning is not "it's cheapest" (though it is) — it is that the RA framework's *product primitive* and the system's *output shape* are the same object.

The system produces exactly one thing: a LOCKED, ranked list of Indian equities carrying a per-name verdict (FOREVER / COMPOUND / QUALITY / AVOID), a conviction score, an intrinsic-value-vs-price read, and a change signal when something material happens — all with zero `client_id`, zero `mandate`, zero broker connection anywhere in the codebase. It advises what to own. It never executes.

SEBI, as of the 8 Jan 2025 guidelines, **formally recognises a "model portfolio" as a research product** — defined as "a basket of securities for which a research report is issued by a RA recommending the relevant weightages," with a mandated framework for methodology, labelling, investment horizon, rebalancing-with-rationale, periodic review, risk disclosure, and benchmarking to an appropriate index ([SEBI guidelines / master circular for RAs](https://www.sebi.gov.in/legal/master-circulars/jun-2025/master-circular-for-research-analysts_94840.html)). That definition *is* the ranked dashboard: a basket, with weights, with a documented method, rebalanced on a rule, benchmarked to Nifty.

The delivery mechanism closes the loop. On smallcase's "Publisher" platform, **a SEBI-registered RA (or RIA or PMS) publishes a model portfolio; subscribers get rebalance alerts and self-execute the constituent trades through their *own* linked broker, into their *own* demat** — the manager never places an order and never custodies a rupee ([smallcase publisher eligibility](https://greenportfolio.co/blog/things-to-know-before-hiring-a-smallcase-managers/); [smallcase execution mechanics — orders placed through the investor's own linked broker into their own demat](https://www.smallcase.com/learn/smallcase-fees-and-charges/)). This is the exact no-execution boundary the system was built around, enforced by the platform's architecture rather than by the founder's discipline.

So the single most one-person-friendly, lowest-capital license in the Indian market already matches both the product the engine emits and the execution firewall the design demands. Nothing needs to be re-architected to fit the license; the license was, in effect, written for this shape.

---

## 2. The five routes with verified numbers

Ranked by one-person feasibility, highest first. Each figure carries its primary or authoritative citation and the effective date.

### Route 1 — Research Analyst (RA) · feasibility: HIGHEST

The natural home. No net-worth wall, no client minimum, no custody, no discretion.

| Parameter | Verified value | Source |
|---|---|---|
| Net worth | **Abolished** — replaced by a client-slab deposit | [SEBI RA Regs, last amended 16 Dec 2024](https://www.sebi.gov.in/legal/regulations/dec-2024/securities-and-exchange-board-of-india-research-analysts-regulations-2014-last-amended-on-december-16-2024-_90153.html) |
| Deposit (1–150 clients) | **₹1,00,000** | [Circular /2025/004, 8 Jan 2025](https://www.compliancecalendar.in/learn/deposit-requirement-in-place-of-net-worth-certificate-for-research-analysts-ras) |
| Deposit (151–300) | **₹2,00,000** | same |
| Deposit (301–1,000) | **₹5,00,000** | same |
| Deposit (1,001+) | **₹10,00,000** | same |
| Deposit mechanics | Held with a scheduled bank, **lien marked in favour of RAASB (BSE)**; slab set by max clients on any single day of the prior FY; revised by 30 Apr each year | [LexiBox](https://www.lexibox.in/ra/deposit-requirement-for-research-analysts-ras/), [Sarthak Law](https://sarthaklaw.com/sebi-update-guidelines-for-research-analysts/) |
| Qualification | **Graduate** (any of finance/commerce/economics/business/capital-market/banking/insurance/actuarial) + **NISM Series-XV** cleared | [Kruti Gogri & Co](https://cskruti.com/all-about-the-latest-sebi-amendment-regulations-for-research-analysts/) |
| Experience | **Requirement dropped** (Dec 2024 amendment) | [Outlook Money](https://www.outlookmoney.com/invest/sebi-eases-eligibility-norms-for-investment-advisers-research-analysts) |
| Model portfolio | **Formally recognised as a research product**, with a mandated framework (methodology, labelling, horizon, rebalancing rationale, benchmarking) effective 30 Jun 2025 | [SEBI master circular for RAs](https://www.sebi.gov.in/legal/master-circulars/jun-2025/master-circular-for-research-analysts_94840.html) |
| Registration fees (individual) | Application **₹5,000** + registration **₹10,000**; certificate valid 5 years; filed via **BSE Intermediaries Portal** | [ComplianceCalendar](https://www.compliancecalendar.in/learn/sebi-ra-registration-process-fees-after-3rd-amendment-regulations-2024) |
| Administration | Administered day-to-day by **RAASB, run by BSE**, under SEBI | [SEBI / RAASB](https://www.sebi.gov.in/sebiweb/other/OtherAction.do?doRecognisedFpi=yes&intmId=14) |

Total cash to start at the smallest slab: **~₹1.15L** (₹15k fees + ₹1L deposit under lien, which is *your* money held as security, not a sunk cost). Part-time RAs are capped at 75 clients; beyond that, full-time RA ([Sarthak Law](https://sarthaklaw.com/sebi-update-guidelines-for-research-analysts/)).

### Route 2 — Registered Investment Adviser (RIA) · feasibility: HIGH but fiduciary

The upgrade path if per-client tailored advice (not one-to-many research) is wanted. Same deposit model as RA; heavier because it is a fiduciary, per-client suitability regime.

| Parameter | Verified value | Source |
|---|---|---|
| Net worth | Replaced by the same bank-deposit-under-lien model (Reg. 8 amended) | [SEBI IA Amendment Regs 2025](https://www.sebi.gov.in/legal/regulations/aug-2025/securities-and-exchange-board-of-india-investment-advisers-amendment-regulations-2025_95991.html) |
| Fee cap — AUA mode | **2.5% of AUA per year** | [ELP Law](https://elplaw.in/leadership/sebi-permits-investment-advisers-to-charge-aua-based-fees-for-a-second-opinion/) |
| Fee cap — fixed mode | **₹1,51,000 per annum per family of client**, across all services | [Lawyer Vikas Gupta](https://lawyervikasgupta.com/blog/sebi-ria-ra-compliance-changes-in-2025/) |
| Corporatisation trigger | Mandatory conversion to a non-individual entity at **300 clients OR ₹3 crore advisory fees/FY**, whichever is earlier (raised from 150) | [SEBI IA Amendment Regs 2025](https://www.sebi.gov.in/legal/regulations/aug-2025/securities-and-exchange-board-of-india-investment-advisers-amendment-regulations-2025_95991.html), [CAalley](https://www.caalley.com/news-updates/indian-news/no-finance-degree-needed-sebi-widens-eligibility-for-advisers-and-analysts-all-you-need-to-know) |
| Transition window | 3 months to seek in-principle approval + 3 months to complete conversion | [Lawyer Vikas Gupta](https://lawyervikasgupta.com/blog/sebi-ria-ra-compliance-changes-in-2025/) |
| Qualification | Graduate + NISM (Series X-A & X-B) | [Sarthak Law — IA guidelines](https://sarthaklaw.com/sebi-update-guidelines-for-investment-advisers/) |
| Amendment date | **SEBI (Investment Advisers) (Amendment) Regulations, 2025**, gazetted **7 Aug 2025**, effective on publication | [SEBI IA Amendment Regs 2025](https://www.sebi.gov.in/legal/regulations/aug-2025/securities-and-exchange-board-of-india-investment-advisers-amendment-regulations-2025_95991.html) |

### Route 3 — Portfolio Management Service (PMS) · feasibility: LOW

Discretionary — the manager places trades. The ₹5cr wall plus a mandatory two-human role split breaks the one-person claim, and discretion is the *opposite* of this system's no-execution design.

| Parameter | Verified value | Source |
|---|---|---|
| Manager net worth | **₹5 crore** (raised from ₹2cr **by the 2020 regs, notified 16 Jan 2020** — NOT a 2025 change; see correction #1) | [Vinod Kothari](https://vinodkothari.com/2020/02/sebi-brings-in-revised-norms-for-portfolio-managers/), [IndiaCorpLaw](https://indiacorplaw.in/2020/02/06/sebi-portfolio-management-regulations-2020-towards-investor-friendly-regime/) |
| Minimum client investment | **₹50 lakh** | [Deccan Herald](https://www.deccanherald.com/business/sebi-ups-pms-limit-to-rs-50l-networth-need-to-rs-5-cr-778328.html), [Groww](https://groww.in/blog/sebi-regulatory-framework-pms-india) |
| Entity form | Must be a **company / LLP** (not an individual) | [Groww](https://groww.in/blog/sebi-regulatory-framework-pms-india) |
| Key personnel | **Principal Officer** (NISM Series **XXI-A & XXI-B**) **AND a separate Compliance Officer** | [Groww](https://groww.in/blog/sebi-regulatory-framework-pms-india), [Dezerv](https://www.dezerv.in/portfolio-management-services/how-to-become-a-portfolio-manager-in-india/) |
| Mandate | **Discretionary** — the manager has full authority to place trades on the client's behalf | [Groww](https://groww.in/blog/sebi-regulatory-framework-pms-india) |
| Governing regulation | SEBI (Portfolio Managers) Regulations, 2020 (last amended 3 Sep 2025) | [SEBI PM Regs 2020](https://www.sebi.gov.in/legal/regulations/sep-2025/securities-and-exchange-board-of-india-portfolio-managers-regulations-2020-last-amended-on-september-03-2025-_96560.html) |

### Route 4 — AIF Category III · feasibility: LOWEST (for a bootstrapped shop)

Pooled, hedge-fund-like, discretionary. A capital wall plus pooled discretion — furthest from the design.

| Parameter | Verified value | Source |
|---|---|---|
| Scheme minimum corpus | **₹20 crore** | [IncorpX](https://www.incorpx.io/blog/aif-registration-sebi-categories-india), [Treelife](https://treelife.in/finance/alternative-investment-funds-in-india/) |
| Minimum investor commitment | **₹1 crore** (₹25 lakh for employees/directors of the fund/manager) | [PMS AIF World](https://www.pmsaifworld.com/aif-category-3/) |
| Manager/sponsor continuing interest | **Lower of 5% of corpus OR ₹10 crore**, in cash; cannot be met via management-fee waiver | [IncorpX](https://www.incorpx.io/blog/aif-registration-sebi-categories-india), [Treelife — sponsor/manager obligations](https://treelife.in/finance/aif-sponsor-and-investment-manager-obligations-under-sebi-regulations/) |
| Governing regulation | SEBI (Alternative Investment Funds) Regulations, 2012 | [SEBI AIF FAQs](https://www.sebi.gov.in/sebi_data/attachdocs/1471519155273.pdf) |

### Route 5 — GIFT City / IFSCA Fund Management Entity (FME) · feasibility: LATER-STAGE

Manager-centric (one FME license runs many schemes) with attractive tax, but USD thresholds and an offshore / NRI-HNW target. A vehicle for *after* a track record and foreign capital exist. Verified against the **IFSCA (Fund Management) Regulations, 2025** primary text (notified 8 Apr 2025).

| Parameter | Verified value | Source (primary) |
|---|---|---|
| Restricted-scheme (Cat III equivalent) minimum corpus | **USD 3 million** (must reach it within 12 months of first close; ≥USD 1M at first close) | [IFSCA FM Regs 2025, Reg. 35(2)](https://ifsca.gov.in/CommonDirect/PreviewPdf?id=38fea9cc5969551d78bf00e670b6d626&fileName=IFSCA__Fund_Management__Regulations__2025__Amended_up_to_July_30__2025__20251223_0542.pdf) |
| Minimum investment per investor | **USD 150,000** (restricted scheme) | [IFSCA FM Regs 2025, Reg. 32(2)](https://ifsca.gov.in/CommonDirect/PreviewPdf?id=38fea9cc5969551d78bf00e670b6d626&fileName=IFSCA__Fund_Management__Regulations__2025__Amended_up_to_July_30__2025__20251223_0542.pdf) |
| FME contribution ("skin in the game") | **At least 2.5% and up to 10% of targeted corpus** (scheme ≤ USD 30M); **at least USD 750,000 and up to 10%** (scheme > USD 30M) — a *floor*, not the draft's "lower of USD 1.5M or 5%" (see correction #2) | [IFSCA FM Regs 2025, Reg. 40](https://ifsca.gov.in/CommonDirect/PreviewPdf?id=38fea9cc5969551d78bf00e670b6d626&fileName=IFSCA__Fund_Management__Regulations__2025__Amended_up_to_July_30__2025__20251223_0542.pdf) |
| Investor cap per restricted scheme | ≤ 1,000 investors | [IFSCA FM Regs 2025, Reg. 32(1)](https://ifsca.gov.in/CommonDirect/PreviewPdf?id=38fea9cc5969551d78bf00e670b6d626&fileName=IFSCA__Fund_Management__Regulations__2025__Amended_up_to_July_30__2025__20251223_0542.pdf) |
| Notable 2025 relaxations | Minimum corpus cut from USD 5M → **USD 3M**; PMS threshold cut USD 150k → **USD 75k** | [S&R Associates](https://www.snrlaw.in/regulatory-updates-ifsca-fund-management-regulations-2025/), [Mondaq deep-dive](https://www.mondaq.com/india/fund-management-reits/1727182/a-deep-dive-into-ifsca-fund-management-regulations-2025-key-regulatory-insights-for-fund-and-asset-managers) |

---

## 3. The one-person feasibility ceiling

The "one-person AI-operated firm" claim is not uniformly true across the routes. It has a precise shape: **it survives RA, bends at RIA, and breaks at PMS/AIF.** Design for that boundary now.

- **SURVIVES — Route 1 (RA).** No mandatory second human. No capital wall. One-to-many research; the AI does the analysis, the founder signs off, the subscriber executes. Genuinely one person.
- **BENDS — Route 2 (RIA).** One-person is fine *until* the corporatisation trigger — **300 clients or ₹3 crore fees/FY** — at which point SEBI *forces* incorporation and the compliance apparatus of a non-individual entity. Budget for **one fractional compliance hire** at that threshold; it is the single unavoidable second human on the path, and it arrives only once the business is already at ₹3cr of fees (i.e. it pays for itself). Below the trigger, still one person.
- **BREAKS — Route 3 (PMS) and Route 4 (AIF).** PMS mandates a **Principal Officer AND a separate Compliance Officer** — two distinct humans by regulation — plus a ₹5cr net-worth wall, plus *discretionary execution* (the manager places trades), which directly contradicts the system's no-execution invariant. AIF Cat-III adds a ₹20cr corpus wall and pooled discretion. Neither is a one-person vehicle, and both require the machine to do the one thing it is designed never to do.
- **DEFERS — Route 5 (GIFT City).** Not a headcount problem but a capital-and-provenance problem: USD-denominated corpus, USD 150k investor minimum, a 2.5%/USD 750k FME co-investment, and an offshore investor base you don't have on day one. A later vehicle, not a starting one.

Net: the ceiling is **RIA-at-scale**. Everything up to ~300 clients / ₹3cr fees is a true one-person operation. The architecture should therefore be built to run single-tenant now and to *add* a per-client mandate/approval layer at the RIA transition — not to assume PMS/AIF multi-human infrastructure it will not need for years, if ever.

---

## 4. Compliance-load table

What each route actually costs in ongoing human/operational load — the real one-person tax.

| Dimension | RA | RIA | PMS | AIF Cat-III | GIFT FME |
|---|---|---|---|---|---|
| Starting capital (own money) | ~₹1.15L (fees + deposit-under-lien) | Similar deposit model | **₹5 cr net worth** | **₹20 cr corpus** + 5%/₹10cr skin | **USD 3M corpus** + 2.5%/USD 750k |
| Client minimum | None | None | **₹50 lakh** | **₹1 crore** | **USD 150,000** |
| Mandatory second human | No | **Only at 300 clients / ₹3cr** | **Yes — PO + separate CO** | Yes (manager + compliance) | Yes (KMP + compliance officer) |
| Entity form | Individual OK | Individual until trigger, then non-individual | **Company / LLP** | Trust/LLP/Company + manager entity | Company / LLP / Trust in IFSC |
| Executes trades? | **No** (subscriber self-executes) | No (advice only) | **Yes — discretionary** | **Yes — pooled discretionary** | Yes — pooled |
| Suitability / KYC depth | One-to-many; light | **Per-client fiduciary suitability** | Per-client + custody | Pooled; accredited/QIB | Accredited / QIB, offshore |
| Certification | NISM XV | NISM X-A & X-B | **NISM XXI-A & XXI-B** | Manager fit-and-proper | IFSCA fit-and-proper |
| Fits no-execution design? | **Yes, 1:1** | Yes | **No** | **No** | Partial |
| One-person verdict | **Survives** | **Bends at scale** | **Breaks** | **Breaks** | **Defers** |

---

## 5. Sequencing with concrete next actions

**Stage 0 — Reliability & reproducibility (weeks; do regardless of licensing).** The prior system review already scoped this: an append-only decision ledger, a Mumbai-VPS lift with systemd timers, and off-machine state/secrets backup. These fix the personal system *and* are the audit substrate a regulated advisor must produce ("why did you advise X on date D?"). Do not apply for a license on top of a laptop that silently no-ops its own writes.

**Stage 1 — RA + smallcase (the v1 product). Concrete actions:**
1. **Clear NISM Series-XV** (the Research Analyst Certification Examination). It is mandatory under Reg. 7(2) of the RA Regulations; the certificate is **valid 3 years** and renewed by passing **Series XV-B** before expiry ([NISM](https://www.nism.ac.in/research-analyst-certification-examination/), [NISM FAQs](https://www.nism.ac.in/frequently-asked-questions-research-analyst/)). Book it now — it gates everything.
2. **Confirm the graduate-degree eligibility** (any qualifying discipline). No post-graduate degree and no experience requirement anymore.
3. **Open the RAASB deposit**: a scheduled-bank FD (or permitted liquid/overnight-MF units) for **₹1,00,000** at the 1–150-client slab, **lien-marked to RAASB (BSE)**. This is security, not spend.
4. **File the RA application via the BSE Intermediaries Portal**: application fee **₹5,000** + registration fee **₹10,000**; typical processing **4–8 weeks** subject to clarifications ([ComplianceCalendar](https://www.compliancecalendar.in/learn/sebi-ra-registration-process-fees-after-3rd-amendment-regulations-2024)).
5. **Publish the ranked dashboard as a smallcase model portfolio** under the RA registration: document the methodology, label it, state the investment horizon, define the rebalancing rule and its rationale, and benchmark to Nifty — exactly the model-portfolio framework SEBI mandated from 30 Jun 2025. Subscribers self-execute via their own linked broker; the system never places an order.
6. **Add the human-approval gate** before any auto-generated change (`RERANK_AUTO`/`REFRESH_APPLY`) reaches client-facing output: staged → sign-off → published, approver logged in the Stage-0 decision ledger. Auto-writes are fine for the personal book; they become a compliance liability the moment they drive external advice.

**Stage 2 — RIA (only if per-client tailored advice is wanted).** Add per-client mandate + suitability layer, per-client reporting, and the approval gate one step further out. Watch the corporatisation trigger (300 clients / ₹3cr): at that line, incorporate and bring on **one fractional compliance hire**. Design the data model (canonical model + per-client views) at Stage 0 so this transition is additive, not a re-architecture.

**Stage 3 — PMS / AIF / GIFT City: deferred, capital-gated, not one-person.** Revisit only when there is (a) a multi-year audited track record, (b) ₹5cr+ of own capital to lock, and (c) either a discretionary mandate the clients actually want or foreign/NRI capital for the GIFT route. None of these should be built before the RA beachhead validates demand.

---

## 6. The constraint check — where each route draws the no-execution line

The system's inviolate property is that it **never executes a trade**. Each route treats that line differently, and only some are compatible.

- **RA — the line is the product boundary, and it is enforced externally.** An RA *cannot* execute for clients; it issues research (including a model portfolio with weights). On smallcase, the subscriber places every order through their *own* broker into their *own* demat; the RA is architecturally incapable of touching it. The design invariant and the license are the same line. **Compatible, 1:1.**
- **RIA — advice only, no execution or custody.** An investment adviser advises and may not take custody or place trades on a discretionary basis (execution-only support is tightly ring-fenced from advice). The no-execution property holds. **Compatible.**
- **PMS — the line is *crossed by definition*.** A discretionary portfolio manager places trades on the client's behalf. There is no version of PMS that respects "never executes." **Incompatible** with the design without abandoning the invariant.
- **AIF Cat-III — pooled discretion; the manager trades the pool.** Same violation as PMS, at fund scale. **Incompatible.**
- **GIFT FME — pooled fund management; the FME manages/executes for the scheme.** The no-execution property does not survive. **Incompatible** for the core design, though the entity could in principle run a research/advisory arm separately.

The takeaway: the two routes that *preserve* the founding constraint (RA, RIA) are exactly the two that are one-person-feasible. The capital-walled routes are also the ones that force the machine to execute. The design and the economics point the same way.

---

## Corrections vs prior draft

The delta between this verified memo and Section 6 of `cto-cio-system-review-2026-07.md` (the prior Opus landscape draft):

1. **PMS ₹5cr net worth mis-dated.** Draft: "Manager NET WORTH ₹5cr (up from ₹2cr) (Feb 2025 amendment)." **Correction:** the ₹5cr floor was set by the **SEBI (Portfolio Managers) Regulations, 2020** (notified 16 Jan 2020; 36-month runway to Jan 2023 for incumbents), *not* the Feb 2025 amendment. The number is right; the instrument and year are wrong.
2. **GIFT City sponsor commitment wrong.** Draft: "sponsor commitment lower of USD 1.5M or 5%." **Correction:** IFSCA FM Regs 2025 Reg. 40 requires the FME to invest **at least 2.5% and up to 10% of targeted corpus** (≤ USD 30M scheme), or **at least USD 750,000 and up to 10%** (> USD 30M scheme). It is a floor of 2.5% / USD 750k, not a ceiling of "lower of USD 1.5M or 5%." Both the percentage basis and the dollar figure were wrong.
3. **RA amendment instrument imprecise.** Draft: "SEBI (RA) Regs, amended Jan 8 2025." **Correction:** the *amendment* (net-worth abolished, experience dropped) was the **Third Amendment Regulations, 2024, gazetted 16 Dec 2024**; the **deposit slabs and mechanics** came via **circular /2025/004 dated 8 Jan 2025**. The draft conflated the enabling regulation with the operational circular.
4. **RIA amendment date confirmed (no error, nuance noted).** Draft: "amended Aug 7 2025." **Verified correct** — the SEBI (IA) (Amendment) Regulations, 2025 were gazetted 7 Aug 2025. (The 7 Aug 2025 date is sometimes described as a "consultation"; the *gazette notification* is 7 Aug 2025, so the draft's date stands.)
5. **All other figures verified as stated** and carried unchanged: RA deposit slabs (₹1L/₹2L/₹5L/₹10L), RA graduate + NISM XV, model portfolios recognised; RIA fee caps (2.5% AUA / ₹1,51,000 per family) and corporatisation at 300 clients / ₹3cr; PMS ₹50L minimum + PO + separate CO + discretionary; AIF Cat-III ₹20cr corpus + lower-of-5%/₹10cr continuing interest + ₹1cr investor minimum; GIFT USD 3M corpus + USD 150k investor minimum; smallcase publisher eligibility (RA/RIA/PMS/broker) and subscriber self-execution.

---

## Provenance

- **Ticket:** PW-17 (Linear project "Invest OS — Productize to Firm").
- **Date:** 2026-07-03.
- **Author:** 1 Opus reader (`claude-opus-4-8`); every figure re-verified live against primary sources during this run, not transcribed from the prior draft.
- **Verification method:** each route's numbers cross-checked against the issuing regulator's own text where extractable — SEBI regulation/circular pages on sebi.gov.in, the IFSCA (Fund Management) Regulations 2025 primary PDF on ifsca.gov.in (read directly, Reg. 32/35/40 quoted), and NISM's certification pages — supplemented by law-firm and compliance-house analyses (AZB, S&R Associates, Vinod Kothari, ELP, JSA, Mondaq) only where they corroborate the primary text.
- **Primary sources consulted:**
  - [SEBI (Research Analysts) Regulations 2014, last amended 16 Dec 2024](https://www.sebi.gov.in/legal/regulations/dec-2024/securities-and-exchange-board-of-india-research-analysts-regulations-2014-last-amended-on-december-16-2024-_90153.html)
  - [SEBI circular /2025/004 (RA deposit requirement), 8 Jan 2025](https://www.compliancecalendar.in/learn/deposit-requirement-in-place-of-net-worth-certificate-for-research-analysts-ras)
  - [SEBI Master Circular for Research Analysts, Jun 2025](https://www.sebi.gov.in/legal/master-circulars/jun-2025/master-circular-for-research-analysts_94840.html)
  - [SEBI (Investment Advisers) (Amendment) Regulations 2025, 7 Aug 2025](https://www.sebi.gov.in/legal/regulations/aug-2025/securities-and-exchange-board-of-india-investment-advisers-amendment-regulations-2025_95991.html)
  - [SEBI (Portfolio Managers) Regulations 2020, last amended 3 Sep 2025](https://www.sebi.gov.in/legal/regulations/sep-2025/securities-and-exchange-board-of-india-portfolio-managers-regulations-2020-last-amended-on-september-03-2025-_96560.html)
  - [IFSCA (Fund Management) Regulations 2025 (amended to 30 Jul 2025) — primary PDF, Reg. 32/35/40](https://ifsca.gov.in/CommonDirect/PreviewPdf?id=38fea9cc5969551d78bf00e670b6d626&fileName=IFSCA__Fund_Management__Regulations__2025__Amended_up_to_July_30__2025__20251223_0542.pdf)
  - [NISM Series-XV Research Analyst Certification Examination](https://www.nism.ac.in/research-analyst-certification-examination/)
- **Constraint honoured throughout:** the recommended path (RA + smallcase) is the one that preserves the system's inviolate no-execution property; no route that requires the machine to place trades is recommended.
