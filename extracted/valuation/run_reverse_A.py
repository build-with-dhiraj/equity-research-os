#!/usr/bin/env python3
"""
REVERSE-DCF "market-implied growth" + expectations verdict for 5 Indian stocks.

Uses the installed creating-financial-models skill (DCFModel). Money in Rs crore,
shares in crore => value_per_share in Rs.

Discount rate (less punitive than the original 7.5% ERP runs):
    Ke = 0.069 + beta*0.055  (risk-free 6.9%, ERP 5.5%)
    WACC via model.calculate_wacc(rf=0.069, beta, market_premium=0.055,
                                  cost_of_debt, debt_to_equity)
Terminal growth = 0.045 for ALL reverse/forward calcs here.

Per-company wiring is reproduced from the ORIGINAL forward scripts so STEP 1 is
faithful and the reverse solve is self-consistent:
  - A-group (IGI, MSTC, Shilchar): native project_cash_flows (model seeds
    prev_nwc = base_revenue*0.10); WACC debt weight = gross_debt / mcap.
  - B-group (CAMS, Ajax): re-anchor prev_nwc to last actual historical NWC
    (fixes the model's year-1 dNWC artifact); explicit debt_to_equity constant.

STEP 1: forward fair value at the new Ke rate, SAME base assumptions
        (margins/capex/nwc + original base rev_growth taper) -> fair_value_12pct_base.
        (Label "12pct" follows the requested JSON field name; the actual rate is
        the lower-ERP Ke/WACC printed per company.)
STEP 2: REVERSE-DCF -> hold margin/capex/nwc/terminal fixed, treat revenue_growth
        as a FLAT g for all 5 years, binary-search g in [-0.10, 0.60] until equity
        value/share == current_price (tol 0.5%). g = implied_rev_growth_pct.
STEP 3: verdict vs demonstrated_3y_rev_cagr_pct + valuation_score_1to5.
"""
import sys, json, copy
sys.path.insert(0, "/Users/Dhiraj/.claude/skills/creating-financial-models")
from dcf_model import DCFModel

RFR = 0.069
ERP = 0.055          # less-punitive equity risk premium
TAX = 0.25
TERMINAL = 0.045     # fixed for all reverse/forward calcs here
N = 5

