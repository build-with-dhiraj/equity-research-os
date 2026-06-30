#!/usr/bin/env python3
"""
G6 — non-DCF names:
  LOSS-MAKERS (method=EV/Sales): Exicom Tele-Systems, E2E Networks Limited.
    EV = mcap + net debt; EV/Sales on latest (FY26) sales. Judge vs growth /
    path-to-profit. implied_growth_pct left 0; confidence Low; detail in notes.
  InvIT (method=yield): Altius Telecom Infrastructure Trust (formerly Data
    Infrastructure Trust). Compare current distribution yield to a ~9-10% required
    yield for a AAA infra InvIT. implied_growth_pct left 0; detail in notes.

Then merges with the reverse-DCF partial (v2/_g6_reverse_partial.json) and writes
the final v2/g6.json (schema v2[]).
"""
import json

REQUIRED_INVIT_YIELD = 9.5  # midpoint of ~9-10% required for a AAA infra InvIT

evs = []

# ---------------- LOSS-MAKERS: EV/Sales ----------------
loss = [
    dict(
        company="E2E Networks Limited",
        current_price=453.0, mcap_cr=9310.0, net_debt_cr=159.0, sales_cr=246.0,
        rev_growth_pct=49.8,
        # EV/Sales judged: extremely high multiple on a loss-maker -> low score
        score=1.5, verdict="Heroic / Expensive",
        confidence="Low",
        notes_core=(
            "AI cloud / GPU-infrastructure (NVIDIA H100/H200 clusters), heavy capex/investment phase. "
            "FY26 standalone NET LOSS ~Rs16cr (vs Rs47cr profit FY25) as depreciation+finance costs from "
            "the GPU buildout outpace revenue scaling; ROCE -0.51%, ROE -0.95%. No meaningful PAT => NO DCF. "
        ),
        rationale=(
            "EV/Sales ~{evs:.0f}x (EV = mcap 9,310 + net debt ~159 = ~9,469cr / FY26 sales 246cr) is "
            "EXTREMELY HIGH and rests entirely on a steep, sustained AI-cloud growth + future-margin story "
            "rather than current economics. Revenue did surge +49.8% FY26 (Q4 +185.75% YoY) and Q4 EBITDA "
            "margin hit 60.7% (EBITDA +335.6% YoY), so there IS a credible scaling/operating-leverage path - "
            "but at ~38x sales the price already discounts years of flawless execution while the company is "
            "GAAP loss-making and burning capex (CWIP 533cr, borrowings up to 159cr). Promoter holding fell "
            "to 39.45% (from 43.60%) - dilution/sell-down to watch. Net debt may be modestly OVERSTATED "
            "(cash not separately itemised on screener; investments ~0). Score low (1.5) on valuation; the "
            "growth optionality keeps it off the floor. CONFIDENCE LOW (loss-maker, valuation method only)."
        ),
        sources=[
            "screener.in/company/E2E/ (FY26 sales 246cr, FY25 164cr rev +49.78%, PAT FY26 -16cr vs +47cr FY25, ROCE -0.51%, OPM 60.75%, borrowings 159cr, investments 0, CWIP 533cr, mcap 9310cr, PB 5.53, promoter 39.45%)",
            "extracted/enriched/batch_6.json (price 453, Q4 rev +185.75% YoY, Q4 EBITDA 58.1cr +335.6%, Q4 PAT 8.56cr -51.3% YoY, promoter down from 43.60%)",
            "univest.in / scanx.trade (Q4 FY26 results, AI-cloud GPU buildout)",
        ],
    ),
    dict(
        company="Exicom Tele-Systems",
        current_price=134.0, mcap_cr=1862.0, net_debt_cr=712.0, sales_cr=1152.0,
        rev_growth_pct=32.7,
        score=2.5, verdict="Reasonable-to-cheap on sales, but loss-making",
        confidence="Low",
        notes_core=(
            "EV chargers / power systems (incl. Tritium, Australia EV-charger acquisition). DEEPLY "
            "loss-making: FY26 consolidated PAT -274cr (loss WIDENED from -110cr FY25); ROCE -14.7%, "
            "ROE -40.8%, OPM -9%. High leverage D/E ~1.1 on eroding equity. NO DCF. "
        ),
        rationale=(
            "EV/Sales ~{evs:.1f}x (EV = mcap 1,862 + net debt ~712 = ~2,574cr / FY26 sales 1,152cr) is "
            "MODERATE/LOW in absolute terms - this is a real-revenue hardware business (rev +32.7% FY26, "
            "Q4 +45.9% YoY), unlike a pure story stock. The cheapness vs sales is offset by (a) a WIDENING "
            "loss and negative margins, (b) high leverage on a shrinking equity base, and (c) the Tritium "
            "integration drag (12m in FY26 vs 7m FY25). GREEN SHOOTS: Q4 consolidated EBITDA turned ~breakeven "
            "(+Rs0.3cr, first time post-Tritium) and Q4 net loss narrowed to -54cr from -62cr, so there is a "
            "plausible path to profitability that a low EV/Sales would reward if margins inflect. Net debt may "
            "be modestly OVERSTATED (cash not itemised; investments ~1cr). Promoter ~66.47% with ~1.85% pledge. "
            "Middle score (2.5): cheap-ish multiple but unproven profitability + leverage risk. CONFIDENCE LOW."
        ),
        sources=[
            "screener.in/company/EXICOM/consolidated/ (FY26 sales 1152cr, FY25 868cr rev +32.7%, PAT FY26 -274cr vs -110cr FY25, ROCE -14.7%, ROE -40.8%, OPM -9%, borrowings 713cr, investments 1cr, D/E 1.10, mcap 1862cr, PB 2.86, promoter 66.47%, pledge 1.85%)",
            "extracted/enriched/batch_1.json (price 134, Q4 rev +45.9% YoY, Q4 EBITDA ~breakeven +0.3cr, Q4 net loss -54cr narrowed from -62cr, Tritium 12m vs 7m driver)",
            "prnewswire / scanx.trade (Q4 FY26 strongest quarter, Nextwave pledge 1.85%)",
        ],
    ),
]

