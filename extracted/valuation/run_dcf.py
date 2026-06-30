"""
DCF valuations for 3 Indian listed companies using the installed
creating-financial-models skill (DCFModel). Money in INR crore, shares in crore
=> value_per_share in INR.
"""
import sys, json, copy
sys.path.insert(0, "/Users/Dhiraj/.claude/skills/creating-financial-models")
from dcf_model import DCFModel

RFR = 0.069
MKT_PREMIUM = 0.075
TAX = 0.25


def d2e(net_debt_cr, mcap_cr, gross_debt_cr):
    """Debt-to-equity weight for WACC. Use GROSS debt vs market equity.
    (Net cash companies still have a small gross-debt weight; if gross debt ~0 -> ~0.)"""
    if mcap_cr <= 0:
        return 0.0
    return max(gross_debt_cr, 0.0) / mcap_cr


def build(company, hist, shares_cr, net_debt_cr, gross_debt_cr, current_price,
          beta, cost_of_debt, rev_growth, ebitda_margin, capex_pct, nwc_pct,
          terminal_growth=0.05):
    m = DCFModel(company)
    m.set_historical_financials(**hist)
    de = d2e(net_debt_cr, shares_cr * current_price, gross_debt_cr)
    n = len(rev_growth)
    m.set_assumptions(
        projection_years=n,
        revenue_growth=rev_growth,
        ebitda_margin=[ebitda_margin] * n,
        tax_rate=TAX,
        capex_percent=[capex_pct] * n,
        nwc_percent=[nwc_pct] * n,
        terminal_growth=terminal_growth,
    )
    wacc = m.calculate_wacc(risk_free_rate=RFR, beta=beta, market_premium=MKT_PREMIUM,
                            cost_of_debt=cost_of_debt, debt_to_equity=de)
    m.project_cash_flows()
    val = m.calculate_enterprise_value(terminal_method="growth")
    eq = m.calculate_equity_value(net_debt=net_debt_cr, shares_outstanding=shares_cr)
    return m, wacc, val, eq, de


def scenario_fv(base_cfg, dgrowth, terminal_growth, dwacc):
    """Rerun with shifted revenue growth (each yr +dgrowth, capped 30%), terminal, and WACC delta."""
    cfg = copy.deepcopy(base_cfg)
    rg = [min(max(g + dgrowth, 0.0), 0.30) for g in cfg["rev_growth"]]
    m = DCFModel(cfg["company"])
    m.set_historical_financials(**cfg["hist"])
    n = len(rg)
    m.set_assumptions(projection_years=n, revenue_growth=rg,
                      ebitda_margin=[cfg["ebitda_margin"]] * n, tax_rate=TAX,
                      capex_percent=[cfg["capex_pct"]] * n,
                      nwc_percent=[cfg["nwc_pct"]] * n,
                      terminal_growth=terminal_growth)
    de = d2e(cfg["net_debt_cr"], cfg["shares_cr"] * cfg["current_price"], cfg["gross_debt_cr"])
    base_wacc = m.calculate_wacc(risk_free_rate=RFR, beta=cfg["beta"], market_premium=MKT_PREMIUM,
                                 cost_of_debt=cfg["cost_of_debt"], debt_to_equity=de)
    # apply WACC delta directly
    m.wacc_components["wacc"] = base_wacc + dwacc
    m.project_cash_flows()
    m.calculate_enterprise_value(terminal_method="growth")
    eq = m.calculate_equity_value(net_debt=cfg["net_debt_cr"], shares_outstanding=cfg["shares_cr"])
    return eq["value_per_share"], base_wacc


def sensitivity_grid(cfg, base_wacc):
    """2-way grid: WACC rows {base-1.5..base+1.5pp} x terminal_growth cols {4,4.5,5,5.5%}.
    Returns fair value per share at each cell."""
    wacc_rows = [base_wacc - 0.015, base_wacc - 0.0075, base_wacc, base_wacc + 0.0075, base_wacc + 0.015]
    tg_cols = [0.04, 0.045, 0.05, 0.055]
    grid = []
    for w in wacc_rows:
        row = []
        for tg in tg_cols:
            m = DCFModel(cfg["company"])
            m.set_historical_financials(**cfg["hist"])
            n = len(cfg["rev_growth"])
            m.set_assumptions(projection_years=n, revenue_growth=cfg["rev_growth"],
                              ebitda_margin=[cfg["ebitda_margin"]] * n, tax_rate=TAX,
                              capex_percent=[cfg["capex_pct"]] * n,
                              nwc_percent=[cfg["nwc_pct"]] * n, terminal_growth=tg)
            m.wacc_components = {"wacc": w}
            m.project_cash_flows()
            m.calculate_enterprise_value(terminal_method="growth")
            eq = m.calculate_equity_value(net_debt=cfg["net_debt_cr"], shares_outstanding=cfg["shares_cr"])
            row.append(round(eq["value_per_share"], 1))
        grid.append(row)
    return {"wacc_rows_pct": [round(w * 100, 2) for w in wacc_rows],
            "terminal_growth_cols_pct": [round(c * 100, 1) for c in tg_cols],
            "fair_value_grid": grid}


