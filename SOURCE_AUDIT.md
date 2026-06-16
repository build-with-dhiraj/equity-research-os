# Stock Source Provenance Audit + Convergence

> **As of 2026-06-16.** Where every stock in the work came from, its status (in-sheet / reviewed-but-not-added / not-yet-reviewed), and which stocks the most writers converged on.
> **How built (double-checked):** 2 parallel gatherers (Substack vs non-Substack), each self-verified, then an INDEPENDENT verifier re-derived every number from the raw files — which corrected 5 counts (Sajal 47→45, Uday 4→3, Neel 4→3, 91capital 3→2, zennivesh 7→3) and the watchlist pending pool (→146). The convergence table was self-verified from the raw `writers`/`by` fields and is consistent with the corrected audit.
> **Refresh after onboarding:** the live dashboard (124) + `reconciliation_148.json` evolve; re-run the audit against the new sheet to keep counts current.

---

## 1. How the 124 in-sheet stocks got there (sums exactly)

| Source bucket | In sheet | Note |
|---|---|---|
| Original aggregation (Tambades / Karan / Megatrend / Dhruva) | **45** | pre-hunt xlsx picks (`_final_v2.json`) |
| Writer-hunt — named writers (deduped unique) | **57** | keeper + credentialed |
| Vault-grilled, **no named writer** | **10** | ASTRAMICRO, BIKAJI, CERA, DATAPATTNS, GENUSPOWER, IOC, LAURUSLABS, RITES, SOLARINDS, VOLTAMP |
| Watchlist Batch 1 (consumer brands) | **11** | all reviewed → WATCH, all added |
| BSE (ad-hoc dossier) | **1** | standalone |
| **Total** | **124** | ✓ 45+57+10+11+1 |

---

## 2. Substack writers we've pulled stocks from

| Writer (handle) | Category | Unique picks we have | In sheet | Reviewed → AVOID (not added) — reason | Not-yet-reviewed | Full archive known? |
|---|---|---|---|---|---|---|
| Tambades + Karan + Megatrend + Dhruva | ours | 45 (V9·K22·G4·Meg7·Dhr3) | 45 | 0 | ongoing picks not extracted | ✅ original 45; ⚠️ ongoing UNKNOWN |
| Sajal Kapoor (antifragilethinking) | keeper | 87 mapped (of ~442 posts) | 45 | 10 (Hikal, Sequent — ROIC<CoC; Shivalik, Solara, Aarti-Pharma, Jagsonpal, PPL, Interarch — no moat / over-IV) | ~30 | ❌ half the archive unmapped |
| Uday Chandak (udaychandak) | keeper | 6 | 3 | 0 | 2 (VEEFIN, LEMONTREE) | ✅ ~complete |
| Rohit Tomar (rtomar) | near | 20 | 3 | 1 (SHILPAMED — turnaround unproven) | 16 (incl. KPIGREEN = a *short* thesis) | ~ mostly |
| Neel Chhabra (neelchhabra-note) | near | 12 | 3 | 0 | 8 (2 stale-2022) | ⚠️ older feed UNKNOWN |
| Manthan Rastogi (manthanrastogi) | keeper | 9 | 2 (shared) | 1 (NATCOPHARM — Revlimid concentration) | 6 (mostly stale) | ~ mostly |
| value2wealth | near | 2 | 0 | 1 (TECHNVI — no analysis, AI-gen, ROE 1.4%) | 1 (Pace Digitek) | ✅ complete (4 posts) |
| 91capital (G. Agrawal) | credentialed | 20 sampled | 2 (PFC, RECLTD) | 2 (NH — ROIC destruction; VENUSREM — no moat) | ~14 | ❌ sampled, not full |
| zennivesh (A. Kanodia) | credentialed | 29 sampled | 3 (IRIS, WENDT, MEDIASSIST) | 2 (TEGA — narrow moat; JINDRILL — commodity driller) | ~24 | ❌ sampled, not full |
| margin0fsafety (M. Gill) | credentialed | 11 | 2 (KRONOX, EDELWEISS) | 1 (JINDRILL — shared) | 6 | ✅ ~complete |
| firstprinciplesinvesting (Rahul Rao) | cut-agenda | 24 | 2 (convergence) | 0 | 22 (stale special-sits) | enumerated; **EXCLUDED as a source** (course funnel) |

*Per-writer in-sheet counts double-count 8 multi-writer stocks → deduped unique = 57. ~15 unique reviewed-AVOID names are kept off the dashboard (dossier-only).*
*`reconciliation_148.json`: 148 candidates (145 unique after 3 alias dups) → 52 onboarded / 96 remaining.*

---

## 3. Substack sources CONSIDERED but zero picks ever pulled

