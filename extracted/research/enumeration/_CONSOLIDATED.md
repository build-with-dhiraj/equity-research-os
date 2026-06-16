# Enumeration Consolidation — Substack Writer Sweep

Generated: 2026-06-16
Sources: 11 JSON enumeration files in `extracted/research/enumeration/`
Baselines excluded from "NEW": the live-124 Action-Dashboard list + every ticker/alias in `reconciliation_148.json` (146 canonical symbols).

All 11 expected files resolved. (The brief listed 8 "new" filenames but the `antifragilethinking` writer was split into 3 part-files — `part1`, `part2`, `part3` — so 9 new files were actually written. None missing.)

---

## (a) Per-source tally

| Writer (file) | Scanned | Picks (appearances) | Picks (unique tickers) | Dropped | Unresolvable |
|---|---:|---:|---:|---:|---:|
| antifragilethinking — Sajal Kapoor · part1 | 123 | 55 | 42 | 74 | 5 |
| antifragilethinking — Sajal Kapoor · part2 | 150 | 7 | 7 | 72 | 0 |
| antifragilethinking — Sajal Kapoor · part3 | 143 | 66 | 39 | 90 | 3 |
| karanshah137 | 23 | 22 | 22 | 2 | 0 |
| vaibhavtambade | 23 | 11 | 11 | 1 | 0 |
| gauravtambade | 9 | 4 | 4 | 0 | 0 |
| 91capital | 23 | 3 | 3 | 19 | 0 |
| zennivesh — Ankit Kanodia | 23 | 14 | 14 | 10 | 1 |
| theloggicalinvestor | 23 | 15 | 15 | 0 | 0 |
| neelchhabra | 23 | 7 | 7 | 0 | 16 |
| value2wealth | 4 | 1 | 1 | 0 | 3 |
| **TOTAL** | **567** | **205** | — | **268** | **28** |

Notes:
- The three `antifragilethinking` part-files are the SAME author (Sajal Kapoor) sliced by archive offset (0-150 / 150-300 / 300+). Combined Sajal scan = 416 posts. His unique-ticker count across all three parts is ~70 distinct names (heavy overlap between parts because he re-covers the same pharma/CDMO stable repeatedly).
- "Picks (appearances)" counts every pick row; a stock recommended in 5 posts counts 5 times. "Unique" de-dupes within a file.
- neelchhabra's 16 "unresolvable" are all abstract framework essays with NO single named stock — correctly NOT fabricated into picks.

## (b) Grand totals

- **Total posts scanned: 567**
- **Total picks extracted (pick appearances): 205**
- **Total DROPPED (paywall-undeterminable / no-stock / illustration-only): 268**
- **Total unresolvable: 28**

## (c) NEW candidate stocks — 19 total

A NEW candidate = a stock these writers recommended that is NOT in the live-124 dashboard AND NOT in reconciliation_148.json (checked against 146 canonical recon symbols + aliases).

Sorted by convergence (writers ≥2 first) then FOREVER-likelihood (MOAT-SHAPED before VAULT-DISCOURAGED).

