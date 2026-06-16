# Global + Mutual-Fund Sleeve — Design Spec (DESIGN ONLY, no sheet writes)

> **Status:** DESIGN / DECISION-PENDING. Nothing written to the Google Sheet. No BUILD-PLAN phase marked done.
> **Scope:** The *passive base* of Dhiraj's portfolio — (B1) India-accessible global-equity vehicles + (B2) a read on his held mutual funds and the recommended passive index CORE. The hand-picked Indian-stock **Action Dashboard is LOCKED and untouched**; this sister sleeve sits beside it.
> **Authored:** 2026-06-16. All fund figures are live from INDmoney MCP (`get_mf_funds_details`) on this date; macro/regulatory facts are web-cited inline. Vault-brain (Munger/Buffett CIO) consulted 5× — citations are real `[[wikilink]]` slugs from the RAG index.
> **Philosophy anchor:** [[project-investment-philosophy]] — small passive BASE for the "boring" money, MAJORITY in deeply-studied Indian companies. ~₹34.5L/yr investable, ~100% savings rate, zero cash-flow pressure → patience is fully affordable.
>
> **⭐ DHIRAJ'S DECISIONS (2026-06-16) — these reframe the sleeve (see §9–§12, the finalized build input):**
> 1. **INR-accessible global exposure FIRST** — only funds/ETFs buyable in India **without converting to USD**. The **dollar / LRS / direct-US route (S&P 500 & Nasdaq via a US brokerage) is DEFERRED to PHASE 2** — pursued only after the India-without-conversion options are exhausted. *His words.*
> 2. **Flavour named:** "global equity in Southeast/Japan/Pacific funds, and a lot of Mirae Asset ETFs." Vehicle selection delegated to me + the Buffett/Munger vault.
> 3. **New "🌍 Global & Passive Base" tab in the EXISTING spreadsheet — confirmed.** (Action Dashboard stays LOCKED.)
> 4. Held global funds to be incorporated with HOLD / STOP-ADD / CONSIDER-EXIT verdicts.
>
> **What changed vs the original draft:** the US-index funds (MO S&P 500, MO Nasdaq-100) are **demoted to Phase 2** because the cleanest way to own them well is the deferred dollar route, and the INR-domiciled US wrappers are SIP-capped + sit at CAPE ≈40. **Phase 1 = the INR-accessible, no-conversion global/regional universe**, where — helpfully — valuations are far cheaper than the US (Japan ~14–16×, Hang Seng ~12–14×, EM ~36% discount to US) and the vault explicitly **endorses broad diversification for un-analyzed passive money** (see §9.0). §§1–8 below are the original framework (still valid); **§§9–12 are the operative Phase-1 build input.**

---

## 0. The frame in one paragraph

Buffett's actual advice for the passive sleeve is unambiguous and the vault confirms it: for money you are **not** going to hand-pick, a **low-cost, broadly-diversified index fund held for decades is the right default** — "they will do better with a very, very low-cost S&P 500 Index Fund" and should "be very careful about the costs involved" [[avoid-market-timing-and-stock-picking]], [[index-fund-low-cost-broad-diversification]], [[prefer-low-cost-index-funds-for-most-investors]]. That is the *green light* for this sleeve to exist. But three hard facts complicate the *timing and vehicle choice* for an Indian investor in mid-2026: (1) **the US index is historically very expensive** (S&P 500 Shiller CAPE ≈ 40.7, vs a long-run median ≈ 16–17 — second only to Dec-1999 in 140 years), which by Buffett's own logic *lowers future expected return and shrinks the margin of safety even in an index* [[price-paid-determines-return]], [[demand-margin-of-safety-in-valuations]]; (2) **the cleanest cheap vehicles are SIP-capped** by the SEBI ~$7bn overseas limit, so a "boring monthly SIP" into the best fund is partly blocked; and (3) **international funds are taxed as non-equity at slab rate** for money put in after Apr-2023, a permanent ~drag vs Indian equity's 12.5% LTCG. The honest synthesis: **keep the passive base small, bias it toward the cheapest *open* vehicle, prefer SIP-able structures, and let valuation + the capped-SIP friction justify a slow, opportunistic drip rather than a large lumpsum at a 40 CAPE** — which is exactly the "wait for the fat pitch / never force capital into the only available option" discipline [[wait-for-fat-pitches]], [[opportunity-cost-patience-capital-allocation-compounding-r3]].

---

## 1. The two hard constraints (state these first — they gate everything)

### Constraint A — SEBI ~$7bn overseas-investment limit → many vehicles are capped or shut