# ----------------------------------------------------------------------------
# Company specs. wiring="A" -> native NWC seed + gross-debt/mcap WACC weight.
#                wiring="B" -> re-anchored NWC + explicit debt_to_equity.
# base_rev_growth = the ORIGINAL forward taper used previously (reused verbatim).
# ----------------------------------------------------------------------------
SPECS = [
    dict(
        company="International Gemmological Institute (IGI)", wiring="A",
        current_price=368.0, shares_out_cr=43.24, net_debt_cr=-130.0, gross_debt_cr=143.0,
        hist_rev=[491, 639, 1053, 1229], hist_ebitda=[335, 450, 600, 737],
        hist_capex=[43, 85, 1634, 307], hist_nwc=[49, 64, 105, 123], hist_years=[2022, 2023, 2024, 2025],
        ebitda_margin=0.60, capex_pct=0.08, nwc_pct=0.10,
        beta=1.1, cost_of_debt=0.09,
        base_rev_growth=[0.30, 0.26, 0.22, 0.16, 0.10],
        demonstrated_3y_rev_cagr_pct=36.0,
        notes_extra="Demonstrated 3Y rev CAGR ~36% (FY22 491->FY25 1229cr). Dec FY-end. Net cash 130cr. Beta 1.1 assumed (listed Dec-2024). EBITDA 60% normalized vs ~73% TTM OPM.",
        sources=[
            "screener.in/company/IGIL/consolidated/ (rev Dec22-25 491/639/1053/1229, OPM 57-73%, borrowings 143cr)",
            "stockanalysis.com/quote/nse/IGIL (cash 272.8cr, debt 142.8cr, net cash 130cr)",
            "enriched/batch_4.json (price 368, mcap 15921cr, shares 43.24cr); reused dcf_A.json base inputs",
        ],
    ),
    dict(
        company="MSTC Limited", wiring="A",
        current_price=512.0, shares_out_cr=7.04, net_debt_cr=-233.0, gross_debt_cr=145.0,
        hist_rev=[876, 721, 316, 311, 370], hist_ebitda=[9, 193, 82, 178, 219],
        hist_capex=[15, 20, 10, 12, 15], hist_nwc=[44, 36, 16, 16, 19], hist_years=[2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.55, capex_pct=0.03, nwc_pct=0.05,
        beta=1.0, cost_of_debt=0.09,
        base_rev_growth=[0.12, 0.10, 0.09, 0.07, 0.05],
        # legacy bulk-trading wound down -> trailing 3Y CAGR is NEGATIVE; use FORWARD/segment
        # growth off the new asset-light e-auction base (FY24 316 -> FY26 370 ~ 8.2%/yr).
        demonstrated_3y_rev_cagr_pct=8.0,
        notes_extra="Trailing 3Y revenue CAGR is NEGATIVE (legacy bulk-trading wound down FY22 876->FY24 316cr). Per instruction, demonstrated figure uses the FORWARD/segment growth of the new asset-light e-auction base (FY24 316->FY26 370cr ~8%/yr). High 7.9% div yield -> FCF largely distributed; treasury/EMD float not modeled beyond net-debt credit. PSU (Govt 64.75%).",
        sources=[
            "screener.in/company/MSTCLTD/consolidated/ (rev FY22-26 876/721/316/311/370; OPM up to 59%; borrowings 145cr)",
            "tickertape.in/stocks/mstc-MSTC (FY26 rev 369.66cr); WebSearch closing cash ~378cr, net cash 233cr",
            "enriched/batch_1.json (price 512, mcap 3607cr, div yield 7.9%); reused dcf_A.json base inputs",
        ],
    ),
    dict(
        company="Shilchar Technologies Ltd", wiring="A",
        current_price=4069.0, shares_out_cr=1.144, net_debt_cr=-246.0, gross_debt_cr=0.0,
        hist_rev=[180, 280, 397, 623, 652], hist_ebitda=[19, 53, 113, 185, 190],
        hist_capex=[8, 12, 23, 48, 169], hist_nwc=[36, 56, 79, 125, 130], hist_years=[2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.29, capex_pct=0.10, nwc_pct=0.20,
        beta=1.15, cost_of_debt=0.09,
        base_rev_growth=[0.25, 0.22, 0.18, 0.12, 0.08],
        demonstrated_3y_rev_cagr_pct=32.0,
        notes_extra="Demonstrated 3Y rev CAGR ~32% (FY23 280->FY26 652cr); FY26 growth slowed to 4.7% (export/logistics). 14,000 MVA capacity expansion live to Apr-2027 is the swing. Debt-free, net cash 246cr. Beta 1.15 assumed (small-cap).",
        sources=[
            "screener.in/company/SHILCTECH/ (rev FY22-26 180/280/397/623/652; OPM 29-30%; borrowings 0)",
            "stockanalysis.com/quote/nse/SHILCTECH (cash 44cr, ST invest 202cr, net cash 245.9cr)",
            "enriched/batch_4.json (price 4069, mcap 4655cr, ROCE 50.7%); reused dcf_A.json base inputs",
        ],
    ),
    dict(
        company="Computer Age Management Services (CAMS)", wiring="B",
        current_price=761.0, shares_out_cr=24.8, net_debt_cr=-382.0, debt_to_equity=0.06,
        hist_rev=[972.0, 1137.0, 1422.0, 1516.0], hist_ebitda=[421.0, 505.0, 652.0, 683.0],
        hist_capex=[150.0, 188.0, 132.0, 270.0], hist_nwc=[97.0, 114.0, 142.0, 152.0], hist_years=[2023, 2024, 2025, 2026],
        ebitda_margin=0.45, capex_pct=0.10, nwc_pct=0.10,
        beta=0.85, cost_of_debt=0.085,
        base_rev_growth=[0.11, 0.095, 0.08, 0.065, 0.05],
        demonstrated_3y_rev_cagr_pct=16.0,
        notes_extra="Demonstrated 3Y rev CAGR 16% (FY23 972->FY26 1516cr); recent momentum ~7%. Asset-light MF RTA. Net cash shown conservatively -382cr (incl ~871cr other liquid -> ~1250cr). beta 0.85 assumed. FY26 capex elevated; normalized 10%.",
        sources=[
            "screener.in/company/CAMS/consolidated/ (price 761, mcap 18872cr, FY23-26 sales/EBITDA, borrowings 64cr, investments 446cr)",
            "enriched/batch_4.json (rev_cagr_3y 16%, PAT, net cash, Q4 FY26); reused dcf_B.json base inputs",
        ],
    ),
    dict(
        company="Ajax Engineering", wiring="B",
        current_price=602.0, shares_out_cr=11.43, net_debt_cr=-1120.8, debt_to_equity=0.0,
        hist_rev=[1151.0, 1741.0, 2074.0, 2103.0], hist_ebitda=[171.0, 278.0, 270.0, 266.0],
        hist_capex=[40.0, 60.0, 65.0, 63.0], hist_nwc=[69.0, 104.0, 124.0, 121.0], hist_years=[2023, 2024, 2025, 2026],
        ebitda_margin=0.135, capex_pct=0.03, nwc_pct=0.06,
        beta=1.1, cost_of_debt=0.09,
        base_rev_growth=[0.12, 0.1025, 0.085, 0.0675, 0.05],
        demonstrated_3y_rev_cagr_pct=22.0,
        notes_extra="Demonstrated 3Y rev CAGR 22% (FY23 1151->FY26 2103cr) BUT revenue flat FY25->FY26 (emission-norm transition) so momentum << 22%. EBITDA normalized 13.5%. capex%/nwc% are estimates. Net cash 1120.8cr (~16% of mcap). beta 1.1 assumed.",
        sources=[
            "screener.in/company/AJAXENGG/ (price/mcap; financials gated)",
            "FY26 coverage: rev 2103cr, EBITDA 266cr, net cash 1120.8cr, NWC ~21 days (realtynmore, constructionworld)",
            "enriched/batch_1.json (rev_cagr_3y 22%, debt-free, promoter 80%); reused dcf_B.json base inputs",
        ],
    ),
]


def _project_and_value(spec, rev_growth, wacc):
    """Run one valuation given a rev_growth list and a fixed wacc. Returns
    value_per_share. Reproduces the per-company wiring (A native / B re-anchored)."""
    m = DCFModel(spec["company"])
    m.set_historical_financials(
        revenue=spec["hist_rev"], ebitda=spec["hist_ebitda"],
        capex=spec["hist_capex"], nwc=spec["hist_nwc"], years=spec["hist_years"],
    )
    m.set_assumptions(
        projection_years=N,
        revenue_growth=list(rev_growth),
        ebitda_margin=[spec["ebitda_margin"]] * N,
        tax_rate=TAX,
        capex_percent=[spec["capex_pct"]] * N,
        nwc_percent=[spec["nwc_pct"]] * N,
        terminal_growth=TERMINAL,
    )
    m.wacc_components = {"wacc": wacc}
    p = m.project_cash_flows()
    if spec["wiring"] == "B":
        # re-anchor prev_nwc to last actual historical NWC (fix year-1 dNWC artifact)
        prev_nwc = spec["hist_nwc"][-1]
        for i in range(N):
            rev = p["revenue"][i]
            dep = rev * spec["capex_pct"]
            nwc_level = rev * spec["nwc_pct"]
            dnwc = nwc_level - prev_nwc
            p["nwc_change"][i] = dnwc
            p["fcf"][i] = p["nopat"][i] + dep - p["capex"][i] - dnwc
            prev_nwc = nwc_level
        m.projections = p
    m.calculate_enterprise_value(terminal_method="growth")
    eq = m.calculate_equity_value(net_debt=spec["net_debt_cr"], shares_outstanding=spec["shares_out_cr"])
    return eq["value_per_share"]


def compute_wacc(spec):
    """WACC under the less-punitive ERP. debt weight per wiring."""
    m = DCFModel(spec["company"])
    m.set_assumptions(projection_years=N, tax_rate=TAX)  # for tax fallback
    if spec["wiring"] == "A":
        mcap = spec["shares_out_cr"] * spec["current_price"]
        de = max(spec["gross_debt_cr"], 0.0) / mcap if mcap > 0 else 0.0
    else:
        de = spec["debt_to_equity"]
    wacc = m.calculate_wacc(
        risk_free_rate=RFR, beta=spec["beta"], market_premium=ERP,
        cost_of_debt=spec["cost_of_debt"], debt_to_equity=de, tax_rate=TAX,
    )
    ke = RFR + spec["beta"] * ERP
    return wacc, ke, de


def reverse_solve(spec, wacc, lo=-0.10, hi=0.60, tol=0.005, iters=200):
    """Binary-search FLAT growth g so value_per_share == current_price (within tol).
    Returns (g, hit_bound_flag, note)."""
    px = spec["current_price"]
    v_lo = _project_and_value(spec, [lo] * N, wacc)
    v_hi = _project_and_value(spec, [hi] * N, wacc)
    # value is monotonically increasing in g
    note = ""
    hit = None
    if v_lo > px:
        # even g=-10% over-values vs price -> market pricing decline
        return lo, "low", f"At g={lo*100:.0f}% model FV/sh Rs{v_lo:.1f} still > price Rs{px:.0f}; market pricing DECLINE. Implied growth <= {lo*100:.0f}%."
    if v_hi < px:
        return hi, "high", f"At g={hi*100:.0f}% model FV/sh Rs{v_hi:.1f} still < price Rs{px:.0f}; implied growth >= {hi*100:.0f}% (solve hit upper bound)."
    a, b = lo, hi
    g = (a + b) / 2
    for _ in range(iters):
        g = (a + b) / 2
        v = _project_and_value(spec, [g] * N, wacc)
        if abs(v - px) / px <= tol:
            break
        if v < px:
            a = g
        else:
            b = g
    return g, hit, note


def classify(implied_pct, demonstrated_pct):
    """Return (verdict, score). Bands per instruction; judgment within band:
    cheaper / more achievable -> higher score."""
    dem = max(demonstrated_pct, 1e-6)
    ratio = implied_pct / dem
    heroic = (ratio > 1.5) or (implied_pct > 30.0)
    if heroic:
        verdict = "Heroic"
        # within 1.0-1.5: more extreme -> 1.0; milder -> 1.5
        if implied_pct > 45 or ratio > 3:
            score = 1.0
        elif implied_pct > 35 or ratio > 2:
            score = 1.25
        else:
            score = 1.5
    elif ratio <= 0.8:
        verdict = "Undemanding"
        # 4.5-5: cheaper (lower ratio) -> higher
        if ratio <= 0.4:
            score = 5.0
        elif ratio <= 0.6:
            score = 4.75
        else:
            score = 4.5
    elif ratio <= 1.1:
        verdict = "Reasonable"
        # 3.5-4: nearer 0.8x -> 4.0; nearer 1.1x -> 3.5
        if ratio <= 0.9:
            score = 4.0
        elif ratio <= 1.0:
            score = 3.75
        else:
            score = 3.5
    else:  # 1.1 < ratio <= 1.5
        verdict = "Demanding"
        # 2-2.5: nearer 1.1x -> 2.5; nearer 1.5x -> 2.0
        if ratio <= 1.25:
            score = 2.5
        elif ratio <= 1.4:
            score = 2.25
        else:
            score = 2.0
    return verdict, score, ratio


out = {"reverse": []}
print("=" * 110)
hdr = (f"{'Company':<42}{'Px':>7}{'Ke%':>7}{'WACC%':>7}{'Implied g%':>11}"
       f"{'Dem CAGR%':>10}{'Verdict':>13}{'Score':>7}{'FV(base)':>10}{'Upside%':>9}")
print(hdr)
print("-" * 110)

for spec in SPECS:
    wacc, ke, de = compute_wacc(spec)

    # STEP 1: forward fair value at the new rate, original base taper
    fv_base = _project_and_value(spec, spec["base_rev_growth"], wacc)
    upside = fv_base / spec["current_price"] - 1.0

    # STEP 2: reverse-DCF flat-g solve
    g, hit, note = reverse_solve(spec, wacc)
    implied_pct = g * 100.0

    # STEP 3: verdict + score
    verdict, score, ratio = classify(implied_pct, spec["demonstrated_3y_rev_cagr_pct"])

    notes = spec["notes_extra"]
    bound_note = ""
    if hit == "low":
        bound_note = " REVERSE SOLVE HIT LOWER BOUND (-10%): market pricing decline."
        verdict = "Undemanding"
        score = 5.0
    elif hit == "high":
        bound_note = " REVERSE SOLVE HIT UPPER BOUND (+60%)."
    if note:
        notes = note + " | " + notes
    notes = (f"Ke={ke*100:.2f}% (rf 6.9% + beta {spec['beta']} x ERP 5.5%); WACC={wacc*100:.2f}% "
             f"(debt wt {de:.3f}); terminal {TERMINAL*100:.1f}%. implied/demonstrated ratio={ratio:.2f}x."
             f"{bound_note} " + notes)

    print(f"{spec['company'][:40]:<42}{spec['current_price']:>7.0f}{ke*100:>7.2f}{wacc*100:>7.2f}"
          f"{implied_pct:>11.1f}{spec['demonstrated_3y_rev_cagr_pct']:>10.1f}{verdict:>13}{score:>7.2f}"
          f"{fv_base:>10.1f}{upside*100:>8.1f}%")

    out["reverse"].append({
        "company": spec["company"],
        "current_price": round(spec["current_price"], 2),
        "discount_rate_ke": round(ke, 4),
        "wacc": round(wacc, 4),
        "implied_rev_growth_pct": round(implied_pct, 1),
        "demonstrated_3y_rev_cagr_pct": round(spec["demonstrated_3y_rev_cagr_pct"], 1),
        "verdict": verdict,
        "valuation_score_1to5": round(score, 2),
        "fair_value_12pct_base": round(fv_base, 1),
        "upside_12pct_pct": round(upside * 100, 1),
        "notes": notes,
        "sources": spec["sources"],
    })

print("=" * 110)

with open("/Users/Dhiraj/dev/invest/extracted/valuation/reverse_A.json", "w") as f:
    json.dump(out, f, indent=2, ensure_ascii=False)
print("WROTE /Users/Dhiraj/dev/invest/extracted/valuation/reverse_A.json")