# ============================ COMPANY CONFIGS ============================
companies = []

# ---- IGI [IGIL] (December FY-end) ----
# Hist: Dec22..Dec25 revenue 491,639,1053,1229; EBITDA(OPM) 335,450,600,737;
# net profit 242,325,427,532. Capex (investing CF): -43,-85,-1634,-307 (FY24 huge = M&A spike).
# 3Y rev CAGR (491->1229) = 36% -> CAP at 30%. EBITDA margin recent ~60% (normalized from 73% TTM/OPM trend down).
# Normal organic capex ~8% (exclude one-off acquisition). NWC asset-light ~10%.
igi = dict(
    company="International Gemmological Institute (IGI)",
    hist=dict(revenue=[491, 639, 1053, 1229], ebitda=[335, 450, 600, 737],
              capex=[43, 85, 1634, 307], nwc=[49, 64, 105, 123], years=[2022, 2023, 2024, 2025]),
    shares_cr=43.24, net_debt_cr=-130.0, gross_debt_cr=143.0, current_price=368.0,
    beta=1.1, cost_of_debt=0.09,
    rev_growth=[0.30, 0.26, 0.22, 0.16, 0.10], ebitda_margin=0.60,
    capex_pct=0.08, nwc_pct=0.10, terminal_growth=0.05,
    data_sources=[
        "screener.in/company/IGIL/consolidated/ (rev Dec22-25: 491/639/1053/1229; OPM 68/71/57/60%; PAT 242/325/427/532; investing CF -43/-85/-1634/-307; borrowings 143cr)",
        "stockanalysis.com/quote/nse/IGIL (cash 272.8cr, debt 142.8cr, net cash 130cr)",
        "enriched/batch_4.json (price 368, mcap 15921cr, shares ~43.24cr, OPM 73% TTM, Dec FY-end)",
    ],
    caveats=("December (calendar) year-end; FY26=CY2025. FY24 capex of 1634cr was a one-off "
             "acquisition of IGI Belgium/Netherlands+US arms (IPO-funded), excluded from normalized "
             "capex% (used 8% organic). EBITDA margin normalized to 60% (TTM OPM ~73% on screener "
             "appears elevated vs 57-60% FY24-25 reported; 60% is conservative-mid). 3Y revenue CAGR "
             "~36% capped to 30% in yr1 per instruction. Blackstone (PE) sponsor -> potential block/"
             "secondary supply overhang. Net cash ~130cr (small vs mcap). Beta assumed 1.1 (recently "
             "listed Dec-2024, limited history)."),
)