- SEBI caps the **whole industry** at **US $7bn** in foreign securities, with **$1bn per AMC** and a **separate $1bn industry sub-limit for overseas-listed ETFs**. ([Vested](https://vestedfinance.com/in/globed/accessing-global-markets/global-investing-through-domestic-funds-and-etfs/sebi-limits-on-overseas-investment-by-mutual-funds/), [INDmoney](https://www.indmoney.com/blog/mutual-funds/international-mutual-fund-restrictions-india))
- The limit is **near-exhausted**, so AMCs **open and close fresh subscriptions month to month** as headroom appears/disappears. This is a *moving target*, not a fixed list. Recent moves (verify again at build time): **Nippon India suspended fresh intl subscriptions 21-Apr-2026**; **Axis suspended select overseas schemes 6-May-2026**; **Invesco re-opened three intl FoFs 8-May-2026**. ([sahi.com](https://www.sahi.com/blogs/planning-global-investments-you-may-face-limits-for-now), [INDmoney – Invesco reopening](https://www.indmoney.com/blog/mutual-funds/invesco-international-funds-reopening-explained))
- As of 2026, roughly **~28 intl mutual funds + ~6 intl ETFs are open** for fresh money; the rest reopen only as existing investors redeem. ([Univest](https://univest.in/blogs/international-mutual-funds-india-2026))
- **The Motilal Oswal nuance (decision-critical for a SIP-based base):** MO Nasdaq-100 FOF and MO S&P 500 Index Fund accept **lumpsum/switch-in up to ₹2 lakh per PAN per calendar month**, but **fresh SIP/STP registrations remain restricted** (the cap has held since the Jan-2022 suspension; lumpsum reopened Nov-2022). So you *can* drip money in monthly by hand, but you generally **cannot set a hands-off auto-SIP** in MO's US funds. ([freefincal](https://freefincal.com/explained-suspension-of-lump-sum-investments-in-mo-nasdaq-100-fof-and-mo-sp-500-index-fund/), [PrimeInvestor](https://primeinvestor.in/reports/no-lumpsums-in-motilal-oswals-us-index-funds/), [Business Standard](https://www.business-standard.com/amp/article/markets/motilal-oswal-amc-to-accept-fresh-investments-in-international-schemes-122112201242_1.html))

> **Implication:** "Open?" is a first-class column in the shortlist and a live maintenance burden. A vehicle that is the *theoretically best* but *SIP-closed* is not the same as one you can actually base a monthly plan on. Buying a worse vehicle *only because it's the open one* is explicitly the anti-pattern the vault flags: **never force capital into a sub-optimal option just because it's available** [[wait-for-fat-pitches]], [[opportunity-cost-patience-capital-allocation-compounding-r3]].

### Constraint B — Taxation: international funds = non-equity, slab-rate, no LTCG benefit (for post-Apr-2023 money)

- An India-domiciled fund holding **foreign equities does not count as "Indian equity"** for tax. Funds with <65% Indian-equity (all the global FoFs/feeders here) are taxed as **non-equity**. ([Tata Capital](https://www.tatacapital.com/blog/wealth-services/international-funds-have-become-more-attractive-after-capuital-gains-tax-changes-in-the-budget-heres-why/), [Finnovate](https://www.finnovate.in/learn/blog/mutual-fund-taxation-india-fy-2025-26))
- **Money invested on/after 1-Apr-2023:** *all* gains are **STCG at your slab rate regardless of holding period** — no LTCG concession. At Dhiraj's ₹50L income that's the **30%+cess (~31.2%) slab**. This is the big drag. ([balakrishnaandco](https://www.balakrishnaandco.com/news-and-articles/49-debt-mutual-fund-taxation-in-india-ay-2025-26-ltcg-stcg-rules-explained), [Finnovate](https://www.finnovate.in/learn/blog/mutual-fund-taxation-india-fy-2025-26))
- **Two structural carve-outs that matter for vehicle choice:**
  1. **Holding-period relief for FoFs that hold ≥ ~10–35% in *another fund/ETF*:** post-Budget-2024, an FoF that is **≥65% invested in units of other funds** qualifies for **12.5% LTCG after a 24-month** hold (the "specified MF/FoF" relief). This is *why fund-of-fund structure now matters* — a feeder-FoF can be **more tax-efficient than a direct-equity-feeder** if it clears the unit-holding test. **Verify each candidate's exact classification with its AMC/CAS before relying on this** — it is fund-specific and the rule has moved twice. ([Tata Capital 2026 guide](https://www.tatacapital.com/blog/wealth-services/international-funds-have-become-more-attractive-after-capuital-gains-tax-changes-in-the-budget-heres-why/))
  2. A **direct equity ETF of foreign stocks** listed in India and an **active feeder fund** can fall on different sides of the non-equity/specified-FoF line. The practical upshot: **structure changes the after-tax return by a non-trivial margin**, and a cheaper TER can be *outweighed or amplified* by which tax bucket the wrapper lands in.

> **Implication:** Tax is **a permanent ~slab-rate haircut** on the international sleeve that Indian-equity money does not pay. This is the single biggest argument for keeping the global base **small** and for **not** treating "+37% / +83% 1-yr" headline FoF returns as repeatable net-of-tax compounding. The framework below subtracts an explicit **tax-drag** term.

---

## 2. Vehicle shortlist (live INDmoney data, 2026-06-16)

All figures from `mcp__indmoney__get_mf_funds_details` / `lookup_ind_keys` on 2026-06-16 except where a web cite is given. TER = total expense ratio, Direct plan. "Open?" = fresh-investment status; **always re-verify at build time — this moves monthly.**

| # | Scheme (Direct-Growth) | Type / exposure | TER | AUM (₹cr) | Open for fresh? | Tax bucket | Valuation read (underlying) | **Adapted verdict** |
|---|---|---|---:|---:|---|---|---|---|
| 1 | **Motilal Oswal Nasdaq-100 FOF** (`1002412`) | FoF → MO Nasdaq-100 ETF (US tech-heavy 100) | **0.19%** | 8,583 | **Lumpsum ≤₹2L/PAN/mo; SIP/STP restricted** | Non-equity (FoF; check 24-mo relief) | Nasdaq-100 even richer than S&P; mega-cap AI premium; CAPE-equiv well above history | **ACCUMULATE-CAPPED** — cheapest US wrapper, but SIP-blocked + most expensive index by valuation → hand-drip only, small |
| 2 | **Motilal Oswal S&P 500 Index Fund** (`1005898`) | Index fund → S&P 500 (US large-cap 500) | 0.58% | 4,580 | **Lumpsum ≤₹2L/PAN/mo; SIP/STP restricted** | Non-equity | **S&P 500 CAPE ≈ 40.7 vs median ≈16–17 → historically EXPENSIVE** ([GuruFocus](https://www.gurufocus.com/economic_indicators/56/sp-500-shiller-cape-ratio)) | **CORE-PASSIVE (capped)** — the philosophy-correct core (Buffett's literal pick), but SIP-restricted and richly priced → slow lumpsum drip, not a lump |
| 3 | **Mirae Asset NYSE FANG+ ETF FoF** (`1006522`) | FoF → 10-stock FANG+ basket | 0.58% (FoF; underlying ETF ~0.03%) | 2,605 | Open-ended; **verify fresh-status (intl cap)** | Non-equity | 10-stock, hyper-concentrated mega-cap AI; richest & most fragile of the set | **AVOID-as-core / satellite-only** — too concentrated to be a "passive base"; violates broad-diversification |
| 4 | **ICICI Pru US Bluechip Equity** (`3341`) | Active, direct US large-cap equity | **0.97%** | 3,699 | Open (note ₹2L/mo BSE cap on this scheme) | Non-equity | Active S&P-ish; 5Y ~11.8% (lagged passive) | **AVOID-on-cost** — 0.97% active fee for index-like exposure; fails the low-cost test |
| 5 | **Franklin India Feeder–US Opportunities** (FoF `5481`, *held*) | Active feeder → Franklin US Opp | ~1.5% (active feeder) | (held ₹5.5k) | Historically cap-constrained; verify | Non-equity | Active growth tilt | **AVOID-on-cost / EXIT** — high-fee active feeder; redundant with cheaper passive |
| 6 | **MO Developed Market ex-US ETFs FoF** (`1044292`) | FoF → developed mkt ex-US (EAFE-like) | ~0.5–0.6% (verify) | small | **verify (intl cap)** | Non-equity | Ex-US developed; **much cheaper valuation than US** (diversifier vs CAPE-40 US) | **WATCH / diversifier** — the one "valuation-sane" global add; small + thin, confirm open + liquidity |
| 7 | **HSBC Asia Pacific ex-Japan Div Yield** (`5485`, *held*, +20%) | Active offshore feeder, Asia-Pac div | ~1.3–1.5% (active) | (held ₹50k) | Held; fresh-status varies | Non-equity | Value/dividend Asia; cheaper than US | **HOLD-not-add** — best-performing held global, but active + high-fee; keep, don't grow as "base" |
| 8 | **Total-world option** (e.g. an India-domiciled ACWI/global-index FoF) | Index, all-world | — | — | **None cleanly open + cheap as of now** | Non-equity | Blended global; structurally the "ideal" boring base | **NOT-AVAILABLE-CLEAN** — no cheap, open, single-fund total-world wrapper to anchor on today; revisit |

**Reading the table:**
- The **two philosophy-correct anchors** (broad, cheap, Buffett-blessed) are **#2 MO S&P 500** (literal Buffett pick) and **#1 MO Nasdaq-100** (cheapest TER but narrower + richest valuation). **Both are SIP-restricted** — the central friction.
- Everything **active** (#4 ICICI, #5 Franklin, #7 HSBC) **fails the low-cost filter** Buffett insists on — fees of ~1–1.5% are the "big tax you don't have to pay" [[keep-investment-costs-low]]. Keep held positions, but they are **not** the recommended *base*.
- **#3 FANG+** and **#6 Dev-Mkt-ex-US** are *satellites/diversifiers*, not a base — FANG+ for being a 10-stock bet, Dev-ex-US for being the only valuation-sane global add (worth a small WATCH precisely because it is *not* at CAPE 40).
- **A note on headline returns:** the live 1-yr numbers are eye-popping (S&P-500 FoF **+37.0%**, Nasdaq-100 FoF **+82.9%**, FANG+ FoF **+37.2%**). These bundle the US rally **and** the **USD/INR move to ~94.7** (see §4). They are **not** a repeatable forward expectation, and they are **pre-tax** — net of slab tax + a richer entry multiple, forward INR returns should be modeled far lower. Do not anchor the verdict on trailing performance.

---

## 3. The adapted value framework (the intellectual core)

The stock machinery (conviction / moat / owner-earnings / IV range) **does not map** to a basket of 100–500 companies — you cannot grill an index on management quality. So adapt it to a **passive-vehicle value equation**, grounded in the same vault principles.

### 3.1 The equation

> **Expected net INR return (passive global vehicle) ≈**
> **[ Index earnings yield / valuation-reversion term (USD) ]**
> **+ [ long-run real USD earnings growth ]**
> **+ [ USD/INR depreciation tailwind ]**
> **− [ TER + tracking difference ]**
> **− [ tax drag (slab-rate on gains, unless the 24-mo specified-FoF relief applies) ]**
>
> **…then compare that to the ~9–10% INR Nifty hurdle (the Chairman/opportunity-cost rule), NOT to zero.** [[opportunity-cost-as-the-master-capital-allocation-filter-djco]], [[opportunity-cost-new-investment-versus-cash-or-holding]]

Each term, with its vault grounding:

| Term | What it is | Vault principle |
|---|---|---|
| **Valuation / earnings-yield** | The inverse of CAPE/forward-P/E. A high price today **mechanically lowers** future return. At CAPE ≈40 the S&P earnings yield is thin and reversion risk is real. | "If you overpay… your percent that you can expect to get each year goes down significantly" [[price-paid-determines-return]]; high price ⇒ less margin of safety even in a diversified basket [[demand-margin-of-safety-in-valuations]] |
| **Earnings growth** | Long-run real growth of the underlying earnings stream (the only durable return source once valuation is fair). | Owner-earnings lens; "look beyond spot prices" to the cash the asset throws off [[look-beyond-spot-prices]] |
| **USD/INR tailwind** | INR-measured return is boosted as the rupee depreciates (≈3–4%/yr historically; see §4). A *real* structural tailwind for an Indian holder of USD assets — but **two-sided** (can reverse) and **partly already banked** in trailing returns. | (macro input, not a vault claim — flagged as such) |
| **TER + tracking diff** | The recurring cost wedge. 0.19% (MO Nasdaq) vs 0.97% (ICICI active) vs ~1.5% (Franklin/HSBC) compounds enormously over decades. | "Keeping costs to a minimum is enormously important… a big, big tax you don't have to pay" [[keep-investment-costs-low]] |
| **Tax drag** | Slab-rate (~31%) on gains for post-Apr-2023 money, unless the vehicle clears the **24-month specified-FoF** 12.5% relief. The largest single subtraction at his tax bracket. | Cost/opportunity-cost discipline; net-of-everything thinking [[opportunity-cost-as-the-master-capital-allocation-filter-djco]] |

### 3.2 Adapted verdict tiers (mirror the dashboard's Verdict column, re-cut for funds)

| Tier | Meaning for a passive vehicle | Trigger |
|---|---|---|
| **CORE-PASSIVE** | The boring base anchor — broad, cheapest *open* wrapper, philosophy-blessed. Hold/accumulate steadily for decades. | Broad index + lowest viable TER + acceptable tax bucket + actually investable |
| **ACCUMULATE** | Good vehicle, but a caveat (capped SIP, narrower index, or rich entry) → **drip / DCA**, don't lumpsum. | Passes structure test but valuation rich OR SIP-restricted |
| **WATCH** | Worth owning later — diversifier or valuation-sane add not yet confirmed open/liquid. | e.g. Dev-ex-US, total-world when a clean wrapper appears |
| **HOLD-not-add** | Already held, fine to keep, but **not** to grow as the base (usually high-fee active). | Held active feeder, decent performance, fails low-cost test |
| **AVOID-on-cost** | Fee too high for index-like exposure (active feeders, 0.97%+ wrappers). | TER ≳0.9% for beta you can buy cheaper |
| **AVOID-closed** | Structurally the right idea but **shut / no SIP / no clean wrapper** → cannot base a plan on it. | Not investable in the way the plan needs |

**Ranking key (sister-tab):** `Verdict tier → (lower TER) → (better tax bucket) → (cheaper underlying valuation)`. Note this **inverts** the stock dashboard's conviction emphasis: for passive vehicles, **cost and structure dominate** because there is no idiosyncratic conviction to underwrite — exactly Buffett's point that for the un-analyzed sleeve, *cost is the thing you control*.

### 3.3 The valuation read, concretely (2026-06-16)

- **S&P 500 Shiller CAPE ≈ 40.7** (June 2026), vs long-run **median ≈ 16.06 / mean ≈ 17.3**; only Dec-1999 (44.2) was higher in 140+ years → **EXPENSIVE / thin forward return, reduced margin of safety**. ([GuruFocus CAPE](https://www.gurufocus.com/economic_indicators/56/sp-500-shiller-cape-ratio), [heygotrade](https://www.heygotrade.com/en/blog/cape-ratio-explained-is-sp-500-expensive-may-2026/))
- **Nasdaq-100** is **richer still** (mega-cap AI premium) → same direction, more extreme.
- **Caveat (stated honestly):** high CAPE has persisted for years before reverting and is **not a timing signal** — it lowers the *expected* return and shrinks the safety margin; it does not predict a near-term drop. The correct response is **smaller size + slow DCA**, not abstention or market-timing.

---

## 4. USD/INR — the tailwind, sized and caveated

- **Spot ≈ ₹94.7 / USD (16-Jun-2026)** — the rupee has depreciated materially (well past the 83–87 of recent years). ([XS forecast page, live rate](https://www.xs.com/en/blog/usd-inr-forecast/))
- **Forecasts diverge sharply for 12–24 mo:** MUFG/RBC near 90–91; Westpac/Crédit Agricole/BofA/ING see *appreciation* toward 84–87 by end-2026/2027; some long-range models see 100+ by 2028–30. ([XS](https://www.xs.com/en/blog/usd-inr-forecast/), [BookMyForex](https://www.bookmyforex.com/currency-converter/usd-to-inr/forecast/))
- **How to treat it in the framework:** a **modest structural long-run tailwind (~2–4%/yr)** to INR returns on USD assets — **real, but two-sided and partly already realized** in the trailing +37%/+83% prints. **Do not** underwrite the global sleeve *on* the currency call; treat depreciation as a small bonus, not the thesis. The thesis must survive a **flat-or-stronger rupee**.

---

## 5. B2 — held mutual funds: read + passive-core recommendation

### 5.1 Live held-MF snapshot (INDmoney, 2026-06-16)

The book is **even more global-FoF-heavy and fragmented** than the 9-Jun review (`MF_PORTFOLIO_REVIEW_20260609.md`). Live highlights:

- **Global/international FoFs held (8 schemes, ~₹1.9L+):** HSBC Asia-Pac ex-Japan (+20.0%), Edelweiss Greater China (two lots, ~₹48k, +11–15%), Axis Greater China (+12.3%), Invesco Global Equity Income (+14.9%), Edelweiss US Tech (two lots, ~₹36k, +11–22%), PGIM EM (two lots, +30%/+5%), PGIM Global Equity Opps (+15%), Kotak Global Innovation (+12%), Franklin US Opp (+13.7%). **All active/offshore feeders, all ~1.3–1.5% TER, all non-equity tax.**
- **Domestic sprawl persists:** 3 small-cap exposures (Bandhan SC ₹68k core, Quant SC, Invesco SC) **on top of** a 52%-small-cap *direct* book; 3 healthcare (ICICI PHD, SBI, DSP); 3 PSU (SBI PSU, Invesco PSU, ABSL PSU); multiple flexi/value/infra/transport/thematic-index trackers; Motilal Midcap **−7.1%**, PPFAS Flexi **−3.7%**, several −3 to −9% trackers.
- **Notably: the US_STOCK sleeve is now EMPTY** (`networth_holdings(US_STOCK)` → `[]`). The ~₹1.05L of US ETFs noted in the June-9 `global_sleeve.json` are **no longer present** as direct US stock holdings — confirm where that exposure went (sold / migrated into the FoFs above). **Flag for Dhiraj.**

### 5.2 The B2 verdict (aligned to philosophy — a *passive base*, not a fund-picking exercise)

1. **The held global sleeve is the *wrong shape* for the "boring base."** It is a pile of **expensive (~1.3–1.5%), actively-managed, country-bet FoFs** (China ×2, EM, US-tech, global-income) — the opposite of "one low-cost broad index." Buffett's rule for un-analyzed money is **cheap + broad**; this book is **dear + thematic**. The held names are *fine performers* but **fail the low-cost / broad-diversification test** as a *base* [[index-fund-low-cost-broad-diversification]], [[keep-investment-costs-low]].
2. **Consolidation > addition.** The right move for the global portion is to **stop adding to the active feeders**, let winners ride, and **route new passive-base money into ONE cheap broad index wrapper** (the CORE below) — not to add a 9th country/theme FoF. (Execution/tax-sequencing is the held-book's own job per `MF_PORTFOLIO_REVIEW_20260609.md`; this spec only sets the *target shape*.)
3. **Recommended passive CORE (per philosophy):**
   - **Equity-index CORE = MO S&P 500 Index Fund** (the literal Buffett pick; broadest of the *open* US wrappers) **as a slow lumpsum drip** (since SIP is restricted), **OR** MO Nasdaq-100 FOF if he accepts the narrower/richer tilt for the **0.19%** fee.
   - **Domestic index SIP (the auto-pilot half of the base)** = a **plain Nifty-50 / Nifty-500 index fund** for the hands-off monthly money that the SEBI cap *cannot* block. He already holds passive Indian-index building blocks (JioBlackRock Nifty Midcap-150 & Smallcap-250 index funds, MO has a Nifty-500 fund `1005017`); **a single broad Nifty-50 or Nifty-500 index SIP is the clean domestic anchor** and sidesteps the entire overseas-cap + slab-tax problem. This is the part of the base that should be **boring, automated, and untouched**.
   - **Net:** the passive base = **one domestic broad-index SIP (auto, tax-efficient, uncapped)** + **one cheap US-index drip (manual, capped, tax-dragged, valuation-rich → kept small)**. Optionally a **small Dev-ex-US WATCH** sliver for valuation balance.

---

## 6. Proposed sister-tab column schema

Mirror the Action Dashboard's clarity (Verdict-led, status-driven, one-line-why) but **re-cut for funds** — fund metrics replace stock metrics; **conviction is demoted, cost/structure promoted**. Suggested tab title: **🌍 Global & Passive Base** (a new tab in the *same* spreadsheet, or a separate spreadsheet — see DECISIONS).

| Col | Header | Content | Notes vs stock dashboard |
|---|---|---|---|
| A | **Rank** | sort by `Verdict → TER → tax bucket → valuation` | same idea, different key |
| B | **Vehicle** | short name (e.g. "MO S&P500") | replaces ticker; optional `=HYPERLINK(factsheet)` |
| C | **Scheme / type** | full name + (Index / FoF / Active feeder) | replaces "Company" |
| D | **Verdict** | CORE-PASSIVE / ACCUMULATE / WATCH / HOLD-not-add / AVOID-on-cost / AVOID-closed | adapted tiers (§3.2) |
| E | **TER %** | live expense ratio | **new — the headline cost metric** |
| F | **Open?** | ✅ Open / ⚠️ Lumpsum-only (₹2L/PAN/mo) / 🚫 Closed-SIP / ❌ Closed | **new — the SEBI-cap status (live-maintained)** |
| G | **Tax bucket** | Non-equity slab / 12.5% LTCG (24-mo specified-FoF) / Indian-equity | **new — drives after-tax return** |
| H | **Underlying valuation** | e.g. "CAPE 40.7 (rich)" / "ex-US (fair)" / "Nifty (≈hurdle)" | replaces per-stock IV; the index-value read |
| I | **My holding ₹ / %** | current value + % of passive base (0 if not yet held) | replaces "My avg ₹" |
| J | **1-yr return** | trailing %, **flagged "pre-tax, incl. FX"** | replaces Live ₹; clearly *not* a forward number |
| K | **Plan / action** | "Drip ₹X/mo manual" / "Auto-SIP ₹Y" / "Hold, no add" / "Avoid" | replaces "To buy / Sell"; the actual instruction |
| L | **Role** | Core-US / Core-India / Diversifier / Satellite / Legacy-active | the sleeve's job |
| M | **Max size** | ceiling as % of *total* portfolio (keep base small) | same spirit as stock "Max size" |
| N | **Why (1-line)** | the one-sentence rationale | identical to dashboard's "Why" |
| O | **Notes / re-verify** | "SIP-status check at build" / "confirm tax classification" | captures the live-maintenance burden |

**Deliberate differences from the stock dashboard:**
- **No GOOGLEFINANCE live-price engine** — funds price once daily on NAV, not intraday; a live-₹ formula + sparkline adds little. (Optionally pull NAV/return via the same INDmoney path that fed this spec.)
- **No Conviction column** — there is no single-company conviction to grade. **TER (E) + Open? (F) + Tax (G)** are the new load-bearing columns; that is the framework's whole point.
- **"Open?" (F) is a living field** — it must be re-checked each time money is deployed, because the SEBI cap flips funds open/closed monthly.

---

## 7. DECISIONS FOR DHIRAJ (decide before any build)

1. **Which vehicles to actually include (recommend 2 core + 1 optional satellite, kept deliberately small):**
   - **(a) US-index core:** **MO S&P 500 Index Fund** (Buffett's literal pick, broadest open US wrapper) **vs** **MO Nasdaq-100 FOF** (cheapest at **0.19%** but narrower + richest valuation). *Recommendation: S&P 500 as the broad core; Nasdaq-100 only if you consciously want the tech tilt for the fee.* **Both are SIP-restricted → manual monthly drip, not auto-SIP.**
   - **(b) Domestic-index core (the auto-pilot half):** **one plain Nifty-50 or Nifty-500 index SIP** — uncapped, tax-efficient, truly hands-off. *This is the part to automate and ignore.*
   - **(c) Optional satellite:** a **small Dev-Market-ex-US** sliver as the one valuation-sane global diversifier — **WATCH** until confirmed open + liquid. **Skip FANG+ as a base** (too concentrated to be "passive").
   → **Decide: include (a)+(b) only, or (a)+(b)+(c)? Which US wrapper for (a)?**

2. **Same spreadsheet tab vs a separate spreadsheet.** A **new "🌍 Global & Passive Base" tab in the existing sheet** keeps everything in one cockpit and reuses the styling helpers; the **Action Dashboard stays LOCKED and untouched** (different schema, different tab). A *separate* spreadsheet fully isolates the passive base but splits your view. → *Recommendation: new tab, same spreadsheet.* **Decide: confirm new-tab-same-sheet, or separate file?**

3. **Does the international tax drag (slab ~31%) + CAPE-40 entry change the call?** Three honest options:
   - **(i) Build it small now** and **drip** into the US core (DCA over many months, never lumpsum at 40 CAPE) — accept the tax/valuation drag as the cost of *some* global beta. *(Closest to Buffett's "just keep buying the low-cost index for decades" — adapted for a rich entry by going slow.)*
   - **(ii) Tilt the base toward the domestic Nifty index SIP** (no overseas cap, no slab tax, near the ~10% hurdle) **and keep US exposure deliberately tiny** until either valuation cheapens or a cleaner/tax-better wrapper opens. *(Closest to "don't force capital into the only-available, expensive, tax-dragged option" [[wait-for-fat-pitches]].)*
   - **(iii) Hold the held active global FoFs as the legacy global sleeve, add nothing new** until a cheap broad-total-world wrapper is cleanly open. → **Decide which of (i)/(ii)/(iii)** — this is the single biggest design fork. *(My read: (ii) with a small (i) drip — small automated domestic-index core + a modest manual US-index drip — best honours both Buffett's pro-index stance and his refusal to overpay/over-force.)*

4. **Sizing the base.** Philosophy says the passive base is the **SMALL "boring" allocation**; the majority stays in the hand-picked Indian stocks. → **Decide a hard ceiling** (e.g. passive base ≤ X% of total portfolio; global-of-base ≤ Y%) so the sleeve cannot quietly crowd out the Action-Dashboard conviction book.

5. **Held-global-FoF cleanup is a *separate* decision** (it lives in `MF_PORTFOLIO_REVIEW_20260609.md`, not here). This spec only sets the **target shape** (stop adding to active feeders; route new base money to one cheap index). → **Decide:** keep the held FoFs as "Legacy-active, no-add" rows on the new tab for visibility, or leave them off the passive tab entirely.

---

## 8. Sources

**Vault (Munger/Buffett CIO, RAG-cited):** [[avoid-market-timing-and-stock-picking]] · [[index-fund-low-cost-broad-diversification]] · [[prefer-low-cost-index-funds-for-most-investors]] · [[index-funds-for-most-investors]] · [[keep-investment-costs-low]] · [[price-paid-determines-return]] · [[demand-margin-of-safety-in-valuations]] · [[seek-margin-of-safety-in-price-vs-cashflow]] · [[look-beyond-spot-prices]] · [[opportunity-cost-as-the-master-capital-allocation-filter-djco]] · [[opportunity-cost-new-investment-versus-cash-or-holding]] · [[opportunity-cost-patience-capital-allocation-compounding-r3]] · [[wait-for-fat-pitches]] · [[patience-as-advantage]]

**Live fund data:** INDmoney MCP `get_mf_funds_details` / `networth_holdings` / `lookup_ind_keys`, 2026-06-16.

**Web (SEBI / tax / valuation / FX):**
- SEBI limit & open/closed: [Vested](https://vestedfinance.com/in/globed/accessing-global-markets/global-investing-through-domestic-funds-and-etfs/sebi-limits-on-overseas-investment-by-mutual-funds/) · [INDmoney restrictions](https://www.indmoney.com/blog/mutual-funds/international-mutual-fund-restrictions-india) · [Univest 2026](https://univest.in/blogs/international-mutual-funds-india-2026) · [sahi.com](https://www.sahi.com/blogs/planning-global-investments-you-may-face-limits-for-now) · [INDmoney – Invesco reopening](https://www.indmoney.com/blog/mutual-funds/invesco-international-funds-reopening-explained)
- MO lumpsum-open/SIP-restricted: [freefincal](https://freefincal.com/explained-suspension-of-lump-sum-investments-in-mo-nasdaq-100-fof-and-mo-sp-500-index-fund/) · [PrimeInvestor](https://primeinvestor.in/reports/no-lumpsums-in-motilal-oswals-us-index-funds/) · [Business Standard](https://www.business-standard.com/amp/article/markets/motilal-oswal-amc-to-accept-fresh-investments-in-international-schemes-122112201242_1.html)
- Taxation: [Tata Capital 2026 guide](https://www.tatacapital.com/blog/wealth-services/international-funds-have-become-more-attractive-after-capuital-gains-tax-changes-in-the-budget-heres-why/) · [Finnovate FY25-26](https://www.finnovate.in/learn/blog/mutual-fund-taxation-india-fy-2025-26) · [balakrishnaandco](https://www.balakrishnaandco.com/news-and-articles/49-debt-mutual-fund-taxation-in-india-ay-2025-26-ltcg-stcg-rules-explained)
- Valuation (CAPE): [GuruFocus S&P 500 CAPE](https://www.gurufocus.com/economic_indicators/56/sp-500-shiller-cape-ratio) · [heygotrade May-2026](https://www.heygotrade.com/en/blog/cape-ratio-explained-is-sp-500-expensive-may-2026/)
- USD/INR: [XS forecast](https://www.xs.com/en/blog/usd-inr-forecast/) · [BookMyForex](https://www.bookmyforex.com/currency-converter/usd-to-inr/forecast/)

> **No fabrication:** every fund number traces to a live INDmoney pull on 2026-06-16; every macro/regulatory claim has a web cite; every vault claim is a real RAG citation. Where a fact moves monthly (fund open/closed status, exact FoF tax classification), it is **explicitly flagged for re-verification at build time** rather than asserted as fixed.

---
---

# PART II — PHASE 1 BUILD INPUT (operative, per Dhiraj's 2026-06-16 decisions)

> Everything below supersedes the §7 "decisions" where they overlap, because Dhiraj has now **made** the big forks: INR-only first, US-via-dollar deferred, new tab in the existing sheet confirmed. This part is the **finalized design to build from** (still DESIGN ONLY — no sheet writes).

## 9. The adapted framework, re-applied to the INR-accessible universe

### 9.0 The vault now explicitly backs the no-conversion, broad-diversification approach

Consulted the brain on whether broad diversification (vs single-country/regional concentration) is right for the **passive, un-analyzed** base. Verdict — **broad diversification is *preferable* for this money:**
- "Diversification is necessary for those who lack deep knowledge of their investments… protection against the risks of ignorance" [[diversification-is-protection-against-ignorance]]
- "Broad diversification is only necessary for investors who lack the ability or willingness to thoroughly understand their investments" [[diversification-for-know-nothing-investors]]
- Concentration is reserved for the *knowledgeable* investor with real edge [[concentrate-on-understood-businesses]], [[concentration-beats-diversification-for-the-knowledgeable-investor]] — i.e. the **Action Dashboard** money, NOT this sleeve.

**Design consequence:** within Phase 1, **prefer the broadest, cheapest wrapper** (a developed-ex-US or global basket) as the *core*, and treat single-region bets (Japan-only, China-only, US-tech-only) as **small satellites, not the base**. Single-country concentration in the passive sleeve is the *wrong* tool by the vault's own logic. This also dovetails with valuation (§9.1): the broad ex-US basket is both cheaper *and* better-diversified than any single hot region.

### 9.1 Valuation tailwind of going INR/ex-US (the happy accident)

The no-dollar-conversion constraint pushes Dhiraj **away from the expensive US** and **toward cheaper markets** — which *improves* the margin of safety the vault demands [[demand-margin-of-safety-in-valuations]], [[price-paid-determines-return]]:

| Market | Valuation read (2026) | vs US (CAPE ≈40.7) |
|---|---|---|
| US S&P 500 | CAPE ≈ **40.7**, ~2nd-richest in 140y | — (the thing we're deferring) |
| Developed ex-US (EAFE-ish) | Broadly mid-teens P/E | **materially cheaper** |
| Japan (TOPIX) | ~**14.7× fwd**, ~16% below US; small-cap ~13.2× (−23% vs US) | cheaper ([Hennessy](https://www.hennessyfunds.com/insights/investment-idea-japan-valuations)) |
| Hang Seng / HK | PE ≈ **12.8** (May-2026) | much cheaper ([GuruFocus](https://www.gurufocus.com/economic_indicators/5732/pe-ratio-ttm-for-the-hang-seng-index)) |
| Emerging Markets | PEG ≈ 0.9 vs US 1.5; ~**36% discount** to US fwd P/E even after a re-rate | cheapest ([Siblis EM](https://siblisresearch.com/data/emerging-markets-valuations/)) |

> So the INR-first route is **not** a compromise on the framework — it is *more* aligned with "don't overpay," provided the wrapper is cheap and broad. The one caveat: these regions carry their own risks (China policy/geopolitics, Japan FX/demographics), so size them as diversifiers, keep the **broad ex-US** core the anchor.

### 9.2 The constraints still bind (unchanged, but now the dominant filter)

Both hard constraints from §1 apply to every Phase-1 vehicle:
- **SEBI cap → SIP mostly restricted, lumpsum-only.** Verified fresh as of Jun-2026: **Mirae overseas FoFs** (S&P 500 Top 50, Hang Seng TECH, FANG+) reopened **lumpsum/switch-in but generally NOT fresh SIP/STP** (suspension cycle since Jan-2024); **MO overseas** same (lumpsum ≤₹2L/PAN/mo, SIP restricted); **Nippon** fully suspended intl 21-Apr-2026; **PGIM** capped SIP at ₹50k/day/scheme from 5-Jun-2026; **Axis** suspended select overseas 6-May-2026; **Invesco** reopened 3 intl FoFs 8-May-2026. ([Business Standard – PGIM cap](https://www.businesstoday.in/mutual-funds/story/pgim-india-mf-revises-subscription-limits-for-overseas-fund-schemes-new-sip-cap-set-at-rs50000-534987-2026-06-04), [Value Research – open list](https://www.valueresearchonline.com/stories/228335/international-mutual-funds-open-for-investment-in-india/)) → **`Open?` column is live-maintained; re-verify at build and before each deploy.**
- **Tax = non-equity, slab-rate (~31%) on post-Apr-2023 money**, unless the FoF clears the **24-month specified-FoF 12.5% LTCG** relief (fund-specific — verify per scheme). Unchanged from §1B.
- **The honest "best fund I can actually SIP" wrinkle:** because most cheap overseas FoFs block fresh SIP, the *automatable* part of the base realistically leans on **domestic Nifty index SIPs** (uncapped, equity-taxed) + **manual lumpsum drips** into the cheap global wrappers. This is called out in the row list.

## 10. Extended INR-accessible (no-dollar-conversion) shortlist — research table

Live INDmoney data (2026-06-16) unless web-cited. `Open?` = fresh-investment status; **re-verify at build — moves monthly.** TER = Direct plan.

| # | Scheme (Direct-Growth) | Region / type | TER | AUM (₹cr) | Open for fresh? | Tax bucket | Valuation read | **Verdict** |
|---|---|---|---:|---:|---|---|---|---|
| G1 | **Motilal Oswal Developed-Market ex-US ETFs FoF** (`1044292`) | Dev-ex-US broad (EAFE-like) | **0.04%** | 38 | Lumpsum yes; **SIP restricted (intl cap)** — verify | Non-equity | Ex-US developed, mid-teens P/E — **cheap vs US** | **CORE-PASSIVE (global)** — cheapest broad ex-US wrapper in India; the vault's "broad + low-cost" ideal. *Tiny AUM → confirm liquidity/tracking.* |
| G2 | **Mirae Asset S&P 500 Top 50 ETF FoF** (`~1040118`) | US mega-cap top-50 | **0.36%** | 863 | Lumpsum yes; **fresh SIP restricted** (susp. cycle since Jan-2024) | Non-equity | US mega-cap, rich (CAPE-40 cohort) | **ACCUMULATE (capped, satellite)** — cheapest INR US-equity wrapper; but US-rich + SIP-blocked → small manual drip only ([VR](https://www.valueresearchonline.com/funds/41704/mirae-asset-sp-500-top-50-etf-fof-direct-plan/)) |
| G3 | **Mirae Asset NYSE FANG+ ETF FoF** (`1006522`) | 10-stock US mega-tech | 0.58% | 2,605 | Open-ended; verify intl cap | Non-equity | Hyper-concentrated, richest | **SATELLITE-ONLY / AVOID-as-core** — 10 stocks violates broad-diversification for a base |
| G4 | **Mirae Asset Hang Seng TECH ETF FoF** (`~1040120`) | HK/China tech (30) | ~0.55–0.70% | ~small | Open-ended; verify intl cap | Non-equity | Hang Seng PE ≈12.8 — **cheap**, but China-policy risk | **WATCH / small satellite** — valuation-cheap China-tech; concentrated + geopolitical → size small ([Groww](https://groww.in/mutual-funds/mirae-asset-hang-seng-tech-etf-fof-direct-growth)) |
| G5 | **Motilal Oswal Nasdaq-100 FOF** (`1002412`) | US tech-100 | 0.19% | 8,583 | Lumpsum ≤₹2L/PAN/mo; **SIP restricted** | Non-equity | Nasdaq, richest broad index | **ACCUMULATE (capped) → leans PHASE 2** — cheap wrapper but US-rich + best owned via dollar route later |
| G6 | **Motilal Oswal S&P 500 Index Fund** (`1005898`) | US large-cap 500 | 0.58% | 4,580 | Lumpsum ≤₹2L/PAN/mo; **SIP restricted** | Non-equity | CAPE ≈40.7, rich | **DEFER to PHASE 2** — the philosophy-correct US core, but cleanest via the deferred dollar route; INR wrapper SIP-capped + rich |
| G7 | **Axis Greater China Equity FoF** (`1006301`) | Greater China (MSCI Golden Dragon) | **0.40%** | 4,168 | Verify intl cap | Non-equity | China cheap; cheapest China wrapper held | **HOLD (held) / small satellite** — much cheaper than the Edelweiss China twin; if any China kept, keep *this* one |
| G8 | **PGIM India Emerging Markets Equity FoF** (`5432`, *held*) | EM (Jennison active) | 1.29% | 1,490 | **SIP capped ₹50k/day (Jun-2026)** | Non-equity | EM ~36% disc. to US — cheap mkt, but active+pricey wrapper | **CONSIDER-EXIT / STOP-ADD** — right *market*, wrong *wrapper* (1.29% active); prefer a cheap EM index if/when one is cleanly open |
| G9 | **PGIM India Global Equity Opportunities FoF** (`5439`, *held*) | Global (MSCI ACWI, active) | 1.38% | 1,797 | **SIP capped ₹50k/day (Jun-2026)** | Non-equity | Broad global, but 1.38% drag | **CONSIDER-EXIT / STOP-ADD** — broad-global is the right shape but the **fee is ~35× G1**; replace role with G1 |
| G10 | **Nippon India Japan Equity Fund** (`27688`) | Japan (direct equity) | ~1.29% (Direct) | 311 | **Suspended fresh intl 21-Apr-2026** | Non-equity | TOPIX ~14.7× fwd — **cheap** | **WATCH-CLOSED** — Dhiraj's named "Japan" flavour + cheap market, but **shut to fresh money now** + active fee; revisit if reopens / cheaper passive Japan appears ([VR](https://www.valueresearchonline.com/funds/27688/nippon-india-japan-equity-fund/)) |
| G11 | **ICICI Pru Global Stable Equity FoF** (`5497`) | Global low-vol (Nordea, active) | 0.88% | 88 | Verify intl cap | Non-equity | Global defensive | **WATCH (low priority)** — defensive global, but active 0.88% + tiny; G1 dominates on cost |
| G12 | **Edelweiss Greater China Off-shore FoF** (`5470`, *held*) | Greater China (JPM, active) | **1.49%** | 3,251 | Lumpsum ≤₹1L; verify | Non-equity | China cheap; **cost rank 10/10 (worst)** | **CONSIDER-EXIT** — redundant China twin of G7 at nearly 4× the fee (INDmoney cost rank 10/10) |
| G13 | **Domestic broad-index SIP — MO Nifty-500 Fund** (`1005017`) / any Nifty-50 index | India broad (Nifty 500) | **0.17%** | 2,967 | **OPEN — uncapped, no SEBI intl limit** | **Indian equity (12.5% LTCG)** | Nifty ~near the ~10% hurdle | **CORE-PASSIVE (domestic, AUTO-SIP)** — the *automatable*, tax-efficient anchor the overseas cap can't touch; the hands-off half of the base |

**How the table resolves into a plan (the vault's logic applied):**
- **Broad + cheap wins the core slots:** **G1 (Dev-ex-US, 0.04%)** for global and **G13 (Nifty-500, 0.17%)** for domestic — together they are the **broad, low-cost, diversified base** the vault prescribes for un-analyzed money [[diversification-for-know-nothing-investors]], [[keep-investment-costs-low]].
- **US is consciously deferred:** G5/G6 → **Phase 2** (dollar route); a *small* INR US sliver via **G2** is allowed if he wants token US-mega-cap now, accepting the cap + rich price.
- **Regional bets are satellites, sized small:** G4 (Hang Seng TECH, cheap but concentrated), G7 (Axis China, the cheap China wrapper), G3 (FANG+, satellite). Japan (G10) is **closed** right now → WATCH.
- **Held expensive actives get pruned** (G8, G9, G12) — see §11.

## 11. Held global funds — verdicts (live TERs, 2026-06-16)

His 8 held global feeders, each judged on **fee + overlap + fit-for-passive-base** (the vault's low-cost + broad-diversification filter [[keep-investment-costs-low]], [[index-fund-low-cost-broad-diversification]]):

| Held fund | Region | TER | 1Y | Verdict | One-line why |
|---|---|---:|---:|---|---|
| **HSBC Asia Pacific ex-Japan Div Yield** (`5485`) | Asia-Pac ex-JP | **1.20%** | +52.9% | **HOLD (no add)** | Best performer + fits his "Pacific" flavour, but 1.20% active; keep the position, don't grow as base |
| **Axis Greater China FoF** (`1006301`) | Greater China | **0.40%** | +45.8% | **HOLD** | The *one* cheap held global (0.40%); if any China stays, keep this one |
| **Edelweiss Greater China Off-shore** (`5470`) | Greater China | **1.49%** | +58.8% | **CONSIDER-EXIT** | Redundant China twin of Axis at ~4× fee; INDmoney cost rank **10/10 (worst)** |
| **Edelweiss US Technology FoF** (`1005498`) | US tech | **1.48%** | +43.2% | **CONSIDER-EXIT / STOP-ADD** | 1.48% for US-tech beta; overlaps FANG+/Nasdaq; US deferred anyway |
| **Invesco Global Equity Income FoF** (`5501`) | Global (MSCI World) | **0.72%** | +27.0% | **HOLD (no add)** | Broad-global + cheapest of the active globals; fine to hold, but G1 is far cheaper for new money |
| **PGIM EM Equity FoF** (`5432`) | EM | **1.29%** | +50.0% | **STOP-ADD / CONSIDER-EXIT** | Right market (EM cheap) wrong wrapper (1.29% active); SIP now capped ₹50k/day |
| **PGIM Global Equity Opps FoF** (`5439`) | Global (ACWI) | **1.38%** | +25.2% | **STOP-ADD / CONSIDER-EXIT** | Broad-global shape but fee ~35× G1; replace role with G1 |
| **Kotak Global Innovation FoF** (`1039583`) | Global thematic | **1.27%** | +37.5% | **CONSIDER-EXIT** | Active thematic "innovation" bet — not a passive base; 1.27% |

**Net read of the held global book:** it is a pile of **expensive active country/theme bets** (avg ~1.2%+), several redundant (two China funds, US-tech overlapping FANG+, two PGIM globals). The right move per philosophy is **stop adding to all of them, keep only the cheap/aligned ones (Axis China 0.40%, optionally HSBC Asia-Pac & Invesco Global as legacy holds), and route ALL new passive money to G1 + G13.** *(Actual switch/redemption sequencing — STCG impact, exit load — is the held-book's own tax-aware job in `MF_PORTFOLIO_REVIEW_20260609.md`; this spec only sets target shape + verdicts.)*

## 12. FINALIZED ROW LIST for the "🌍 Global & Passive Base" tab (the build input)

Schema (per §6, fund-adapted): **Vehicle · Region/Type · TER · Open? · Tax-bucket · Valuation read · Verdict · Plan/Role · Held? · Why.** Rows ordered by `Verdict tier → TER → tax bucket → valuation` (the §3.2 fund key). **This is the exact set of rows to create when Dhiraj approves the build — nothing here is written yet.**

| # | Vehicle | Region / Type | TER | Open? | Tax bucket | Valuation read | Verdict | Plan / Role | Held? | Why (1-line) |
|--:|---|---|---:|---|---|---|---|---|:--:|---|
| 1 | **MO Developed-Market ex-US ETFs FoF** | Dev-ex-US broad / FoF | 0.04% | ⚠️ Lumpsum; SIP restricted | Non-equity (chk 24-mo relief) | Ex-US mid-teens — cheap | **CORE-PASSIVE** | Global core; manual lumpsum drip | — | Cheapest broad ex-US wrapper; vault's low-cost+broad ideal |
| 2 | **MO Nifty-500 Index Fund** (or Nifty-50) | India broad / Index | 0.17% | ✅ Open, uncapped | **Indian equity 12.5% LTCG** | ≈ Nifty ~10% hurdle | **CORE-PASSIVE** | Domestic core; **AUTO-SIP** (the hands-off half) | — | Automatable, tax-efficient, immune to the overseas cap |
| 3 | **Mirae Asset S&P 500 Top 50 ETF FoF** | US mega-cap / FoF | 0.36% | ⚠️ Lumpsum; SIP restricted | Non-equity | US rich (CAPE-40 cohort) | **ACCUMULATE (capped)** | Small US satellite (token, manual) | — | Cheapest INR US wrapper; small drip only, US deferred to P2 |
| 4 | **Axis Greater China Equity FoF** | Greater China / FoF | 0.40% | ⚠️ verify intl cap | Non-equity | China PE ~12–14 cheap | **HOLD** | Keep as the one cheap China satellite | ✅ | Cheap China exposure; the China twin worth keeping |
| 5 | **Mirae Asset Hang Seng TECH ETF FoF** | HK/China tech / FoF | ~0.55–0.70% | ⚠️ verify intl cap | Non-equity | Hang Seng PE ≈12.8 cheap | **WATCH** | Small satellite if added | — | Valuation-cheap China-tech; concentrated → size small |
| 6 | **Invesco Global Equity Income FoF** | Global (MSCI World) / FoF | 0.72% | ⚠️ verify | Non-equity | Broad global | **HOLD (no add)** | Legacy global hold | ✅ | Cheapest active global held; hold, don't grow |
| 7 | **HSBC Asia Pacific ex-Japan Div Yield** | Asia-Pac ex-JP / FoF | 1.20% | ⚠️ verify | Non-equity | Asia value/div | **HOLD (no add)** | Legacy Pacific hold | ✅ | His "Pacific" flavour + top performer, but 1.20% active |
| 8 | **Mirae Asset NYSE FANG+ ETF FoF** | 10-stock US tech / FoF | 0.58% | ⚠️ verify intl cap | Non-equity | Hyper-concentrated, rich | **SATELLITE-ONLY** | Optional tiny satellite | — | 10 stocks ≠ a base; only as a conscious small bet |
| 9 | **MO Nasdaq-100 FOF** | US tech-100 / FoF | 0.19% | ⚠️ Lumpsum ≤₹2L/mo; SIP restricted | Non-equity | Nasdaq richest | **ACCUMULATE→P2** | Lean Phase 2 (dollar route) | — | Cheap wrapper but US-rich; best owned via deferred dollar route |
| 10 | **Edelweiss US Technology FoF** | US tech / FoF | 1.48% | ⚠️ verify | Non-equity | US-tech rich | **CONSIDER-EXIT** | Prune; redundant w/ FANG+ | ✅ | 1.48% for US-tech; US deferred + overlaps FANG+ |
| 11 | **PGIM EM Equity FoF** | EM / FoF (active) | 1.29% | ⚠️ SIP capped ₹50k/day | Non-equity | EM ~36% disc. to US | **STOP-ADD / EXIT** | Prune; seek cheap EM index | ✅ | Right market, wrong (pricey active) wrapper |
| 12 | **PGIM Global Equity Opps FoF** | Global ACWI / FoF (active) | 1.38% | ⚠️ SIP capped ₹50k/day | Non-equity | Broad global | **STOP-ADD / EXIT** | Prune; role → row 1 | ✅ | Fee ~35× row 1 for same broad-global shape |
| 13 | **Kotak Global Innovation FoF** | Global thematic / FoF (active) | 1.27% | ⚠️ verify | Non-equity | Thematic | **CONSIDER-EXIT** | Prune | ✅ | Active thematic bet, not a passive base |
| 14 | **Edelweiss Greater China Off-shore** | Greater China / FoF (active) | 1.49% | ⚠️ Lumpsum ≤₹1L | Non-equity | China cheap | **CONSIDER-EXIT** | Prune; keep row 4 instead | ✅ | Redundant China twin at ~4× fee; cost rank 10/10 |
| 15 | **Nippon India Japan Equity Fund** | Japan / direct active | ~1.29% | ❌ **Closed (susp. 21-Apr-2026)** | Non-equity | TOPIX ~14.7× cheap | **WATCH-CLOSED** | Revisit if reopens / passive Japan opens | — | Named "Japan" flavour + cheap mkt, but shut + active fee |
| — | *(PHASE 2 placeholder)* | **US S&P 500 + Nasdaq via dollar/LRS/US brokerage** | — | **DEFERRED** | US tax rules (P2 scope) | CAPE ≈40 (wait/DCA) | **DEFERRED-PHASE-2** | Only after INR options exhausted | — | His explicit instruction: dollar route is Phase 2 |

**Tab build notes:**
- **Rows 1–2 are the CORE** (broad + cheap, one global + one domestic). Rows 3–8 are **satellites / aligned holds**. Rows 9–15 are **prune / defer / closed**, kept on the tab **for visibility and decision-tracking** (so the cleanup has a home), clearly marked.
- **`Held?` column** distinguishes existing positions (✅) from candidates (—), per Dhiraj's ask.
- **No GOOGLEFINANCE live-price / sparkline** (daily-NAV funds); NAV/returns can be refreshed via the same INDmoney path that built this.
- **`Open?` is the living field** — re-verify before every deploy; the SEBI cap flips funds open/closed monthly.
- **Sizing reminder:** the whole tab is the *small* passive base; keep a hard ceiling so it can't crowd out the LOCKED Action-Dashboard conviction book.

## 13. PHASE 2 — explicitly DEFERRED (do not build now)

> **DEFERRED TO PHASE 2 (dollar / LRS / direct-US):** owning the **US S&P 500 & Nasdaq-100 directly via a US brokerage / LRS remittance** (his words: do this **only after exhausting the India-without-conversion options**). Rationale to revisit then: (a) it sidesteps the SEBI overseas cap and the SIP restriction entirely; (b) it can be cheaper (sub-0.10% US ETFs like VOO/QQQ) and avoids the FoF tax wrinkle (though LRS/TCS + US-situs estate-tax + 20% TCS-on-remittance rules then apply — research at Phase 2); (c) the US is at CAPE ≈40 today, so even in Phase 2 the right posture is **slow DCA, not a lumpsum** [[wait-for-fat-pitches]], [[price-paid-determines-return]]. **Not scoped, not built, not a row to act on now** — a single greyed placeholder row on the tab marks it as a known future phase.

## 14. Additional sources (Part II)

**Vault (Part II consult):** [[diversification-is-protection-against-ignorance]] · [[diversification-for-know-nothing-investors]] · [[concentrate-on-understood-businesses]] · [[concentration-beats-diversification-for-the-knowledgeable-investor]]

**Web (Part II):**
- Mirae overseas FoF list/status: [Value Research – funds open](https://www.valueresearchonline.com/stories/228335/international-mutual-funds-open-for-investment-in-india/) · [Mirae S&P500 Top50 VR](https://www.valueresearchonline.com/funds/41704/mirae-asset-sp-500-top-50-etf-fof-direct-plan/) · [Mirae Hang Seng TECH Groww](https://groww.in/mutual-funds/mirae-asset-hang-seng-tech-etf-fof-direct-growth) · [Mirae resumes overseas](https://www.valueresearchonline.com/stories/51575/mirae-asset-starts-accepting-fresh-overseas-fund-investments-again)
- Fresh closures/caps: [PGIM SIP cap ₹50k/day (Jun-2026)](https://www.businesstoday.in/mutual-funds/story/pgim-india-mf-revises-subscription-limits-for-overseas-fund-schemes-new-sip-cap-set-at-rs50000-534987-2026-06-04) · [Nippon/Axis suspensions](https://www.sahi.com/blogs/planning-global-investments-you-may-face-limits-for-now) · [Invesco reopening](https://www.indmoney.com/blog/mutual-funds/invesco-international-funds-reopening-explained)
- Valuations ex-US: [Japan – Hennessy](https://www.hennessyfunds.com/insights/investment-idea-japan-valuations) · [Japan Nikkei PE Siblis](https://siblisresearch.com/data/japan-nikkei-pe-cape/) · [Hang Seng PE GuruFocus](https://www.gurufocus.com/economic_indicators/5732/pe-ratio-ttm-for-the-hang-seng-index) · [EM valuations Siblis](https://siblisresearch.com/data/emerging-markets-valuations/)
- Japan fund: [Nippon India Japan Equity VR](https://www.valueresearchonline.com/funds/27688/nippon-india-japan-equity-fund/)

> **No fabrication (Part II):** every TER/AUM/return is a live INDmoney `get_mf_funds_details` pull on 2026-06-16; valuation and open/closed facts are web-cited; the diversification stance is a real RAG citation. Fund open/closed status and exact FoF tax classification **move monthly — re-verify at build**. Two scheme IDs marked `~` (Mirae S&P500-Top50 `~1040118`, Hang Seng TECH `~1040120`) are inferred from search and should be re-resolved via `lookup_ind_keys` at build time before any row is written.
