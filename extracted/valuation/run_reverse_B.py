#!/usr/bin/env python3
"""
REVERSE-DCF "market-implied growth" + expectations verdict for 5 Indian stocks
(B-group): Sharda Cropchem, Inventurus Knowledge Solutions (IKS Health),
Tinna Rubber and Infrastructure Ltd, ECOS (India) Mobility & Hospitality,
Hindustan Copper.

Methodology is identical to run_reverse_A.py (same skill model DCFModel,
Rs crore / crore shares -> Rs/share):

    Ke   = 0.069 + beta*0.055              (risk-free 6.9%, ERP 5.5%)
    WACC = model.calculate_wacc(rf=0.069, beta, market_premium=0.055,
                                cost_of_debt, debt_to_equity, tax_rate=0.25)
    Terminal growth = 0.045 for ALL forward/reverse calcs.

All five use the "B" wiring: re-anchor prev_nwc to the last actual historical
NWC level so the model's year-1 dNWC artifact (it seeds prev_nwc = base_rev*0.10)
is removed. debt_to_equity passed explicitly per company.

STEP 1: forward fair value at this Ke/WACC rate, SAME base assumptions
        (margins/capex/nwc + base rev_growth taper)  -> fair_value_12pct_base.
        (Field name "12pct" kept per requested schema; true rate printed per co.)
STEP 2: REVERSE-DCF -> hold margin/capex/nwc/terminal fixed, treat revenue_growth
        as a FLAT g for all 5 years, binary-search g in [-0.10, 0.60] until
        equity value/share == current_price (tol 0.5%). g = implied_rev_growth_pct.
        If a bound is hit, report clamped value and note it.
STEP 3: verdict vs demonstrated_3y_rev_cagr_pct + valuation_score_1to5.
        ratio<=0.8 Undemanding(4.5-5); 0.8-1.1 Reasonable(3.5-4);
        1.1-1.5 Demanding(2-2.5); >1.5x OR implied>30% sustained Heroic(1-1.5).

Inputs for the first four reused from extracted/valuation/dcf_{B,IKS,TINNARUBR,
ECOSMOBLTY}.json (current_price, shares_out_cr, net_debt_cr, ebitda_margin,
capex_pct, nwc_pct, beta, base rev_growth). Historical revenue/EBITDA base from
screener.in consolidated pages. Hindustan Copper gathered fresh from screener.in.
"""
import sys, json
sys.path.insert(0, "/Users/Dhiraj/.claude/skills/creating-financial-models")
from dcf_model import DCFModel

RFR = 0.069
ERP = 0.055
TAX = 0.25
TERMINAL = 0.045
N = 5


def _nwc_series(hist_rev, nwc_pct):
    """Internally-consistent NWC levels = revenue * nwc_pct (only the last value
    is used by the re-anchor loop; earlier values are informational)."""
    return [round(r * nwc_pct, 1) for r in hist_rev]