| Group | Handles | Why zero |
|---|---|---|
| Thinkers / yardsticks | aswathdamodaran, refsrc, srajagopalan | method/macro benchmark; no pick extraction |
| Global operators (watch-only / ETF-proxy) | krokerequityresearch, schwarcapital, heavymoatinvestments, undiscoveredcompounders, mrdeepvalue, jimmyinvestor | global stocks, ~0 India overlap; can't buy directly |
| Cut for agenda | hiddengemsinvesting, abhaysterminal, deepdivecaps, proinvestnirmiti, equityedgeresearch, peekbehindthenumbers | fund-house / course / product funnels |
| Excluded feeds | theequityecho, mindsnacksblog123, abhinavmishra, secondsource, nextgeninvestors, indiancompounders | generalist / GARP / teaser; failed strict-B/M or reach |
| Near-tier, assessed, not pursued | theloggicalinvestor, valueequityin, folokdutta, thesageresearch, candorinvesting, finstor85, luckymarshmallow, neelchhabra (older feed) | below-tier, or reached the sheet only via convergence with a kept writer |

---

## 4. Non-writer pools (the big remaining queues)

| Source | Total unique | In sheet | Not-yet-reviewed | Note |
|---|---|---|---|---|
| INDmoney watchlists | 179 | 33 | **146** | Batches 2–5 — largest unreviewed queue (banks/commodities/PSU/penny mostly vault-discouraged) |
| Your holdings (Indian equity) | 89 | 23 | **66** | stocks you OWN that never went through the pipeline |
| Watchlist Batch 1 (done) | 11 | 11 | 0 | all reviewed → WATCH |

*(33 watchlist names + 51 holdings overlap with other buckets — not additive.)*

---

## 5. The honest gaps — "what we don't even know"

1. **Sajal Kapoor** — mapped 87 picks of a ~442-post archive; **~half his picks are unenumerated** (paywalled/newer). Biggest single coverage hole.
2. **91capital & zennivesh** — only *sampled* (20, 29); full archives never exhaustively pulled.
3. **Karan Shah** — 22 picks onboarded (the originals), but **~23 of his 47 free posts were never scanned** for new picks.
4. **The Tambades** — original 13 picks are in; their *ongoing* coverage was never systematically extracted.
5. **146 watchlist names + 66 of your holdings** sit entirely unreviewed.

---

## 6. Convergence — stocks by number of distinct writers

**Max = 3 writers.** Distribution: **2 stocks @ 3 writers · 24 @ 2 · ~196 @ 1** (~220 unique tickers across all sources).

### 3-writer champions
**BLUEJET** (in sheet, WATCH) — Rohit: "delayed-not-lost Red Sea revenue → ~₹6,000 Cr moat at 70% off" · Manthan: "contrast-media oligopoly + CDMO optionality, but mcap > SoTP" · Sajal: ⚠️ tagged but no article found (attribution unconfirmed).
**IEX** (in sheet, WATCH) — Sajal: "asset-light exchange monopoly, 85% margins, but *regulatory* moat → not forever" · Manthan: "15-yr liquidity flywheel being dismantled; APTEL stay is 'overtime, not game over'" · Ankit Kanodia: "market-coupling overhang; analytical, not a clean buy."

