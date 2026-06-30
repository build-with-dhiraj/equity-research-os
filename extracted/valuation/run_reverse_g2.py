#!/usr/bin/env python3
"""
GROUP-2 reverse-DCF + forward-DCF for 8 Indian stocks, on the NOW-FIXED DCFModel.

The model fix (depreciation_percent decoupled from capex; terminal dNWC normalised
to NWC*terminal_growth) makes equity value MONOTONIC INCREASING in flat growth g
even for high-NWC names (verified empirically). Therefore:
  * NO monkey-patching of projections is needed (unlike run_reverse_B.py, which
    re-anchored prev_nwc to remove the OLD model's year-1 dNWC artifact). The fixed
    model already seeds prev_nwc from the last historical NWC level.
  * A plain BINARY SEARCH on g in [-0.10, 0.80] to match price is valid.

Methodology (group-1 spec):
    Ke   = 0.069 + beta*0.055              (rf 6.9%, ERP 5.5%)
    WACC = calculate_wacc(rf=0.069, beta, market_premium=0.055, cost_of_debt,
                          debt_to_equity, tax_rate=0.25)
    Terminal growth = 0.045; 5-year projection.
    depreciation_percent ~= historical D&A/revenue (SET separately from capex).
    capex_percent ~= recent capex/revenue (note if expansion-elevated).

STEP 1 forward fair value at base rev_growth taper -> fair_value_base, upside.
STEP 2 reverse-DCF: flat g binary-search to match current price -> implied growth.
       Clamp + note if unreachable at the bounds.
STEP 3 verdict vs demonstrated 3Y rev CAGR:
       ratio<=0.8 Undemanding(4.5-5); 0.8-1.1 Reasonable(3.5-4);
       1.1-1.5 Demanding(2-2.5); >1.5x OR (>1.5x & implied>30%) Heroic(1-1.5).

Rs crore inputs / crore shares -> Rs per share. No fabrication; estimates labelled.
HINDUSTAN COPPER: cyclical commodity miner -> through-cycle EBITDA margin (NOT the
FY26 ~48% peak), confidence LOW, cyclicality note.
"""
import sys, json
sys.path.insert(0, "/Users/Dhiraj/.claude/skills/creating-financial-models")
from dcf_model import DCFModel

RFR = 0.069
ERP = 0.055
TAX = 0.25
TERMINAL = 0.045
N = 5
LO, HI = -0.10, 0.80


def _nwc_series(hist_rev, nwc_pct):
    return [round(r * nwc_pct, 1) for r in hist_rev]