for d in loss:
    ev = d["mcap_cr"] + d["net_debt_cr"]
    ev_sales = ev / d["sales_cr"]
    notes = (
        f"[{d['confidence']} confidence] METHOD = EV/Sales (loss-making, NO DCF). "
        f"EV/Sales = {ev_sales:.1f}x (EV = mcap {d['mcap_cr']:.0f} + net debt {d['net_debt_cr']:.0f} "
        f"= {ev:.0f}cr / FY26 sales {d['sales_cr']:.0f}cr). FY26 rev growth +{d['rev_growth_pct']:.1f}%. "
        + d["notes_core"]
        + d["rationale"].format(evs=ev_sales)
        + " Illustrative only."
    )
    evs.append({
        "company": d["company"],
        "method": "EV/Sales",
        "current_price": round(d["current_price"], 2),
        "discount_rate_ke": 0.0,
        "implied_growth_pct": 0.0,
        "demonstrated_growth_pct": round(d["rev_growth_pct"], 1),
        "verdict": d["verdict"],
        "valuation_score_1to5": round(d["score"], 2),
        "fair_value_base": 0.0,
        "upside_pct": 0.0,
        "confidence": d["confidence"],
        "ev_sales_x": round(ev_sales, 2),
        "notes": notes,
        "sources": d["sources"],
    })
    print(f"{d['company']:<28} EV/Sales {ev_sales:5.1f}x  score {d['score']}  ({d['verdict']})")

# ---------------- InvIT: yield-based ----------------
invit = dict(
    company="Altius Telecom Infrastructure Trust (formerly Data Infrastructure Trust)",
    current_price=170.0, dist_yield_pct=9.26, dpu_fy26=15.6447,
    net_debt_aum_pct=45.23, rating="AAA/Stable (CARE)", wale_yrs=16, nav=170.77,
)
yld = invit["dist_yield_pct"]
gap = yld - REQUIRED_INVIT_YIELD
if yld >= REQUIRED_INVIT_YIELD + 1.0:
    iv_verdict, iv_score = "Cheap (yield above required)", 4.0
elif yld >= REQUIRED_INVIT_YIELD - 0.5:
    iv_verdict, iv_score = "Fairly valued (yield ~= required)", 3.5
elif yld >= REQUIRED_INVIT_YIELD - 1.5:
    iv_verdict, iv_score = "Slightly rich (yield below required)", 3.0
else:
    iv_verdict, iv_score = "Expensive (yield well below required)", 2.0