# ---- MSTC [MSTCLTD] (March FY-end) ----
# Hist FY22..FY26 rev 876,721,316,311,370; operating profit 9,193,82,178,219; PAT 199,242,165,407,218.
# Legacy bulk-trading wound down -> revenue NOT comparable; use only FY24-26 for forward growth shape.
# Recent (FY24->FY26) rev 316->370 ~8% over 2y. Asset-light e-auction. EBITDA margin: screener OPM FY26 59%;
# normalize to 55% (very elevated; reported EBITDA partly float/other income). Capex minimal ~3%. NWC ~5% (large
# but offsetting EMD/customer balances net low).
mstc = dict(
    company="MSTC Limited",
    hist=dict(revenue=[876, 721, 316, 311, 370], ebitda=[9, 193, 82, 178, 219],
              capex=[15, 20, 10, 12, 15], nwc=[44, 36, 16, 16, 19], years=[2022, 2023, 2024, 2025, 2026]),
    shares_cr=7.04, net_debt_cr=-233.0, gross_debt_cr=145.0, current_price=512.0,
    beta=1.0, cost_of_debt=0.09,
    rev_growth=[0.12, 0.10, 0.09, 0.07, 0.05], ebitda_margin=0.55,
    capex_pct=0.03, nwc_pct=0.05, terminal_growth=0.05,
    data_sources=[
        "screener.in/company/MSTCLTD/consolidated/ (rev FY22-26: 876/721/316/311/370; OPM 1/27/26/57/59%; PAT 199/242/165/407/218; investing CF FY24-26 -272/+165/+257; borrowings 145cr, investments 12cr)",
        "tickertape.in/stocks/mstc-MSTC (FY26 rev 369.66cr, net income 218.43cr, EBITDA 302.8cr incl other income)",
        "WebSearch: MSTC closing cash ~378cr FY26, zero LT debt, net cash position",
        "enriched/batch_1.json (price 512, mcap 3607cr, shares ~7.04cr, D/E 0.15, div yield 7.9%)",
    ],
    caveats=("Mini-Ratna PSU (Govt 64.75%). Revenue history NOT comparable: legacy bulk-trading "
             "business wound down (FY22 876cr -> FY24 316cr), so 3Y revenue CAGR is negative; forward "
             "growth modeled off the new asset-light e-auction/e-commerce base (FY24-26), not the "
             "collapsing top line -> the 30% cap is not binding. EBITDA margin normalized to 55% (screener "
             "OPM 59% is very elevated; a large share of MSTC profit is treasury/other income on float, "
             "so revenue-linked EBITDA is the conservative anchor). FY25 PAT (407cr) was inflated by "
             "exceptional/other income; FY26 PAT 218cr is the cleaner base. Net cash ~233cr (cash 378 - "
             "debt 145). Beta assumed 1.0 (PSU, stable). High dividend payer (7.9% yield) -> FCF largely "
             "distributed; DCF on operating FCF will likely sit below market if market prices the "
             "dividend/buyback + treasury book. Note: MSTC carries a large cash/EMD float not modeled as "
             "an operating asset beyond net-debt credit."),
)

# ---- Shilchar Technologies [SHILCTECH] (March FY-end) ----
# Hist FY22..FY26 rev 180,280,397,623,652; EBITDA(OPM) 19,53,113,185,190; PAT 14,43,92,147,158.
# Capex (investing CF): FY23-26 -12,-23,-48,-169 (FY26 = capacity expansion to 14000 MVA by Apr-2027).
# 3Y CAGR (FY23 280->FY26 652)=32%; FY26 growth slowed to 4.7% (soft yr, export/logistics disruption).
# Taper from mid-20s (capacity ramp) toward terminal. EBITDA margin 29%. Capex normalized ~10% (expansion-phase
# elevated). NWC ~20% (made-to-order working-capital heavy).
shil = dict(
    company="Shilchar Technologies Ltd",
    hist=dict(revenue=[180, 280, 397, 623, 652], ebitda=[19, 53, 113, 185, 190],
              capex=[8, 12, 23, 48, 169], nwc=[36, 56, 79, 125, 130], years=[2022, 2023, 2024, 2025, 2026]),
    shares_cr=1.144, net_debt_cr=-246.0, gross_debt_cr=0.0, current_price=4069.0,
    beta=1.15, cost_of_debt=0.09,
    rev_growth=[0.25, 0.22, 0.18, 0.12, 0.08], ebitda_margin=0.29,
    capex_pct=0.10, nwc_pct=0.20, terminal_growth=0.05,
    data_sources=[
        "screener.in/company/SHILCTECH/ (rev FY22-26: 180/280/397/623/652; OPM 11/19/29/30/29%; PAT 14/43/92/147/158; investing CF FY23-26 -12/-23/-48/-169; borrowings 0)",
        "stockanalysis.com/quote/nse/SHILCTECH (cash 44cr, ST investments 202cr, debt 0, net cash 245.9cr)",
        "enriched/batch_4.json (price 4069, mcap 4655cr, shares ~1.144cr, debt-free, ROCE 50.7%, capacity exp to 14000 MVA by Apr-2027)",
    ],
    caveats=("Debt-free transformer maker; net cash ~246cr (cash 44 + ST investments 202). FY26 revenue "
             "growth slowed sharply to 4.7% (export/logistics disruption) after 30%+ multi-year CAGR; "
             "forward taper starts at 25% assuming the 14,000 MVA capacity expansion (live to Apr-2027) "
             "re-accelerates volume -> this is the key swing assumption and is optimistic vs the soft "
             "FY26 print. 3Y CAGR ~32% (capped at 30% not binding here). Capex% normalized to 10% "
             "(FY26 was 26% of sales due to expansion; will fall once capex completes); NWC kept high at "
             "20% (made-to-order). EBITDA margin 29% (in line FY24-26). Beta assumed 1.15 (small-cap, "
             "lower liquidity)."),
)