SPECS = [
    dict(
        company="Sharda Cropchem",
        current_price=893.0, shares_out_cr=9.02, net_debt_cr=-702.0, debt_to_equity=0.0,
        # screener consolidated FY21-26 sales / operating profit (Rs cr)
        hist_rev=[2396, 3580, 4045, 3163, 4320, 5268],
        hist_ebitda=[450, 696, 659, 303, 615, 1076],
        hist_capex=[120, 200, 112, 393, 496, 513],          # capex ~ investing CF (registration intangibles)
        hist_nwc=None,                                        # filled below from nwc_pct
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.18, capex_pct=0.10, nwc_pct=0.35,
        beta=1.1, cost_of_debt=0.09,
        base_rev_growth=[0.10, 0.0875, 0.075, 0.0625, 0.05],
        demonstrated_3y_rev_cagr_pct=9.0,
        cyclical_lowconf=False,
        notes_extra=("Demonstrated 3Y rev CAGR ~9% (FY23 4045->FY26 5268cr; FY24 was a trough, "
                     "FY26 a cyclical PEAK PAT +124%/OPM 20%). Margin normalized 18% (vs 20% peak); "
                     "WC-HEAVY (debtor ~166d + inventory ~121d => nwc% 35%) and registration-capex ~10% "
                     "BOTH depress modelled FCF, so this model UNDER-converts FCF and the reverse-implied "
                     "growth is biased HIGH (verdict likely overstated as more demanding than reality). "
                     "FV peaks ~Rs461 even at g=-10% and stays <Rs530 under generous margin/NWC tweaks, so the "
                     "'unreachable' is a WC-mechanics artifact - BUT the forward base FV (Rs413, -54%) is far "
                     "below price regardless, so the EXPENSIVE direction is robust even if 'Heroic' overstates degree. "
                     "Net cash 702cr (full liquid; screener 'investments' alone 361cr). beta 1.1 ASSUMED. "
                     "Inherently cyclical to global agrochemical pricing."),
        sources=[
            "screener.in/company/SHARDACROP/consolidated/ (FY21-26 sales 2396/3580/4045/3163/4320/5268, OP, borrowings 0, investments 361cr, debtor 166d/inv 121d)",
            "extracted/enriched/batch_2.json (price 893, mcap 8054cr, rev_cagr_3y 9%, PAT +124%, net cash ~702cr, zero pledge)",
            "reused extracted/valuation/dcf_B.json base inputs (margin 18%, capex 10%, nwc 35%, beta 1.1)",
        ],
    ),
    dict(
        company="Inventurus Knowledge Solutions (IKS Health)",
        current_price=1659.0, shares_out_cr=17.17, net_debt_cr=742.0, debt_to_equity=0.48,
        hist_rev=[764, 1031, 1818, 2664, 3194],
        hist_ebitda=[298, 392, 521, 771, 1082],
        hist_capex=[20, 25, 33, 42, 61],                     # asset-light; investing CF distorted by FY24 acq
        hist_nwc=None,
        hist_years=[2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.34, capex_pct=0.03, nwc_pct=0.05,
        beta=1.1, cost_of_debt=0.09,
        base_rev_growth=[0.28, 0.24, 0.18, 0.13, 0.09],
        demonstrated_3y_rev_cagr_pct=20.0,
        cyclical_lowconf=False,
        notes_extra=("Reported trailing 3Y rev CAGR is ~46% (FY23 1031->FY26 3194cr) but INFLATED by the "
                     "FY24 acquisition; ORGANIC growth ~20% (FY26 +19.9%), used here as the demonstrated "
                     "figure (MSTC/forward-base precedent) to avoid an artificially undemanding verdict. "
                     "Asset-light IT/RCM, high ROCE ~37%: this DCFModel forces depreciation=capex and cannot "
                     "credit the high-ROCE/low-reinvestment FCF profile, so it UNDER-converts FCF and the "
                     "reverse-implied growth is biased HIGH (verdict likely overstated). Net debt ~742cr "
                     "(borrowings 766 - investments ~24/114 ambiguity). beta 1.1 ASSUMED. USD-heavy US/Canada/"
                     "Australia payer revenue = FX & client-concentration risk; PE ~39."),
        sources=[
            "screener.in/company/IKS/consolidated/ (FY22-26 sales 764/1031/1818/2664/3194, OP, borrowings 766cr, investments 361cr)",
            "extracted/enriched/batch_4.json (price 1659, mcap 28481cr, rev_cagr_3y 46% reported, FY26 organic +19.9%, D/E 0.48)",
            "reused extracted/valuation/dcf_IKS.json base inputs (margin 34%, capex 3%, nwc 5%, beta 1.1, growth taper 28->9%)",
        ],
    ),
    dict(
        company="Tinna Rubber and Infrastructure Ltd",
        current_price=870.0, shares_out_cr=1.8, net_debt_cr=95.0, debt_to_equity=0.42,
        hist_rev=[130, 229, 295, 363, 505, 546],
        hist_ebitda=[17, 37, 37, 63, 77, 93],
        hist_capex=[10, 12, 15, 70, 68, 103],                # FY24-26 EXPANSION-elevated capex
        hist_nwc=None,
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.17, capex_pct=0.07, nwc_pct=0.17,
        beta=1.0, cost_of_debt=0.09,
        base_rev_growth=[0.18, 0.15, 0.12, 0.09, 0.07],
        demonstrated_3y_rev_cagr_pct=23.0,
        cyclical_lowconf=False,
        notes_extra=("Demonstrated 3Y rev CAGR ~23% (FY23 295->FY26 546cr; FY26 decelerated to +8%). "
                     "Micro-cap tyre-recycler. CAPEX NOTE: reported capex is EXPANSION-elevated (FY26 ~19%, "
                     "FY25 ~13.5% of rev); projection uses STEADY-STATE/maintenance 7% (~ true D&A on Rs249cr "
                     "net block) because the model forces depreciation=capex and peak-capex collapses EBIT to "
                     "a non-sensical negative EV. This high-capex/high-NWC name is exactly where the model "
                     "UNDER-converts FCF: reverse-implied growth is biased HIGH and the verdict is likely "
                     "OVERSTATED (more demanding than reality); if elevated capex persists, real FCF/FV are "
                     "materially lower. NWC 17% from CCC ~64d. Net debt ~95cr. Shares 1.8cr (NOT 18cr). beta 1.0 ASSUMED."),
        sources=[
            "screener.in/company/TINNARUBR/consolidated/ (FY21-26 sales 130/229/295/363/505/546, OP, borrowings 129cr, investments 34cr, net block 249cr, capex FY24-26 70/68/103, CCC 64d)",
            "extracted/enriched/batch_7_topup.json (price 870.35, mcap 1615cr, PB 5.37, D/E 0.42, FY26 rev +8%, 5Y CAGR 33%)",
            "reused extracted/valuation/dcf_TINNARUBR.json base inputs (margin 17%, capex 7% steady-state, nwc 17%, beta 1.0)",
        ],
    ),
    dict(
        company="ECOS (India) Mobility & Hospitality",
        current_price=126.0, shares_out_cr=5.98, net_debt_cr=-95.0, debt_to_equity=0.03,
        hist_rev=[143, 411, 527, 616, 781],
        hist_ebitda=[15, 66, 88, 89, 93],
        hist_capex=[5, 20, 26, 30, 40],                      # asset-light (90%+ vendor-owned fleet)
        hist_nwc=None,
        hist_years=[2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.12, capex_pct=0.05, nwc_pct=0.13,
        beta=1.0, cost_of_debt=0.09,
        base_rev_growth=[0.22, 0.18, 0.14, 0.10, 0.07],
        demonstrated_3y_rev_cagr_pct=24.0,
        cyclical_lowconf=False,
        notes_extra=("Demonstrated 3Y rev CAGR ~24% (FY23 411->FY26 781cr; FY22 143cr was a COVID-depressed "
                     "base so FY22-anchored CAGR ~53% overstates). Asset-light corporate car-rental/ETS "
                     "(90%+ vendor-owned fleet), low capex ~5%. THE 'UNREACHABLE/HEROIC' TAG IS A MARGIN "
                     "ARTIFACT, NOT A GROWTH STORY: at the current depressed 12% EBITDA margin the model FV "
                     "peaks at only ~Rs122 just below the Rs126 price; but at a recovery to the FY25 14% "
                     "margin the implied growth COLLAPSES to ~5% (FV peak jumps to ~Rs251), i.e. ECOS would be "
                     "UNDEMANDING. MARGIN COMPRESSION (12% FY26 vs 14% FY25, PAT flat/down YoY despite +24% "
                     "revenue) is therefore the whole debate. Net CASH ~95cr. NWC 13% from debtor ~48d. beta 1.0 ASSUMED."),
        sources=[
            "screener.in/company/ECOSMOBLTY/ (FY22-26 sales 143/411/527/616/781, OP, borrowings 8cr, investments 103cr, debtor 48d)",
            "extracted/enriched/batch_6.json (price 126, mcap 753cr, ROCE 30.7%, FY26 rev +23.58%, PAT -1.7% YoY, margin-compression flag)",
            "reused extracted/valuation/dcf_ECOSMOBLTY.json base inputs (margin 12%, capex 5%, nwc 13%, beta 1.0)",
        ],
    ),
    dict(
        company="Hindustan Copper",
        current_price=526.0, shares_out_cr=96.8, net_debt_cr=86.0, debt_to_equity=0.03,
        # screener consolidated FY21-26 sales / operating profit (Rs cr)
        hist_rev=[1787, 1822, 1677, 1717, 2071, 3078],
        hist_ebitda=[411, 512, 492, 547, 738, 1462],
        hist_capex=[300, 350, 400, 525, 402, 434],           # ~ investing CF (mine development capex)
        hist_nwc=None,
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # base margin NORMALIZED below peak: FY24 32%/FY25 36%/FY26 48% peak -> through-cycle ~30%
        ebitda_margin=0.30, capex_pct=0.12, nwc_pct=0.10,
        beta=1.62, cost_of_debt=0.09,
        base_rev_growth=[0.10, 0.085, 0.07, 0.06, 0.05],
        demonstrated_3y_rev_cagr_pct=22.0,
        cyclical_lowconf=True,
        notes_extra=("CYCLICAL COMMODITY MINER - LOW CONFIDENCE / verdict UNRELIABLE. FY26 OPM 48% (vs FY24 32%, "
                     "FY25 36%) is a clear COPPER-PRICE-DRIVEN PEAK; reverse-DCF anchored on possibly-peak "
                     "earnings overstates sustainable economics. Base margin NORMALIZED to 30% (through-cycle). "
                     "The price is UNREACHABLE even at the FY26 SPOT 48% margin (model FV peaks ~Rs464 < Rs526 "
                     "price) and far below at 30% (peak ~Rs194), so the >=60% 'implied growth' is NOT a literal "
                     "market revenue expectation - it reflects (a) the model's heavy mine-development capex drag "
                     "(~12% of rev, depreciation==capex) and (b) the cyclicality of margins. Demonstrated 3Y rev "
                     "CAGR ~22% (FY23 1677->FY26 3078cr) is itself price/volume boosted. FY26 working capital "
                     "turned negative (advances) - nwc% held modest 10%. Net debt ~86cr (borrowings 111 - "
                     "investments 25) tiny vs ~50,900cr mcap. beta 1.62 (high, cyclical PSU). Govt majority-owned. "
                     "Treat verdict as INDICATIVE ONLY - copper-price dependent."),
        sources=[
            "screener.in/company/HINDCOPPER/consolidated/ (FY21-26 sales 1787/1822/1677/1717/2071/3078, OP 411..1462, OPM 23->48%, borrowings 111cr, investments 25cr, ROCE 42%, 3Y sales CAGR 22%, investing CF FY24-26 -525/-402/-434, price 526, equity 484cr @Rs5 => 96.8cr sh, mcap ~50,900cr)",
            "WebSearch / Simply Wall St (beta 1.62; FY26 revenue +52%, net income +98%)",
            "Fresh gather (no prior dcf_*.json existed for HINDCOPPER)",
        ],
    ),
]

# fill NWC series from nwc_pct
for s in SPECS:
    if s["hist_nwc"] is None:
        s["hist_nwc"] = _nwc_series(s["hist_rev"], s["nwc_pct"])


def _project_and_value(spec, rev_growth, wacc):
    """One valuation -> value_per_share. 'B' wiring: re-anchor prev_nwc to last
    actual historical NWC level (removes the model's year-1 dNWC artifact)."""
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
    m = DCFModel(spec["company"])
    m.set_assumptions(projection_years=N, tax_rate=TAX)
    wacc = m.calculate_wacc(
        risk_free_rate=RFR, beta=spec["beta"], market_premium=ERP,
        cost_of_debt=spec["cost_of_debt"], debt_to_equity=spec["debt_to_equity"], tax_rate=TAX,
    )
    ke = RFR + spec["beta"] * ERP
    return wacc, ke, spec["debt_to_equity"]


def reverse_solve(spec, wacc, lo=-0.10, hi=0.60, tol=0.005, iters=200):
    """Solve FLAT growth g so value_per_share == current_price.

    IMPORTANT: with this model's mechanics (depreciation==capex, and NWC held at a
    fixed % of a revenue base compounding at a flat g), FCF -- and therefore equity
    value -- is NOT monotonic in g for capex/NWC-heavy names: each extra year of
    growth demands a dNWC + capex outlay that can exceed incremental NOPAT, and the
    Gordon terminal value capitalises the (NWC-depressed) year-5 FCF. The value-vs-g
    curve is hump-shaped (Sharda even peaks at g=-10% and only declines). A plain
    binary search assuming monotonicity is therefore invalid.

    Strategy: scan g on a fine grid to locate the peak. Then
      * if price <= peak: bisect on the RISING (left) branch for the lowest g that
        equals price -- this is the economically meaningful market-implied growth.
      * if price  > peak: the price is UNREACHABLE at any flat g under these fixed
        margins/capex/NWC -- the model's FCF under-conversion dominates. Return the
        grid-g nearest the peak, flagged 'unreachable', with a clear note.
    Returns (g, flag, note).  flag in {None,'low','high','unreachable'}.
    """
    px = spec["current_price"]
    # fine grid
    grid = [lo + i * (hi - lo) / 200.0 for i in range(201)]
    vals = [(g, _project_and_value(spec, [g] * N, wacc)) for g in grid]
    g_peak, v_peak = max(vals, key=lambda t: t[1])

    # Unreachable: price strictly above the achievable maximum FV
    if px > v_peak * (1 + tol):
        return g_peak, "unreachable", (
            f"PRICE UNREACHABLE at any flat g in [{lo*100:.0f}%,{hi*100:.0f}%]: model FV/sh peaks at "
            f"Rs{v_peak:.0f} (at g={g_peak*100:.0f}%) vs price Rs{px:.0f}. Because this model under-converts "
            f"FCF for high-capex/high-NWC names (every extra growth year adds dNWC+capex faster than NOPAT, "
            f"and terminal value capitalises the NWC-depressed year-5 FCF), HIGHER growth LOWERS modelled "
            f"value here -- so no flat growth rate reproduces the market price; the gap is a MODEL ARTIFACT, "
            f"not a clean expectations read.")

    # Reachable: bisect the rising (left) branch [lo, g_peak] for FV==price.
    a, b = lo, g_peak
    va = _project_and_value(spec, [a] * N, wacc)
    if va > px:
        # even g=lo over-values on the rising branch -> market pricing decline
        return lo, "low", (f"At g={lo*100:.0f}% model FV/sh Rs{va:.1f} already > price Rs{px:.0f}; "
                           f"market pricing DECLINE. Implied growth <= {lo*100:.0f}% (clamped).")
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
    flag = None
    note = ""
    # If the peak itself is only marginally above price, the rising-branch root sits
    # very close to the peak growth -> note the fragility.
    if v_peak <= px * (1 + 0.03):
        note = (f"Price sits NEAR the model's max achievable FV (peak Rs{v_peak:.0f} at g={g_peak*100:.0f}%); "
                f"implied growth ~{g*100:.0f}% is close to the hump, i.e. the model can only just justify the "
                f"price and only at high growth -- treat as a demanding/fragile read.")
    return g, flag, note


def classify(implied_pct, demonstrated_pct):
    dem = max(demonstrated_pct, 1e-6)
    ratio = implied_pct / dem
    heroic = (ratio > 1.5) or (implied_pct > 30.0)
    if heroic:
        verdict = "Heroic"
        if implied_pct > 45 or ratio > 3:
            score = 1.0
        elif implied_pct > 35 or ratio > 2:
            score = 1.25
        else:
            score = 1.5
    elif ratio <= 0.8:
        verdict = "Undemanding"
        if ratio <= 0.4:
            score = 5.0
        elif ratio <= 0.6:
            score = 4.75
        else:
            score = 4.5
    elif ratio <= 1.1:
        verdict = "Reasonable"
        if ratio <= 0.9:
            score = 4.0
        elif ratio <= 1.0:
            score = 3.75
        else:
            score = 3.5
    else:  # 1.1 < ratio <= 1.5
        verdict = "Demanding"
        if ratio <= 1.25:
            score = 2.5
        elif ratio <= 1.4:
            score = 2.25
        else:
            score = 2.0
    return verdict, score, ratio


out = {"reverse": []}
print("=" * 116)
hdr = (f"{'Company':<46}{'Px':>7}{'Ke%':>7}{'WACC%':>7}{'Implied g%':>11}"
       f"{'Dem CAGR%':>10}{'Verdict':>13}{'Score':>7}{'FV(base)':>10}{'Upside%':>9}")
print(hdr)
print("-" * 116)

for spec in SPECS:
    wacc, ke, de = compute_wacc(spec)

    fv_base = _project_and_value(spec, spec["base_rev_growth"], wacc)
    upside = fv_base / spec["current_price"] - 1.0

    g, hit, bnote = reverse_solve(spec, wacc)

    bound_note = ""
    if hit == "unreachable":
        # No flat g reproduces the price (FV peaks below price). Report implied
        # growth as the upper bound (>=60%) semantically; verdict is the most
        # extreme Heroic since the price exceeds anything the (conservative) model
        # can justify. ratio computed vs demonstrated for context only.
        implied_pct = 60.0
        bound_note = " REVERSE SOLVE: PRICE UNREACHABLE (FV peaks below price); implied growth reported as >=60% (clamped)."
        ratio = implied_pct / max(spec["demonstrated_3y_rev_cagr_pct"], 1e-6)
        verdict = "Heroic"
        score = 1.0
    elif hit == "low":
        implied_pct = g * 100.0
        bound_note = " REVERSE SOLVE CLAMPED AT LOWER BOUND (-10%): market pricing decline."
        verdict, score, ratio = "Undemanding", 5.0, implied_pct / max(spec["demonstrated_3y_rev_cagr_pct"], 1e-6)
    elif hit == "high":
        implied_pct = g * 100.0
        bound_note = " REVERSE SOLVE CLAMPED AT UPPER BOUND (+60%)."
        verdict, score, ratio = classify(implied_pct, spec["demonstrated_3y_rev_cagr_pct"])
    else:
        implied_pct = g * 100.0
        verdict, score, ratio = classify(implied_pct, spec["demonstrated_3y_rev_cagr_pct"])

    conf = "LOW-CONFIDENCE (cyclical commodity miner): " if spec.get("cyclical_lowconf") else ""
    notes = (f"{conf}Ke={ke*100:.2f}% (rf 6.9% + beta {spec['beta']} x ERP 5.5%); WACC={wacc*100:.2f}% "
             f"(D/E {de:.2f}); terminal {TERMINAL*100:.1f}%. implied/demonstrated ratio={ratio:.2f}x."
             f"{bound_note} ")
    if bnote:
        notes += bnote + " "
    notes += spec["notes_extra"] + " Illustrative only."

    print(f"{spec['company'][:44]:<46}{spec['current_price']:>7.0f}{ke*100:>7.2f}{wacc*100:>7.2f}"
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

print("=" * 116)

with open("/Users/Dhiraj/dev/invest/extracted/valuation/reverse_B.json", "w") as f:
    json.dump(out, f, indent=2, ensure_ascii=False)
print("WROTE /Users/Dhiraj/dev/invest/extracted/valuation/reverse_B.json")