SPECS = [
    # ----------------------------------------------------------------- ECOS
    dict(
        company="ECOS (India) Mobility & Hospitality",
        current_price=126.0, shares_out_cr=5.98, net_debt_cr=-95.0, debt_to_equity=0.03,
        hist_rev=[143, 411, 527, 616, 781], hist_ebitda=[15, 66, 88, 89, 93],
        hist_capex=[5, 20, 26, 30, 40], hist_years=[2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.12, capex_pct=0.05, dep_pct=0.045, nwc_pct=0.13,
        beta=1.0, cost_of_debt=0.09,
        base_rev_growth=[0.22, 0.18, 0.14, 0.10, 0.07],
        demonstrated_3y_rev_cagr_pct=24.0, confidence="Medium",
        notes_extra=("Asset-light corporate car-rental/ETS (90%+ vendor-owned fleet), low capex ~5% rev "
                     "(FY26 actual 5.1%); D&A ~4.5% rev. Demonstrated 3Y rev CAGR ~24% (FY23 411->FY26 781cr; "
                     "FY22 143cr COVID-depressed so FY22-anchored ~53% overstates). KEY DEBATE = MARGIN, not "
                     "growth: model uses the DEPRESSED current 12% EBITDA margin (FY26, down from 14.1% FY25 "
                     "on aggressive fleet expansion + higher driver costs; PAT -1.7% YoY despite +24% revenue). "
                     "At a recovery to 14% the implied growth would COLLAPSE and ECOS would screen Undemanding; "
                     "sustained 12% keeps it demanding. Net CASH ~95cr (investments 103 > borrowings 8) so "
                     "equity value > EV. NWC 13% ESTIMATED from debtor ~48d. beta 1.0 ASSUMED (IPO 2024)."),
        sources=[
            "screener.in/company/ECOSMOBLTY/ (FY22-26 sales 143/411/527/616/781, OP, borrowings 8cr, investments 103cr, debtor 48d, dep ~4-5% rev)",
            "extracted/enriched/batch_6.json (price 126, mcap 753cr, ROCE 30.7%, FY26 rev +23.58%, PAT -1.7% YoY, EBITDA margin 11.62% vs 14.13% FY25)",
            "reused extracted/valuation/dcf_ECOSMOBLTY.json + reverse_B.json base inputs (margin 12%, capex 5%, nwc 13%, beta 1.0)",
        ],
    ),
    # ------------------------------------------------------- Hindustan Copper
    dict(
        company="Hindustan Copper",
        current_price=526.0, shares_out_cr=96.8, net_debt_cr=86.0, debt_to_equity=0.03,
        hist_rev=[1787, 1822, 1677, 1717, 2071, 3078], hist_ebitda=[411, 512, 492, 547, 738, 1462],
        hist_capex=[300, 350, 400, 525, 402, 434], hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # through-cycle margin 30% (NOT FY26 48% peak); mine-development capex ~12%; D&A ~6% rev
        ebitda_margin=0.30, capex_pct=0.12, dep_pct=0.06, nwc_pct=0.10,
        beta=1.62, cost_of_debt=0.09,
        base_rev_growth=[0.10, 0.085, 0.07, 0.06, 0.05],
        demonstrated_3y_rev_cagr_pct=22.0, confidence="Low",
        notes_extra=("CYCLICAL COMMODITY MINER - LOW CONFIDENCE. THROUGH-CYCLE EBITDA margin 30% used "
                     "(NOT the FY26 ~48% peak; FY24 32%/FY25 36%/FY26 48% = clear copper-price-driven peak). "
                     "Reverse-DCF anchored on possibly-peak earnings would overstate sustainable economics, so "
                     "the verdict is INDICATIVE ONLY and copper-price dependent. Heavy mine-development capex "
                     "~12% rev (D&A ~6%, expansion phase) is a structural FCF drag. Demonstrated 3Y rev CAGR "
                     "~22% (FY23 1677->FY26 3078cr) is itself price/volume boosted. NWC modest 10% (FY26 WC "
                     "turned negative on advances). Net debt ~86cr (borrowings 111 - investments 25) tiny vs "
                     "~50,900cr mcap. beta 1.62 (high, cyclical PSU); Ke ~15.8% is the highest in the group. "
                     "Govt-owned 66%. P/E 51 / P/B 15 extreme for a miner."),
        sources=[
            "screener.in/company/HINDCOPPER/consolidated/ (FY21-26 sales 1787/1822/1677/1717/2071/3078, OP 411..1462, OPM 23->48%, borrowings 111cr, investments 25cr, ROCE 42%, equity 484cr @Rs5 => 96.8cr sh)",
            "extracted/enriched/batch_3.json (price 526, mcap 50899cr, P/E 51.5, P/B 15.2, FY26 rev +48.6%, PAT +97.6%)",
            "WebSearch / Simply Wall St (beta 1.62)",
        ],
    ),
    # --------------------------------------- Quality Power Electrical Equipments
    dict(
        company="Quality Power Electrical Equipments",
        current_price=1072.0, shares_out_cr=7.74, net_debt_cr=21.0, debt_to_equity=0.09,
        # FY26 sales jumped 337->947 on Mehru consolidation (acquisition-distorted)
        hist_rev=[200, 250, 310, 337, 947], hist_ebitda=[36, 47, 58, 63, 176],
        hist_capex=[11, 14, 17, 19, 52], hist_years=[2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.186, capex_pct=0.055, dep_pct=0.025, nwc_pct=0.17,
        beta=1.10, cost_of_debt=0.09,
        base_rev_growth=[0.25, 0.20, 0.16, 0.12, 0.09],
        demonstrated_3y_rev_cagr_pct=15.0, confidence="Medium-Low",
        notes_extra=("HVDC/FACTS power equipment (reactors, transformers, line traps). FY26 EBITDA margin "
                     "18.6% held flat; D&A ~2.5% rev, capex ~5.5%, NWC ~17% (ESTIMATED). DEMONSTRATED GROWTH "
                     "NORMALISED to ORGANIC ~15% (FY23-25 pre-acquisition CAGR): the reported 3Y CAGR of 55% "
                     "is acquisition-distorted (FY26 sales jumped 337->947 on the Mehru consolidation), so "
                     "using 55% would understate how demanding the price is. Net debt minimal ~21cr "
                     "(borrowings 40 - investments 19), shares 7.74cr. Recently listed (IPO Feb-2025), limited "
                     "track record. P/E 68 / P/B 15.3 corroborate rich expectations. beta 1.10 ASSUMED. "
                     "Historical FY22-25 revenue/EBITDA are ESTIMATES reconstructed around the FY25 337cr / "
                     "FY26 947cr anchors and the reported 3Y/organic CAGRs."),
        sources=[
            "screener.in/company/QPOWER/consolidated/ (FY26 sales 947, FY25 337, OPM 19%, borrowings 40cr, investments 19cr, P/E 68.4, P/B 15.3)",
            "extracted/enriched/batch_1.json (price 1072, mcap 8302cr, rev_cagr_3y 55% reported, FY26 rev +181% on Mehru, PAT +86%)",
            "reused extracted/valuation/reverse_C.json base inputs (margin 18.6%, capex 5.5%, nwc 17%, beta 1.1, organic CAGR ~15%)",
        ],
    ),
    # ------------------------------------------- Himadri Speciality Chemical
    dict(
        company="Himadri Speciality Chemical",
        current_price=685.0, shares_out_cr=50.0, net_debt_cr=-290.0, debt_to_equity=0.15,
        hist_rev=[2243, 2731, 3879, 4204, 4613, 4661], hist_ebitda=[224, 300, 543, 770, 968, 962],
        hist_capex=[120, 150, 200, 350, 600, 963], hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.206, capex_pct=0.06, dep_pct=0.035, nwc_pct=0.16,
        beta=1.10, cost_of_debt=0.09,
        base_rev_growth=[0.14, 0.13, 0.11, 0.09, 0.07],
        demonstrated_3y_rev_cagr_pct=4.0, confidence="Medium-Low",
        notes_extra=("Carbon black / coal-tar pitch / advanced battery-materials. FY26 EBITDA margin 20.6% held "
                     "flat; D&A ~3.5% rev. CAPEX-INTENSIVE expansion (FY26 capex ~Rs963cr, battery-materials / "
                     "Mahistikry + China WoS); STEADY-STATE capex MODELLED at 6% rev (NOT the spike) and D&A "
                     "decoupled at 3.5% so EBIT is not artificially crushed. NWC 16% (ESTIMATED, normalised). "
                     "DEMONSTRATED 3Y rev CAGR only ~4% (FY23 3879->FY26 4661cr; revenue near-FLAT) - the "
                     "re-rating was driven by MARGIN EXPANSION (10%->21% over 4y) + PAT CAGR ~47%, NOT revenue. "
                     "So the implied/demonstrated ratio is huge and the verdict screens very demanding: market "
                     "is pricing strong FUTURE volume growth from new capacity that has NOT yet shown up in "
                     "revenue. NET CASH ~290cr (cash/inv ~1060 > borrowings 770), shares ~50cr (FV Re1). P/E 46. "
                     "beta 1.10 ASSUMED. Historical FY21-25 series partly ESTIMATED around FY25/FY26 anchors."),
        sources=[
            "screener.in/company/HSCL/consolidated/ (FY26 sales 4661, FY25 4613, OPM 21%, borrowings 770cr, FY26 capex ~963cr, 3Y sales CAGR 4%, 5Y 23%)",
            "extracted/enriched/batch_5.json (price 685, mcap 34564cr, P/E 46.2, P/B 7.34, FY26 PAT +36%, record EBITDA >1000cr, net debt low)",
            "reused extracted/valuation/reverse_C.json base inputs (margin 20.6%, capex 6% steady-state, nwc 16%, net cash 290cr, beta 1.1)",
        ],
    ),
    # ----------------------------------------------------- Atlanta Electricals
    dict(
        company="Atlanta Electricals",
        current_price=2044.0, shares_out_cr=7.69, net_debt_cr=-144.0, debt_to_equity=0.05,
        hist_rev=[700, 820, 1000, 1244, 1851], hist_ebitda=[95, 120, 165, 233, 346],
        hist_capex=[30, 40, 55, 75, 111], hist_years=[2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.187, capex_pct=0.06, dep_pct=0.025, nwc_pct=0.14,
        beta=1.10, cost_of_debt=0.09,
        base_rev_growth=[0.25, 0.20, 0.16, 0.12, 0.09],
        demonstrated_3y_rev_cagr_pct=29.0, confidence="Medium-Low",
        notes_extra=("Power/distribution transformers (220kV/400kV). FY26 EBITDA margin 18.7% held flat; D&A "
                     "~2.5% rev, capex ~6%, NWC ~14% (ESTIMATED). Demonstrated 3Y rev CAGR ~29% (FY23 1000->"
                     "FY26 1851cr) with FY26 rev +49%, PAT +70%. NET CASH ~144cr (investments 196 > borrowings "
                     "52; debt-free post-IPO, repaid ~340cr from IPO proceeds). OVERHANG: recently listed "
                     "(29-Sep-2025), promoter ~87% => SEBI MPS forces dilution toward 75% (supply overhang). "
                     "P/E 72 / P/B 16.6 very rich. Order book ~Rs2,493cr. beta 1.10 ASSUMED. Historical FY22-25 "
                     "series partly ESTIMATED around the FY25 1244cr / FY26 1851cr anchors and the 29% 3Y CAGR."),
        sources=[
            "screener.in/company/ATLANTAELE/ (FY26 sales 1851, FY25 1244, OPM 19%, borrowings 52cr, investments 196cr, P/E 72.1, P/B 16.6, ROCE 47%)",
            "extracted/enriched/batch_5.json (price 2044, mcap 15718cr, rev_cagr_3y 29%, FY26 rev +48.8%, PAT +70%, promoter 87.28%, debt-free post-IPO)",
            "reused extracted/valuation/reverse_C.json base inputs (margin 18.7%, capex 6%, nwc 14%, net cash 144cr, beta 1.1)",
        ],
    ),
    # ------------------------------------------- Waaree Renewable Technologies
    dict(
        company="Waaree Renewable Technologies",
        current_price=970.0, shares_out_cr=10.44, net_debt_cr=-234.0, debt_to_equity=0.14,
        hist_rev=[13, 162, 351, 876, 1598, 3331], hist_ebitda=[7, 24, 84, 207, 311, 641],
        hist_capex=[2, 10, 30, 114, 237, 264], hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # ASSET-LIGHT solar EPC: tiny D&A (~0.3% rev), capex ~8% rev (recent, expansion), low/neg WC
        ebitda_margin=0.19, capex_pct=0.05, dep_pct=0.01, nwc_pct=0.05,
        beta=1.15, cost_of_debt=0.09,
        base_rev_growth=[0.30, 0.24, 0.18, 0.13, 0.09],
        demonstrated_3y_rev_cagr_pct=112.0, confidence="Low",
        notes_extra=("Solar EPC / renewables (Waaree group). VERY HIGH but DECELERATING growth: 3Y rev CAGR "
                     "~112% (FY23 351->FY26 3331cr) is exceptional and unsustainable - using 112% as the "
                     "demonstrated base makes the ratio look tame and likely UNDERSTATES how demanding the "
                     "price is, so the verdict here is LOW CONFIDENCE / generous to the stock. ASSET-LIGHT EPC: "
                     "D&A tiny ~1% rev, capex modelled ~5% (FY26 investing -264cr ~8% rev includes BOP/working "
                     "capital, normalised down), NWC ~5% (WC days +11; high debtor 128d offset by customer "
                     "advances). Very high ROCE 83.6% / ROE 68.9% - this DCFModel cannot fully credit the "
                     "ultra-high-ROCE/low-reinvestment FCF profile so the model still UNDER-converts somewhat. "
                     "NET CASH ~234cr (cash/ST-inv ~380 > borrowings 146; Debt/EBITDA 0.07). Shares ~10.44cr "
                     "(EPS 45.9, FV Rs2). P/E 21 moderate vs growth, P/B 10.8 elevated. beta 1.15 ASSUMED. "
                     "Order-book / parent-group execution dependent."),
        sources=[
            "screener.in/company/WAAREERTL/consolidated/ (FY21-26 sales 13/162/351/876/1598/3331, OP 7/24/84/207/311/641, dep 2-9cr, borrowings 146cr, investments 31cr, net block 272+CWIP 178, capex FY24-26 114/237/264, WC days +11)",
            "extracted/enriched/batch_1.json (price 970, mcap 10124cr, ROCE 83.6%, ROE 68.9%, rev_cagr_3y 112%, FY26 rev +108%, PAT +109%)",
            "Simply Wall St (cash+ST inv ~Rs380cr, total debt ~Rs82-146cr, Debt/EBITDA 0.07, EPS Rs45.91 => 10.44cr sh)",
        ],
    ),
    # ----------------------------------------------------------- Macpower CNC
    dict(
        company="Macpower CNC",
        current_price=1007.0, shares_out_cr=1.0, net_debt_cr=-10.0, debt_to_equity=0.0,
        hist_rev=[113, 190, 202, 241, 262, 333], hist_ebitda=[9, 20, 21, 35, 42, 54],
        hist_capex=[3, 4, 5, 8, 11, 11], hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # high inventory (259d) -> WC-heavy ~33%; D&A ~2% rev; capex ~3.3%
        ebitda_margin=0.16, capex_pct=0.035, dep_pct=0.02, nwc_pct=0.33,
        beta=1.10, cost_of_debt=0.09,
        base_rev_growth=[0.22, 0.18, 0.14, 0.10, 0.07],
        demonstrated_3y_rev_cagr_pct=18.0, confidence="Medium",
        notes_extra=("CNC machine-tools manufacturer, nearly debt-free. FY26 EBITDA margin 16% held flat; D&A "
                     "~2% rev, capex ~3.3% (light). WC-HEAVY: inventory ~259 days drives NWC ~33% of revenue "
                     "(WC days 120, CCC 182) - this is the main FCF drag in the model. Demonstrated 3Y rev CAGR "
                     "~18% (FY23 202->FY26 333cr; FY26 rev +27%, PAT +36%). Strong ROCE 29%/ROE 21%. Net cash "
                     "(borrowings ~1cr). Shares ~1.0cr (FV Rs10, capital 10cr) - SMALL float, micro-cap. P/E "
                     "29.7 / P/B 5.75. beta 1.10 ASSUMED. NWC 33% ESTIMATED from inventory/WC days; if working "
                     "capital is reduced, real FCF/FV would be higher than modelled."),
        sources=[
            "screener.in/company/MACPOWER/ (FY21-26 sales 113/190/202/241/262/333, OP 9/20/21/35/42/54, dep 3-7cr, borrowings 1cr, investing -11cr, inventory 259d, WC days 120, CCC 182, capital 10cr @FV10)",
            "extracted/enriched/batch_1.json (price 1007, mcap 1007cr => 1.0cr sh, rev_cagr_3y 18%, FY26 rev +27%, PAT +36%, ROCE 29.1%, debt-free)",
            "scanx.trade (FY26 PAT Rs33.87cr +33.1%, sales Rs333.18cr +27.26%)",
        ],
    ),
    # ------------------------------------------------------ Garware Hi-Tech Films
    dict(
        company="Garware Hi-Tech Films",
        current_price=5893.0, shares_out_cr=2.323, net_debt_cr=-698.0, debt_to_equity=0.01,
        hist_rev=[989, 1303, 1438, 1677, 2109, 2120], hist_ebitda=[219, 238, 227, 282, 441, 435],
        hist_capex=[40, 60, 80, 120, 200, 250], hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.20, capex_pct=0.08, dep_pct=0.025, nwc_pct=0.25,
        beta=1.10, cost_of_debt=0.09,
        base_rev_growth=[0.14, 0.13, 0.11, 0.09, 0.07],
        demonstrated_3y_rev_cagr_pct=14.0, confidence="Medium",
        notes_extra=("Specialty polymer films (value-added ~87% of rev). FY26 EBITDA margin 20% held flat; D&A "
                     "~2.1% rev. CAPEX modelled ~8% rev (recent expansion-elevated, capacity build toward the "
                     "Rs2,500cr FY27 revenue target; D&A decoupled at 2.5%). NWC ~25% (ESTIMATED): WC days "
                     "jumped to 146 in FY26 (CCC 89d, inventory 149d) from 28 in FY25 on inventory build - a "
                     "key FCF drag; if WC normalises lower, real FV is higher. Demonstrated 3Y rev CAGR ~14% "
                     "(FY23 1438->FY26 2120cr) BUT revenue near-FLAT FY25->FY26 (+0.5%) - PAT CAGR ~27% drove "
                     "the re-rating, not revenue. Strong Q4 (rev +8.9%, PAT +38% YoY) and the FY27 target are "
                     "the swing. NET CASH ~698-774cr (debt-free, borrowings 16cr vs investments ~698cr / "
                     "liquidity surplus ~774cr; -698cr used conservatively). Shares ~2.32cr (FV Rs10, mcap "
                     "13691/price 5893). P/E 40.5 / P/B 5.16. beta 1.10 ASSUMED. Historical FY21-25 EBITDA/"
                     "capex partly ESTIMATED around FY25/FY26 anchors."),
        sources=[
            "screener.in/company/GRWRHITECH/consolidated/ (FY21-26 sales 989/1303/1438/1677/2109/2120, OP 219/238/227/282/441/435, dep 24-45cr, borrowings 16cr, investments 698cr, WC days 146, CCC 89d, capital 23cr @FV10 => 2.32cr sh)",
            "extracted/enriched/batch_2.json (price 5893, mcap 13691cr, P/E 40.5, P/B 5.16, rev_cagr_3y 14%, FY26 rev +0.5%, PAT +2.1%, Q4 PAT +38%, net cash)",
            "WebSearch investywise/scanx (FY26 liquidity surplus ~Rs774cr, net-zero debt, FY27 target Rs2500cr)",
        ],
    ),
]

for s in SPECS:
    s["hist_nwc"] = _nwc_series(s["hist_rev"], s["nwc_pct"])


def value_per_share(spec, rev_growth, wacc):
    """One valuation on the FIXED model (no monkey-patching)."""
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
        depreciation_percent=[spec["dep_pct"]] * N,   # DECOUPLED from capex
    )
    m.wacc_components = {"wacc": wacc}
    m.project_cash_flows()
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


def reverse_solve(spec, wacc, tol=0.004, iters=200):
    """Binary search flat g in [LO,HI] so value_per_share == current_price.
    Valid because the FIXED model is monotonic increasing in g. Returns (g, flag, note)."""
    px = spec["current_price"]
    v_lo = value_per_share(spec, [LO] * N, wacc)
    v_hi = value_per_share(spec, [HI] * N, wacc)
    if v_lo > px:
        return LO, "low", (f"At g={LO*100:.0f}% model FV/sh Rs{v_lo:.1f} already > price Rs{px:.0f}; "
                           f"market pricing a DECLINE. Implied growth <= {LO*100:.0f}% (clamped).")
    if v_hi < px:
        return HI, "high", (f"At g={HI*100:.0f}% model FV/sh Rs{v_hi:.1f} still < price Rs{px:.0f}; "
                            f"implied growth >= {HI*100:.0f}% (solve hit upper bound, clamped).")
    a, b = LO, HI
    g = (a + b) / 2
    for _ in range(iters):
        g = (a + b) / 2
        v = value_per_share(spec, [g] * N, wacc)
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
    heroic = (ratio > 1.5) and (implied_pct > 30.0)
    very_heroic = (ratio > 1.5) or (implied_pct > 30.0)
    if heroic:
        verdict = "Heroic"
        score = 1.0 if (implied_pct > 45 or ratio > 3) else (1.25 if (implied_pct > 35 or ratio > 2) else 1.5)
    elif ratio > 1.5:
        # >1.5x but implied <=30%  -> Heroic by the >1.5x gate (mild end)
        verdict = "Heroic"; score = 1.5
    elif ratio <= 0.8:
        verdict = "Undemanding"
        score = 5.0 if ratio <= 0.4 else (4.75 if ratio <= 0.6 else 4.5)
    elif ratio <= 1.1:
        verdict = "Reasonable"
        score = 4.0 if ratio <= 0.9 else (3.75 if ratio <= 1.0 else 3.5)
    else:  # 1.1 < ratio <= 1.5
        verdict = "Demanding"
        score = 2.5 if ratio <= 1.25 else (2.25 if ratio <= 1.4 else 2.0)
    # Absolute 'implied >30% sustained' Heroic gate even when ratio band is lower
    if implied_pct > 30.0 and verdict in ("Demanding", "Reasonable", "Undemanding"):
        verdict = "Heroic"; score = min(score, 1.5)
    return verdict, score, ratio


out = {"v2": []}
print("=" * 124)
hdr = (f"{'Company':<40}{'Px':>8}{'Ke%':>7}{'WACC%':>7}{'Implied g%':>11}{'Dem%':>7}"
       f"{'Verdict':>13}{'Score':>7}{'FVbase':>9}{'Upside%':>9}{'Conf':>8}")
print(hdr); print("-" * 124)

for spec in SPECS:
    wacc, ke, de = compute_wacc(spec)
    fv_base = value_per_share(spec, spec["base_rev_growth"], wacc)
    upside = fv_base / spec["current_price"] - 1.0
    g, hit, bnote = reverse_solve(spec, wacc)
    implied_pct = g * 100.0
    if hit == "low":
        verdict, score, ratio = "Undemanding", 5.0, implied_pct / max(spec["demonstrated_3y_rev_cagr_pct"], 1e-6)
    else:
        verdict, score, ratio = classify(implied_pct, spec["demonstrated_3y_rev_cagr_pct"])

    confpref = ""
    if spec["confidence"] == "Low":
        confpref = "LOW CONFIDENCE: "
    notes = (f"{confpref}Reverse-DCF on FIXED model (monotonic; binary-search valid). "
             f"Ke={ke*100:.2f}% (rf 6.9% + beta {spec['beta']} x ERP 5.5%); WACC={wacc*100:.2f}% (D/E {de:.2f}); "
             f"terminal {TERMINAL*100:.1f}%; 5y. depreciation%={spec['dep_pct']*100:.1f} vs capex%={spec['capex_pct']*100:.1f}. "
             f"Implied flat rev growth {implied_pct:.1f}% vs demonstrated 3Y CAGR {spec['demonstrated_3y_rev_cagr_pct']:.0f}% "
             f"(ratio {ratio:.2f}x).{(' ' + bnote) if bnote else ''} {spec['notes_extra']} Illustrative only.")

    print(f"{spec['company'][:38]:<40}{spec['current_price']:>8.0f}{ke*100:>7.2f}{wacc*100:>7.2f}"
          f"{implied_pct:>11.1f}{spec['demonstrated_3y_rev_cagr_pct']:>7.0f}{verdict:>13}{score:>7.2f}"
          f"{fv_base:>9.1f}{upside*100:>8.1f}%{spec['confidence'][:7]:>8}")

    out["v2"].append({
        "company": spec["company"],
        "method": "reverse_dcf + forward_dcf (5y, fixed model)",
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

print("=" * 124)
with open("/Users/Dhiraj/dev/invest/extracted/valuation/v2/g2.json", "w") as f:
    json.dump(out, f, indent=2, ensure_ascii=False)
print("WROTE /Users/Dhiraj/dev/invest/extracted/valuation/v2/g2.json")