for cfg in (igi, mstc, shil):
    companies.append(cfg)

# ============================ RUN ============================
out = {"valuations": []}
print("=" * 90)
for cfg in companies:
    m, wacc, val, eq, de = build(
        cfg["company"], cfg["hist"], cfg["shares_cr"], cfg["net_debt_cr"],
        cfg["gross_debt_cr"], cfg["current_price"], cfg["beta"], cfg["cost_of_debt"],
        cfg["rev_growth"], cfg["ebitda_margin"], cfg["capex_pct"], cfg["nwc_pct"],
        cfg["terminal_growth"])

    fv_base = eq["value_per_share"]
    # Bear: rev growth -5pp, terminal 0.04, WACC +1.5pp
    fv_bear, _ = scenario_fv(cfg, -0.05, 0.04, +0.015)
    # Bull: rev growth +5pp, terminal 0.055, WACC -1pp
    fv_bull, _ = scenario_fv(cfg, +0.05, 0.055, -0.01)

    grid = sensitivity_grid(cfg, wacc)
    upside = fv_base / cfg["current_price"] - 1.0
    term_pct = val["terminal_percent"]

    # SANITY CHECK: order-of-magnitude vs current price
    ratio = fv_base / cfg["current_price"]
    sanity = "OK" if 0.1 <= ratio <= 10 else f"WARN ratio={ratio:.2f} (check units!)"

    print(f"{cfg['company']}")
    print(f"  Current ₹{cfg['current_price']:.0f} | shares {cfg['shares_cr']}cr | net_debt {cfg['net_debt_cr']}cr | D/E(gross) {de:.3f}")
    print(f"  WACC {wacc*100:.2f}%  EV ₹{val['enterprise_value']:.0f}cr  EqV ₹{eq['equity_value']:.0f}cr  Terminal%EV {term_pct:.1f}%")
    print(f"  FAIR VALUE base ₹{fv_base:.1f} | bear ₹{fv_bear:.1f} | bull ₹{fv_bull:.1f} | upside {upside*100:+.1f}%")
    print(f"  SANITY: {sanity}")
    print("-" * 90)

    sens_note = (f"Grid rows=WACC {grid['wacc_rows_pct']}% (base {round(wacc*100,2)}% center), "
                 f"cols=terminal {grid['terminal_growth_cols_pct']}%. "
                 f"FV/share grid: {grid['fair_value_grid']}")

    out["valuations"].append({
        "company": cfg["company"],
        "current_price": round(cfg["current_price"], 2),
        "shares_out_cr": round(cfg["shares_cr"], 4),
        "net_debt_cr": round(cfg["net_debt_cr"], 1),
        "wacc": round(wacc, 4),
        "assumptions": {
            "rev_growth": [round(g, 4) for g in cfg["rev_growth"]],
            "ebitda_margin": round(cfg["ebitda_margin"], 4),
            "capex_pct": round(cfg["capex_pct"], 4),
            "nwc_pct": round(cfg["nwc_pct"], 4),
            "terminal_growth": round(cfg["terminal_growth"], 4),
            "beta": round(cfg["beta"], 3),
            "cost_of_debt": round(cfg["cost_of_debt"], 4),
        },
        "ev_cr": round(val["enterprise_value"], 1),
        "equity_value_cr": round(eq["equity_value"], 1),
        "fair_value_base": round(fv_base, 1),
        "fair_value_bear": round(fv_bear, 1),
        "fair_value_bull": round(fv_bull, 1),
        "upside_pct_base": round(upside * 100, 1),
        "terminal_pct_of_ev": round(term_pct, 1),
        "sensitivity_note": sens_note,
        "sensitivity_grid": grid,
        "data_sources": cfg["data_sources"],
        "caveats": cfg["caveats"],
    })

with open("/Users/Dhiraj/dev/invest/extracted/valuation/dcf_A.json", "w") as f:
    json.dump(out, f, indent=2, ensure_ascii=False)
print("WROTE /Users/Dhiraj/dev/invest/extracted/valuation/dcf_A.json")