| # | Ticker | Company | Writer(s) | Conv | Thesis (≤14 words) | FOREVER-likelihood |
|--:|---|---|---|:--:|---|---|
| 1 | CMSINFO | CMS Info Systems | theloggicalinvestor, zennivesh | **2** | Cash-logistics consolidator, industry shakeout beneficiary; PPFAS accumulating despite UPI-kills-cash narrative | MOAT-SHAPED (platform/franchise) |
| 2 | HCG | HealthCare Global Enterprises | Sajal, theloggicalinvestor | **2** | KKR-backed oncology hospital chain; high patient lifetime value, software-driven care | MOAT-SHAPED (specialty/franchise) |
| 3 | INDGN | Indegene | theloggicalinvestor | 1 | Platform/AI-led pharma commercialisation outsourcer, mislabelled as fragile IT services | MOAT-SHAPED (platform/specialty) |
| 4 | TATATECH | Tata Technologies | Sajal | 1 | Software/ER&D engineering franchise; clockspeed and three-fitness-landscapes lens | MOAT-SHAPED (platform/specialty) |
| 5 | AXISCADES | AXISCADES Technologies | Sajal | 1 | Embedded-software/engineering for aerospace-defence precision; clockspeed software thesis | MOAT-SHAPED (specialty) |
| 6 | AEROFLEX | Aeroflex Industries | theloggicalinvestor | 1 | Flow-systems maker pivoting to high-margin AI data-centre infrastructure | MOAT-SHAPED (specialty) |
| 7 | DYNAMATECH | Dynamatic Technologies | theloggicalinvestor | 1 | Six-decade aerospace/automotive engineering franchise reinventing toward higher-value work | MOAT-SHAPED (specialty/franchise) |
| 8 | CGRAPHICS | Creative Graphics Solutions India | 91capital | 1 | Flexography core funds high-barrier Alu-Alu/PVDC pharma packaging scale-up | MOAT-SHAPED (specialty) |
| 9 | ETERNAL | Eternal (formerly Zomato) | neelchhabra | 1 | Blinkit/District/Zomato network compounding; proven learning machine | MOAT-SHAPED (platform) |
| 10 | MEESHO | Meesho | neelchhabra | 1 | Discovery engine for India's missing middle; fragmentation reframed as structure | MOAT-SHAPED (platform) |
| 11 | GLENMARK | Glenmark Pharmaceuticals | Sajal | 1 | Novel-asset out-licensing capability; pipeline credibility step-change | MOAT-SHAPED (specialty) |
| 12 | VENUSREM | Venus Remedies | 91capital | 1 | Debt-free injectables/AMR play; earnings doubled, pipeline free option | MOAT-SHAPED (specialty) |
| 13 | EMMBI | Emmbi Industries | Sajal | 1 | SME/nano-cap packaging case study; screen-without-meeting-promoter exemplar | MOAT-SHAPED (specialty, micro) |
| 14 | BAJAJCON | Bajaj Consumer Care | Sajal | 1 | Bottom-of-cycle consumption recovery candidate; hair-oil brand | MOAT-SHAPED (consumer-brand) |
| 15 | ARMANFIN | Arman Financial Services | theloggicalinvestor | 1 | MFI cycle turning; margin of safety as repayments normalise | VAULT-DISCOURAGED (NBFC/cyclical) |
| 16 | FINOPB | Fino Payments Bank | zennivesh | 1 | Rewiring to SFB; merchant network as deposit funnel | VAULT-DISCOURAGED (bank) |
| 17 | BALRAMCHIN | Balrampur Chini Mills | vaibhavtambade | 1 | Most consistent multi-feedstock distillery; ethanol value-chain anchor | VAULT-DISCOURAGED (commodity/cyclical) |
| 18 | OLAELEC | Ola Electric Mobility | theloggicalinvestor | 1 | 75% fall, broken narrative; speculative search for profitability inflection | VAULT-DISCOURAGED (cyclical/turnaround) |
| 19 | BLACKBUCK | Blackbuck (Zinka Logistics) | theloggicalinvestor | 1 | Trucking platform where scale meets cash flow; operating-leverage inflection | VAULT-DISCOURAGED (platform, unprofitable) |

Convergence note: only **2** of the 19 NEW names have 2+ writer convergence — **CMSINFO** (theloggicalinvestor + zennivesh, the strongest signal, both bullish on cash-logistics consolidation) and **HCG** (Sajal long-term SIP hold + theloggicalinvestor turnaround). The other 17 are single-writer.

## (d) Paywall-honesty note

Of the 268 DROPPED posts, the overwhelming majority were dropped under the never-fabricate / paywall-honesty rule rather than because they were off-topic:

- **Sajal (antifragilethinking)** drove 236 of the 268 drops (74 + 72 + 90). His feed is ~75% paid (101/123 in part1 alone are paywalled). The dominant drop reason is **"paywalled; abstract framework/podcast preview header-only — stance undeterminable"** or **"company explicitly named only as an illustration, not a recommendation"** (his own disclaimers: "names are NOT a recommendation," "used solely to explain psychology"). Roughly **~140 of his drops are genuine paywall-undeterminable cases** where a stock may exist behind the wall but the free preview did not let us determine the ticker or the bull/bear direction — these were dropped and counted, never guessed.
- **91capital** dropped 19: nearly all are posts where the recommended company is **deliberately kept anonymous** by the author ("deep-dive company deliberately not named," "South-India cement co described but unnamed," "we do not own AGI Greenpac — not a recommendation"). Honest drops, no ticker invented.
- **zennivesh** dropped 10 pure philosophy/strategy essays (no single stock); 1 unresolvable (GrafTech, NYSE-only).
- **value2wealth** 3 unresolvable are all TechNVision (BSE-only, no NSE listing) or a generic SaaS thought experiment — author explicitly states "not for buy/sell."
- **karanshah137 / vaibhavtambade / gauravtambade / theloggicalinvestor / neelchhabra** are almost entirely FREE feeds, hence near-zero paywall drops.

Bottom line: **no ticker was ever guessed from a paywalled preview.** Where the free preview could not unambiguously resolve the recommended stock, the post was dropped and tallied transparently (scanned → extracted → dropped-undeterminable → unresolvable).
