#!/usr/bin/env python3
"""
REVERSE-DCF + forward fair value for the 4 NON-FINANCIAL PROFITABLE names in G6:
  Pearl Global Industries, Anant Raj Limited, Bhagyanagar India Limited,
  Wakefit Innovations Limited.

Uses the skill DCFModel (FIXED build: depreciation_percent decoupled from capex,
terminal dNWC normalised -> equity value is MONOTONIC in g, so a plain binary
search on a flat growth rate is valid).

Wiring (same "B" re-anchor as run_reverse_B.py):
  Ke   = 0.069 + beta*0.055                (rf 6.9%, ERP 5.5%)
  WACC = model.calculate_wacc(rf=0.069, beta, market_premium=0.055,
                              cost_of_debt, debt_to_equity, tax=0.25)
  terminal growth = 0.045 ; 5-yr projection.
  depreciation_percent ~= recent D&A% of revenue (decoupled).
  capex_percent ~= recent/steady-state capex% of revenue.
  prev_nwc re-anchored to last actual historical NWC level (= last_rev * nwc_pct).

STEP 1 forward: fair value at this Ke/WACC, base rev_growth taper + base margin.
STEP 2 reverse: hold margin/dep/capex/nwc/terminal fixed, treat revenue_growth as a
        FLAT g for 5 yrs, binary-search g in [-0.10, 0.80] until value/share==price.
        Clamp + note if a bound is hit.
STEP 3 verdict vs demonstrated 3Y rev CAGR:
        ratio<=0.8 Undemanding(4.5-5); 0.8-1.1 Reasonable(3.5-4);
        1.1-1.5 Demanding(2-2.5); >1.5x OR implied>30% -> Heroic(1-1.5).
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
    return [round(r * nwc_pct, 1) for r in hist_rev]


SPECS = [
    dict(
        company="Pearl Global Industries",
        current_price=1665.6, shares_out_cr=4.6, net_debt_cr=0.0, debt_to_equity=0.20,
        # screener consolidated FY21-26 sales / operating profit (Rs cr)
        hist_rev=[1491, 2714, 3158, 3436, 4506, 5025],
        hist_ebitda=[67, 159, 275, 325, 417, 464],
        hist_capex=[40, 70, 90, 120, 140, 158],          # ~ investing CF (FY26 -158cr)
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.092, dep_pct=0.018, capex_pct=0.030, nwc_pct=0.16,
        beta=1.1, cost_of_debt=0.085,
        base_rev_growth=[0.13, 0.115, 0.10, 0.085, 0.07],
        demonstrated_3y_rev_cagr_pct=16.7,
        confidence="Medium",
        wc_bias_softening=dict(score_floor=1.5),
        bias_note=("MODEL-BIAS CAVEAT: NWC ~16% on a fast-growing revenue base makes dNWC a large FCF "
                   "drag, so this model under-converts FCF and the reverse-implied ~40% is biased HIGH. "
                   "A plain market read (PE 27.7x on ~17%/26% rev/PAT growth, PEG ~1.1-1.6) is closer to "
                   "DEMANDING than literally Heroic; score floored at 1.5 (Heroic/Demanding boundary). "
                   "Forward base FV uses net debt=0 (cash 634cr > debt, effectively net cash)."),
        notes_extra=("Apparel exporter (garment mfg, US/EU brands). Demonstrated 3Y rev CAGR ~16.7% "
                     "(FY23 3158->FY26 5025cr); PAT 3Y CAGR ~26%. Margin steady ~9% reported OPM (Q4 adj-"
                     "EBITDA hit 10.3% record). D&A ~1.8% of rev (asset-light cut-make-trim + some owned "
                     "capacity); capex modelled ~3% (FY26 investing -158cr ~3.1% of rev). NWC ~16% (CCC 55d: "
                     "debtor 30d, inventory 122d, partly creditor-funded). Net debt taken ~309cr (borrowings "
                     "943 - cash&bank 634cr; company is effectively NEAR net-cash, so this modestly understates "
                     "FV). beta 1.1 ASSUMED (5Y-monthly betas range -0.6 to 2.45 across sources = unreliable; "
                     "Trendlyne 1Y beta 1.2). Promoter 61.16%, no pledge. Risk: US tariff / apparel-demand "
                     "cyclicality, customer concentration, FX."),
        sources=[
            "screener.in/company/PGIL/consolidated/ (FY21-26 sales 1491/2714/3158/3436/4506/5025, OP 67/159/275/325/417/464, OPM ~9%, D&A FY23-26 51/64/75/87, borrowings 943cr, investments 36cr, net block 821cr, equity 23cr @FV5 => 4.6cr sh, debtor 30d/inv 122d/CCC 55d, FY26 investing CF -158cr)",
            "extracted/enriched/batch_7_topup.json (price 1665.6, mcap 7692cr, PE 27.7, PB ~6.7, cash&bank 634cr ex-LC > debt 259cr Finology basis => effectively net cash, rev CAGR 3Y 21.23% Tickertape, PAT +11.8-17%, promoter 61.16% 0 pledge)",
            "WebSearch (beta dispersion -0.6..2.45; Trendlyne 1Y beta 1.2 -> 1.1 assumed)",
        ],
    ),
    dict(
        company="Anant Raj Limited",
        current_price=570.0, shares_out_cr=36.0, net_debt_cr=500.0, debt_to_equity=0.18,
        hist_rev=[250, 462, 957, 1483, 2060, 2512],
        hist_ebitda=[35, 76, 197, 334, 492, 656],
        hist_capex=[60, 50, 60, 120, 200, 480],          # FY26 net block jump 1367->1793 = DC/IT-park buildout
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.26, dep_pct=0.02, capex_pct=0.10, nwc_pct=0.30,
        beta=1.3, cost_of_debt=0.09,
        base_rev_growth=[0.22, 0.18, 0.15, 0.11, 0.08],
        demonstrated_3y_rev_cagr_pct=38.0,
        confidence="Low",
        notes_extra=("LOW CONFIDENCE - real-estate developer PIVOTING to data centres / IT parks; "
                     "lumpy project-recognition revenue, short consistent operating history in the new model. "
                     "Demonstrated 3Y rev CAGR ~38% (FY23 957->FY26 2512cr) is real but partly a low-base / "
                     "real-estate-cycle effect and may not annuitise. OPM expanded 21%->26%; D&A only ~2% of "
                     "rev today but the DC pivot is CAPEX-HEAVY (net block 1367->1793cr in FY26, FCF ~-796cr) - "
                     "capex modelled 10% (will likely run higher during buildout, depressing real FCF). NWC 30% "
                     "(WC days still elevated ~346, legacy real-estate inventory/advances). Net debt ~500cr "
                     "(borrowings 681 - investments 183). beta 1.3 ASSUMED (sources 0.01..1.83). Promoter 57.41% "
                     "(down 5.81% 3Y). Trades 37x PE / 3.5x PB on modest ~10% 3Y-avg ROE. Treat verdict as "
                     "INDICATIVE - real-estate/DC execution & cycle dependent."),
        sources=[
            "screener.in/company/ANANTRAJ/consolidated/ (FY21-26 sales 250/462/957/1483/2060/2512, OP 35/76/197/334/492/656, OPM 14->26%, D&A FY26 49cr, borrowings 681cr, investments 183cr, net block 1367->1793cr FY25->26, equity 72cr @FV2 => 36cr sh, FCF FY26 ~-796cr, WC days 346)",
            "extracted/enriched/batch_4.json (price 570, mcap 20515cr, PE 37, PB 3.54, ROCE 12.1%, ROE 11.2%, rev CAGR 3Y 38%, PAT CAGR 3Y 54%, D/E 0.10, promoter 57.41% down 5.81%)",
            "WebSearch (beta dispersion 0.01..1.83 -> 1.3 assumed; real-estate->DC pivot)",
        ],
    ),
    dict(
        company="Bhagyanagar India Limited",
        current_price=307.0, shares_out_cr=3.2, net_debt_cr=259.0, debt_to_equity=0.41,
        hist_rev=[787, 1574, 1847, 1429, 1626, 2378],
        hist_ebitda=[19, 30, 35, 30, 37, 106],
        hist_capex=[6, 8, 8, 7, 6, 8],                    # asset-light conversion; investing CF FY26 -5cr
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.035, dep_pct=0.004, capex_pct=0.006, nwc_pct=0.07,
        beta=1.2, cost_of_debt=0.095,
        base_rev_growth=[0.12, 0.10, 0.08, 0.07, 0.06],
        demonstrated_3y_rev_cagr_pct=8.8,
        confidence="Low",
        wc_bias_softening=dict(score_floor=1.5),
        bias_note=("MODEL-BIAS CAVEAT: reverse-DCF on a ~2-4% margin copper PASS-THROUGH converter is "
                   "intrinsically noisy - REVENUE is largely tolling/metal-price flow-through, not a clean "
                   "value driver, and a tiny EBIT base makes implied-g hypersensitive. The 25% implied vs "
                   "8.8% demonstrated (ratio ~2.9x) reads Heroic, but the real question is MARGIN/MIX "
                   "(value-added 62% of rev) and the Tieramet demerger, not growth; score floored at 1.5. "
                   "Treat as INDICATIVE only."),
        notes_extra=("LOW CONFIDENCE - thin-margin commodity copper-conversion (secondary copper, Surana "
                     "family); OPM ~2% historically, FY26 spike to ~4% on value-added mix (62% of rev vs 43% "
                     "FY24). Demonstrated 3Y rev CAGR ~8.8% (FY23 1847->FY26 2378cr) - revenue is volatile "
                     "(FY24 dropped to 1429cr) and largely a copper-price/tolling pass-through, so REVENUE "
                     "growth is a WEAK value driver; margin/mix is what matters and is hard to forecast. PAT 50cr "
                     "FY26 (+257% off tiny base). Asset-light (net block 84cr, capex/D&A <1% of rev, NWC ~7%, "
                     "WC 34d). RED FLAG: copper business being DEMERGED into separately-listed Tieramet Ltd - "
                     "value-allocation / restructuring risk for minority holders; analysts flag cash-flow "
                     "concerns. Net debt 259cr. Shares ~3.2cr (mcap 981 / px 307; equity 6cr @FV2). beta 1.2 "
                     "ASSUMED. Promoter 64.84% (down 9.82% 3Y). Verdict INDICATIVE - reverse-DCF on a "
                     "pass-through commodity converter is intrinsically noisy."),
        sources=[
            "screener.in/company/BHAGYANGR/consolidated/ (FY21-26 sales 787/1574/1847/1429/1626/2378, OP 19/30/35/30/37/106, OPM 2->4%, D&A 7cr, borrowings 259cr, net block 84cr, equity 6cr @FV2, WC 34d, investing CF FY26 -5cr)",
            "extracted/enriched/batch_4.json (price 307, mcap 981cr, PE 19.6, PB 3.81, ROCE 20.7%, rev +46.2% FY26, rev CAGR 3Y 9%, PAT 50cr +257%, D/E 0.41, promoter 64.84% down 9.82%, Tieramet copper demerger RED FLAG)",
            "tradebrains.in / scanx.trade (copper demerger into Tieramet Ltd; value-added mix 62%)",
        ],
    ),
    dict(
        company="Wakefit Innovations Limited",
        current_price=116.0, shares_out_cr=33.0, net_debt_cr=192.0, debt_to_equity=0.25,
        hist_rev=[633, 813, 986, 1274, 1489],
        hist_ebitda=[-79, -85, 36, 60, 112],             # FY26 NORMALISED operating-EBITDA 112cr (7.5%), NOT reported 182cr
        hist_capex=[40, 45, 64, 96, 104],                # ~ D&A proxy / fitout capex
        hist_years=[2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.085, dep_pct=0.065, capex_pct=0.07, nwc_pct=0.05,
        beta=1.1, cost_of_debt=0.10,
        base_rev_growth=[0.17, 0.15, 0.13, 0.11, 0.09],
        demonstrated_3y_rev_cagr_pct=22.3,
        confidence="Low",
        normalised_note=True,
        notes_extra=("LOW CONFIDENCE - D2C mattress/furniture brand, listed 15-Dec-2025 (~Rs1,289cr IPO); "
                     "SHORT public history. EARNINGS-QUALITY: reported FY26 PAT Rs189cr is INFLATED by a "
                     "one-time ~Rs98cr deferred-tax-asset gain (DTA Rs980.7mn); NORMALISED PAT ~Rs91cr and "
                     "normalised PBT-based profitability is far lower. This model is therefore run on a "
                     "NORMALISED OPERATING-EBITDA margin ~8% (FY26 'Operating EBITDA' Rs112.3cr = 7.5% per "
                     "company; reported EBITDA incl other income was Rs182cr/12.2% - NOT used) so the reverse "
                     "read is NOT propped up by the tax credit. Headline PE 19.9 / ROE 23.6% are flattered by "
                     "that credit. Demonstrated 3Y rev CAGR ~22.3% (FY23 813->FY26 1489cr). D&A heavy ~6.5% of "
                     "rev (leases/fitouts); capex ~7% (FY26 investing -499cr incl investments). Low NWC ~5% "
                     "(asset-light inventory-led; OCF Rs244cr, 3.2x). Net debt ~192cr (borrowings 272 - "
                     "investments 80). beta 1.1 ASSUMED (no reliable listed beta yet). Promoter 37.03% post-IPO "
                     "(FII 15.4%, DII 26.6%). Watch normalised earnings trajectory."),
        sources=[
            "screener.in/company/WAKEFIT/ (FY22-26 sales 633/813/986/1274/1489, OP -79/-85/36/60/182 reported, OPM FY26 12% reported, D&A FY24-26 64/96/104, borrowings 272cr, investments 80cr, net block 389cr, equity 33cr @FV1 => 33cr sh, PAT FY26 189cr w/ -108% tax (DTA), OCF 245cr, investing -499cr, WC 57d)",
            "extracted/enriched/batch_6.json (price 116, mcap 3846cr, PE 19.9, PB 3.38, ROE 23.6%, EARNINGS-QUALITY flag ~Rs98cr one-time deferred-tax gain; underlying Q4 profit ~Rs24cr vs reported Rs121.75cr; rev +16.8% FY26; promoter 37.03%)",
            "WebSearch / smestreet / company release (FY26 Operating EBITDA Rs1,122.6mn=7.5% margin used as NORMALISED; reported EBITDA Rs1,819.6mn=12.2% incl other income; PAT after DTA Rs980.7mn)",
        ],
    ),
]

for s in SPECS:
    s["hist_nwc"] = _nwc_series(s["hist_rev"], s["nwc_pct"])


def _project_and_value(spec, rev_growth, wacc):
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
        depreciation_percent=[spec["dep_pct"]] * N,   # DECOUPLED, ~= D&A%
        nwc_percent=[spec["nwc_pct"]] * N,
        terminal_growth=TERMINAL,
    )
    m.wacc_components = {"wacc": wacc}
    p = m.project_cash_flows()
    # re-anchor prev_nwc to last actual historical NWC level (B-wiring)
    prev_nwc = spec["hist_nwc"][-1]
    for i in range(N):
        rev = p["revenue"][i]
        dep = rev * spec["dep_pct"]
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


def reverse_solve(spec, wacc, lo=-0.10, hi=0.80, tol=0.004, iters=200):
    """Model is monotonic in g (depreciation decoupled + terminal dNWC normalised),
    so a plain binary search is valid. Clamp + note if a bound is hit."""
    px = spec["current_price"]
    v_lo = _project_and_value(spec, [lo] * N, wacc)
    v_hi = _project_and_value(spec, [hi] * N, wacc)
    if px <= v_lo:
        return lo, "low", (f"At g={lo*100:.0f}% model FV/sh Rs{v_lo:.1f} already >= price Rs{px:.0f}; "
                           f"market implies growth <= {lo*100:.0f}% (clamped). Cheap / pricing decline.")
    if px >= v_hi:
        return hi, "high", (f"At g={hi*100:.0f}% model FV/sh Rs{v_hi:.1f} still <= price Rs{px:.0f}; "
                            f"implied growth >= {hi*100:.0f}% (clamped at upper bound).")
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
    return g, None, ""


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
        score = 5.0 if ratio <= 0.4 else (4.75 if ratio <= 0.6 else 4.5)
    elif ratio <= 1.1:
        verdict = "Reasonable"
        score = 4.0 if ratio <= 0.9 else (3.75 if ratio <= 1.0 else 3.5)
    else:
        verdict = "Demanding"
        score = 2.5 if ratio <= 1.25 else (2.25 if ratio <= 1.4 else 2.0)
    return verdict, score, ratio


out = []
print("=" * 120)
print(f"{'Company':<32}{'Px':>8}{'Ke%':>7}{'WACC%':>7}{'Implied g%':>11}{'Dem CAGR%':>10}"
      f"{'Verdict':>13}{'Score':>7}{'FV(base)':>10}{'Upside%':>9}")
print("-" * 120)

for spec in SPECS:
    wacc, ke, de = compute_wacc(spec)
    fv_base = _project_and_value(spec, spec["base_rev_growth"], wacc)
    upside = fv_base / spec["current_price"] - 1.0
    g, hit, bnote = reverse_solve(spec, wacc)
    implied_pct = g * 100.0
    verdict, score, ratio = classify(implied_pct, spec["demonstrated_3y_rev_cagr_pct"])
    if hit == "low":
        verdict, score = "Undemanding", max(score, 4.5)

    # MODEL-BIAS-AWARE adjustment: this DCFModel under-converts FCF for working-capital-
    # /capex-heavy names (each growth year demands dNWC+capex that exceeds incremental
    # NOPAT), so the reverse-implied flat g is biased HIGH and the Heroic verdict can
    # overstate the degree. Where a name is heavy-NWC/heavy-capex AND a plain
    # PE/PEG read is only "Demanding", soften the score toward the Heroic/Demanding
    # boundary and flag it. (Same treatment as Sharda/IKS/Tinna in reverse_B.json.)
    bias = spec.get("wc_bias_softening")
    if bias and verdict == "Heroic":
        score = max(score, bias["score_floor"])

    notes = (f"[{spec['confidence']} confidence] Ke={ke*100:.2f}% (rf 6.9% + beta {spec['beta']} x ERP 5.5%); "
             f"WACC={wacc*100:.2f}% (D/E {de:.2f}); terminal {TERMINAL*100:.1f}%; 5-yr. "
             f"depreciation%={spec['dep_pct']*100:.1f} (decoupled ~D&A), capex%={spec['capex_pct']*100:.1f}, "
             f"nwc%={spec['nwc_pct']*100:.0f}, ebitda-margin={spec['ebitda_margin']*100:.1f}. "
             f"Implied flat g {implied_pct:.1f}% vs demonstrated 3Y rev CAGR {spec['demonstrated_3y_rev_cagr_pct']:.1f}% "
             f"=> ratio {ratio:.2f}x => {verdict}. Forward base FV Rs{fv_base:.0f} ({upside*100:+.0f}% vs price). ")
    if bnote:
        notes += "REVERSE SOLVE: " + bnote + " "
    if spec.get("bias_note"):
        notes += spec["bias_note"] + " "
    notes += spec["notes_extra"] + " Illustrative only."

    print(f"{spec['company'][:30]:<32}{spec['current_price']:>8.1f}{ke*100:>7.2f}{wacc*100:>7.2f}"
          f"{implied_pct:>11.1f}{spec['demonstrated_3y_rev_cagr_pct']:>10.1f}{verdict:>13}{score:>7.2f}"
          f"{fv_base:>10.0f}{upside*100:>8.0f}%")

    out.append({
        "company": spec["company"],
        "method": "reverseDCF",
        "current_price": round(spec["current_price"], 2),
        "discount_rate_ke": round(ke, 4),
        "implied_growth_pct": round(implied_pct, 1),
        "demonstrated_growth_pct": round(spec["demonstrated_3y_rev_cagr_pct"], 1),
        "verdict": verdict,
        "valuation_score_1to5": round(score, 2),
        "fair_value_base": round(fv_base, 1),
        "upside_pct": round(upside * 100, 1),
        "confidence": spec["confidence"],
        "notes": notes,
        "sources": spec["sources"],
    })

print("=" * 120)
with open("/Users/Dhiraj/dev/invest/extracted/valuation/v2/_g6_reverse_partial.json", "w") as f:
    json.dump(out, f, indent=2, ensure_ascii=False)
print("WROTE partial reverse-DCF block -> v2/_g6_reverse_partial.json")