iv_notes = (
    f"[High data confidence on metrics; Medium on valuation judgement] METHOD = distribution-yield. "
    f"Current distribution yield ~{yld:.2f}% (screener basis; FY26 DPU Rs{invit['dpu_fy26']:.2f} = "
    f"Rs10.28 return-ON + Rs5.36 return-OF capital; some sources cite up to ~12.8% on a different/"
    f"trailing-quarterly basis). Required yield for a AAA infra InvIT taken ~{REQUIRED_INVIT_YIELD:.1f}% "
    f"(9-10% band). Yield gap {gap:+.2f}ppt vs required => {iv_verdict}. "
    f"Telecom-tower InvIT, Brookfield-sponsored (~89.79% units), Jio anchor tenant, WALE ~{invit['wale_yrs']} yrs, "
    f"domestic rating {invit['rating']}. Net Debt/AUM {invit['net_debt_aum_pct']:.1f}% (elevated leverage - "
    f"typical for towers but caps distribution upside and adds rate sensitivity). Distributed ~98% of NDCF in "
    f"FY26; FY26 adjusted revenue Rs12,262cr (+25.2%), Cash EBITDA Rs8,301cr (+18.9%). Price Rs{invit['current_price']:.0f} "
    f"~= fair-value NAV Rs{invit['nav']:.2f}/unit (trading AT NAV). Read: a ~9.3% yield on a AAA, ~16yr-WALE, "
    f"Jio-backed tower platform is roughly AT-to-slightly-cheap vs the ~9.5% required - the ~return-OF-capital "
    f"component (Rs5.36 of the Rs15.64 DPU) means part of the headline yield is capital return, so the "
    f"sustainable cash yield is lower (~6% return-ON-capital), which argues against scoring it as outright "
    f"cheap. Score {iv_score} (fairly valued). Risks: 45% net-debt/AUM + rate sensitivity, single-tenant "
    f"(Jio) concentration, return-OF-capital optics. implied_growth_pct left 0 (yield method). Illustrative only."
)
evs.append({
    "company": invit["company"],
    "method": "yield",
    "current_price": round(invit["current_price"], 2),
    "discount_rate_ke": 0.0,
    "implied_growth_pct": 0.0,
    "demonstrated_growth_pct": 25.2,  # FY26 adjusted revenue growth (context only)
    "verdict": iv_verdict,
    "valuation_score_1to5": round(iv_score, 2),
    "fair_value_base": round(invit["nav"], 2),  # NAV as reference fair value
    "upside_pct": round((invit["nav"] / invit["current_price"] - 1) * 100, 1),
    "confidence": "Medium",
    "distribution_yield_pct": yld,
    "required_yield_pct": REQUIRED_INVIT_YIELD,
    "notes": iv_notes,
    "sources": [
        "screener.in/company/543225/consolidated/ (distribution yield 9.26%, FY26 rev 24,165cr / adj 12,262cr +25.2%, PAT 1107cr, borrowings 52,667cr, Net Debt/AUM 45.23%, mcap 51,806cr, promoter/unitholder Brookfield 89.79%)",
        "extracted/enriched/batch_6.json (DPU Rs15.6447 = Rs10.2834 ON + Rs5.3613 OF capital; Q-distribution Rs4.0116 declared 28-May-2026; ~98% NDCF distributed; AAA/Stable CARE; WALE ~16y; NAV Rs170.77; Jio anchor)",
        "scanx.trade / altiusinfra.com (FY26 cumulative distributions Rs214.7bn; Cash EBITDA Rs8,301cr +18.9%)",
    ],
})
print(f"{invit['company'][:40]:<42} yield {yld:.2f}% vs req {REQUIRED_INVIT_YIELD}%  score {iv_score}  ({iv_verdict})")

# ---------------- MERGE with reverse-DCF partial ----------------
with open("/Users/Dhiraj/dev/invest/extracted/valuation/v2/_g6_reverse_partial.json") as f:
    reverse = json.load(f)

# Final ordering = the user's stated 7 (exact names)
order = [
    "Pearl Global Industries",
    "Anant Raj Limited",
    "Bhagyanagar India Limited",
    "Wakefit Innovations Limited",
    "Exicom Tele-Systems",
    "E2E Networks Limited",
    "Altius Telecom Infrastructure Trust (formerly Data Infrastructure Trust)",
]
by_name = {r["company"]: r for r in (reverse + evs)}
final = {"v2": [by_name[name] for name in order]}

with open("/Users/Dhiraj/dev/invest/extracted/valuation/v2/g6.json", "w") as f:
    json.dump(final, f, indent=2, ensure_ascii=False)
print("\nWROTE /Users/Dhiraj/dev/invest/extracted/valuation/v2/g6.json with", len(final["v2"]), "companies")