### 2-writer convergence (high-signal)
| Stock | Writers | Crisp takes | In sheet | Verdict |
|---|---|---|---|---|
| UNIECOM (Unicommerce) | Uday + Neel | "digital toll-booth, B2B SaaS monopoly, NRR>100%" / "coordination node — essentially won India" | ✅ | WATCH |
| SAMMAANCAP | Uday + FirstPrinciples | ⚔️ bull "bad book cut, clean AUM compounds" vs **bear (exited '24)** "turnarounds seldom turn" | ✅ | WATCH |
| CARBORUNIV (CUMI) | Sajal + Neel | "commodity→specialty re-rating" / "manufacturing-renaissance materials compounder" | ✅ | WATCH |
| INTELLECT | Sajal + Neel | Neel: "the *product* in fintech, license-once-sell-forever"; Sajal: uncaptured | ✅ | WATCH |
| AARTIDRUGS | Rohit + Sajal | Rohit: "low-cost API, new plants 30% utilized, re-rating not started"; Sajal: ⚠️ likely Aarti-*group* mislabel | ✅ | WATCH |
| TARSONS | Rohit + Sajal | Rohit: "82% drawdown was IPO-capex math; labware monopoly"; Sajal: "growth deferred" (skeptical) | ✅ | WATCH |
| SHILPAMED | Rohit + Sajal | Rohit: "₹2,000 Cr capex cycle done, best-ever margins"; Sajal: vs-Divi's (paywalled) | ❌ | AVOID |
| NATCOPHARM | Sajal + Manthan | both: Revlimid over-concentration, patent expires Jan-2026 | ❌ | AVOID |
| SYNGENE | Sajal + Neel | Sajal: "skin-in-the-game vs Neuland/Laurus"; Neel: ⚠️ no article found in his archive | ✅ | WATCH |
| JINDRILL | zennivesh + margin0fsafety | both: "bought jackup rigs cents-on-the-dollar, high-ROE on the cycle" | ❌ | AVOID |
| SHILCHAR | Vaibhav + Megatrend | "debt-free transformer, ROCE ~50%, 48% exports" — but peak-cycle | ✅ | WATCH |
| IKS | Vaibhav + Dhruva | "switching-cost RCM, 95% recurring" — but TruBridge leverage + KPMG flag | ✅ | WATCH |

**Sajal + zennivesh cluster (10 more @ 2):** DAMCAPITAL✅, MAHLOG✅, UNIPARTS✅, RATEGAIN, PAYTM, MAXIND, BRANDCONC, LANDMARK, SHRIRAMPPS, RAYMONDREL (Sajal flagged; specific take paywalled — zennivesh's angle shown elsewhere). Plus **SENORES**✅ (Sajal + 91capital) and **CSBBANK** (Sajal + margin0fsafety).

---

## 7. Data-quality flags
- The writer-count uses `reconciliation_148.json`'s `writers` field. For **BLUEJET–Sajal, AARTIDRUGS–Sajal, SYNGENE–Neel, INTELLECT–Sajal** the specific article was NOT found in that writer's captured archive → likely fuzzy-match over-attribution; true convergence may be one lower for those. All other counts confirmed in both the raw field AND captured source.
- `reconciliation_148.json` carried 3 alias dups (UNICOMMERCE→UNIECOM, PRAJIND-DUP, KRONOX-DUP) — resolved 2026-06-16.

---

## 8. Enumeration sweep (2026-06-16) — the unscraped-archive gap CLOSED

**567 posts scanned** across 11 archive-slices (Sajal Kapoor ×3 = 416 posts, Karan, both Tambades, 91capital, zennivesh, theloggicalinvestor, neelchhabra-older, value2wealth). **Paywall-honest: 268 dropped (stock not determinable from free preview) + 28 unresolvable — zero tickers guessed.** Sajal drove ~236 drops (~75% paid feed); 91capital deliberately anonymizes its picks (19 dropped). Full record: `extracted/research/enumeration/_CONSOLIDATED.md` + per-writer JSONs.

**KEY FINDING:** IGI & CAMS — Dhiraj's only two FOREVER holds — are **both Vaibhav Tambade picks.** The mentor signal found both lifetime holds; TINNA shows **both Tambade brothers** converging. The Tambade reading-list is the best FOREVER-finder.

**19 NEW candidates** (not on the 124, not in reconciliation) — folded into the FOREVER pool:

| Ticker | Company | Writer(s) | Conv | FOREVER-likelihood |
|---|---|---|:--:|---|
| **CMSINFO** | CMS Info Systems | theloggicalinvestor + zennivesh | **2** | 🏰 platform/franchise (PPFAS accumulating) |
| **HCG** | HealthCare Global | Sajal (SIP hold) + theloggicalinvestor | **2** | 🏰 oncology hospital franchise (KKR-backed) |
| INDGN | Indegene | theloggicalinvestor | 1 | 🏰 pharma-commercialization platform |
| TATATECH | Tata Technologies | Sajal | 1 | 🏰 ER&D software franchise |
| AXISCADES | AXISCADES Tech | Sajal | 1 | 🏰 aerospace/defence embedded SW |
| AEROFLEX | Aeroflex Industries | theloggicalinvestor | 1 | 🏰 flow-systems → AI data-centre |
| DYNAMATECH | Dynamatic Tech | theloggicalinvestor | 1 | 🏰 aerospace/auto engineering |
| CGRAPHICS | Creative Graphics | 91capital | 1 | 🏰 pharma packaging specialty |
| GLENMARK | Glenmark Pharma | Sajal | 1 | 🏰 novel-asset out-licensing |
| EMMBI | Emmbi Industries | Sajal | 1 | 🏰 specialty packaging (micro) |
| BAJAJCON | Bajaj Consumer Care | Sajal | 1 | 🏰 consumer-brand (hair oil) |
| ETERNAL | Eternal (Zomato) | neelchhabra | 1 | ⚠️ platform, unproven economics → P2/too-hard |
| MEESHO | Meesho | neelchhabra | 1 | ⚠️ platform, unproven → P2/too-hard |
| ARMANFIN | Arman Financial | theloggicalinvestor | 1 | 🅿️ NBFC (vault-discouraged) |
| FINOPB | Fino Payments Bank | zennivesh | 1 | 🅿️ bank |
| BALRAMCHIN | Balrampur Chini | Vaibhav Tambade | 1 | 🅿️ sugar/ethanol cyclical |
| OLAELEC | Ola Electric | theloggicalinvestor | 1 | 🅿️ EV turnaround |
| BLACKBUCK | Zinka Logistics | theloggicalinvestor | 1 | 🅿️ platform, unprofitable |

(VENUSREM also surfaced from 91capital but is already graded AVOID — excluded.) **Top new FOREVER leads: CMSINFO, HCG** (2-writer), then the moat-shaped single-writer names. These join P1/P2 of the badged FOREVER pool (alongside KFINTECH, CDSL, TRENT, etc.).
