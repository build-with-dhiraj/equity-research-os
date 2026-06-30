#!/usr/bin/env python3
"""
GROUP-3 valuation (8 Indian stocks) -> extracted/valuation/v2/g3.json

Two methods:
  (A) reverse-DCF (NON-FINANCIALS): Northern... no -> the 5 non-financials are
      Praj Industries, Neogen Chemicals, Transformers & Rectifiers (India) Ltd,
      VA Tech Wabag Ltd, Radiant Cash Management Services.
  (B) justified-P/B (FINANCIALS, NO DCF): Northern Arc Capital (NBFC),
      Ujjivan Small Finance Bank, PTC India Ltd (power-trading, treated as
      financial/utility).

Common discount rate:  Ke = 0.069 + beta * 0.055   (rf 6.9%, ERP 5.5%).

--------------------------------------------------------------------------------
(A) REVERSE-DCF  (method="reverseDCF")
--------------------------------------------------------------------------------
Uses the FIXED skill model `DCFModel` (depreciation_percent decoupled from capex
and set ~= D&A%; terminal dNWC normalised to steady-state -> value is MONOTONIC
in growth -> a plain binary search on flat g is valid).

  WACC = model.calculate_wacc(rf=0.069, beta, ERP=0.055, cost_of_debt,
                              debt_to_equity, tax=0.25)        [used as discount rate]
  terminal growth = 0.045, 5-year projection.
  depreciation_percent ~= recent D&A% (DECOUPLED from capex_percent).
  capex_percent ~= recent/normalised capex %.

  STEP 1 forward fair value: base revenue-growth taper at this WACC -> fair_value_base, upside.
  STEP 2 reverse: hold margin/capex/D&A/nwc/terminal fixed, treat revenue_growth as a
         FLAT g for all 5 years, binary-search g in [-0.10, 0.80] until equity
         value/share == current_price (clamp + note if a bound is hit).
  STEP 3 verdict vs demonstrated 3Y rev CAGR:
         ratio<=0.8 Undemanding(4.5-5); 0.8-1.1 Reasonable(3.5-4);
         1.1-1.5 Demanding(2-2.5); >1.5x OR (implied>30% sustained) Heroic(1-1.5).
  implied_growth_pct  = reverse-implied flat g; demonstrated_growth_pct = 3Y rev CAGR.

--------------------------------------------------------------------------------
(B) JUSTIFIED-P/B  (method="justifiedPB", NO DCF)
--------------------------------------------------------------------------------
  Implied book growth g  =  (P_B * Ke - ROE) / (P_B - 1)
  Sustainable g          ~= ROE * retention   (capped ~ loan/AUM growth).
  implied_growth_pct = implied g; demonstrated_growth_pct = sustainable g.
  fair_value_base / upside_pct left 0 (P/B method detail lives in notes).
  Same verdict/score bands (ratio implied/sustainable; absolute >30% -> Heroic gate).
  Sanity: if ROE<Ke and P/B>1, the price embeds a future ROE lift -> noted.

All revenue/EBITDA/D&A series from screener.in; price/PB/ROE from
extracted/enriched/batch_{2,4,5}.json. Betas: published where credible, else
assumed within the requested ~1.0-1.2 band (each flagged in notes).
Illustrative only.
"""
import sys, json
sys.path.insert(0, "/Users/Dhiraj/.claude/skills/creating-financial-models")
from dcf_model import DCFModel

RFR = 0.069
ERP = 0.055
TAX = 0.25
TERMINAL = 0.045
N = 5


# =====================================================================================
# (A) NON-FINANCIALS  -- reverse-DCF
# =====================================================================================
NONFIN = [
    dict(
        company="Praj Industries",
        current_price=353.0, shares_out_cr=18.41, net_debt_cr=-245.0, debt_to_equity=0.10,
        beta=1.0, cost_of_debt=0.09,
        # screener consolidated FY21-26 sales / operating profit / depreciation (Rs cr)
        hist_rev=[1305, 2343, 3528, 3466, 3228, 3168],
        hist_ebitda=[112, 194, 308, 372, 315, 152],
        hist_dep=[22, 23, 30, 44, 86, 106],
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # NORMALISED mid-cycle assumptions (FY26 OPM 4.8% is a collapse, not steady state)
        ebitda_margin=0.10, dep_pct=0.033, capex_pct=0.04, nwc_pct=0.05,
        base_rev_growth=[0.12, 0.11, 0.10, 0.09, 0.08],
        demonstrated_3y_rev_cagr_pct=-4.0,   # FY23 3528 -> FY26 3168 = NEGATIVE 3Y CAGR
        notes_extra=(
            "EBITDA margin NORMALISED to 10% (FY26 OPM collapsed to 4.8% on ethanol overcapacity / "
            "execution; FY23-24 OPM was 9-11%). D&A% 3.3% DECOUPLED from capex 4% (model FIXED). Net cash ~245cr "
            "(borrow 173, investments 418); net debt-free. Demonstrated 3Y REV CAGR is NEGATIVE (-4%: FY23 3528 -> "
            "FY26 3168cr) -- sales actually shrank, so the implied/demonstrated ratio is not meaningful and the "
            "ABSOLUTE implied-growth gate drives the verdict (any positive flat g exceeds the -4% trend). 1.8cr->18.4cr "
            "shares (mcap 6497/353). beta 1.0 ASSUMED (published 0.69 looks too low for a stock that just fell ~89% on "
            "earnings). Order book ~Rs4,305cr; FY26 PAT -89%. P/E 335 is a depressed-earnings artifact, not a premium."),
        sources=[
            "screener.in/company/PRAJIND/consolidated/ (FY21-26 sales 1305/2343/3528/3466/3228/3168, OP 112/194/308/372/315/152, dep .../86/106, borrow 173, investments 418, debtor 64d/inv 60d/payable 132d, WC -8d)",
            "extracted/enriched/batch_5.json (price 353, mcap 6497cr, PB 4.96, ROE 1.44%, rev_cagr_3y -4%, PAT FY26 -89%, net debt-free, zero pledge, order book 4305cr)",
        ],
    ),
    dict(
        company="Neogen Chemicals",
        current_price=1904.0, shares_out_cr=2.737, net_debt_cr=1220.0, debt_to_equity=0.91,
        beta=1.1, cost_of_debt=0.09, confidence="Low",
        hist_rev=[336, 487, 686, 691, 778, 862],
        hist_ebitda=[64, 87, 112, 110, 136, 137],
        hist_dep=[7, 12, 16, 23, 28, 28],
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # margin ~16% (steady FY23-26 15.9-17.5%); D&A 3.25% decoupled from elevated capex
        ebitda_margin=0.16, dep_pct=0.0325, capex_pct=0.08, nwc_pct=0.23,
        base_rev_growth=[0.12, 0.12, 0.11, 0.10, 0.09],
        demonstrated_3y_rev_cagr_pct=8.0,    # FY23 686 -> FY26 862 = ~8%
        notes_extra=(
            "EBITDA margin 16% (steady FY23-26 15.9-17.5%). D&A% 3.25% DECOUPLED from capex 8% (model FIXED) -- capex "
            "NORMALISED down from the FY26 battery-materials/electrolyte spike (CWIP jumped to 857cr). WC-HEAVY: debtor "
            "161d + inventory 445d - payable 346d => WC ~85 days => nwc% 23% (a major FCF drag; the decoupled-but-high "
            "NWC and capex mean the model still under-converts FCF, so reverse-implied growth is biased HIGH). Net debt "
            "~1,220cr (borrow 1,395 more than doubled YoY to fund capex -- the key risk). 2.74cr shares. beta 1.1 ASSUMED "
            "(leveraged specialty chemical). P/E ~181 on depressed PAT (Rs29cr, ROE 3.6%); promoter ~53% and rising "
            "(Rs161cr preferential infusion at Rs1,610). Dahej plant due Jun-2026; FY27 guidance Rs875-950cr."),
        sources=[
            "screener.in/company/NEOGEN/consolidated/ (FY21-26 sales 336/487/686/691/778/862, OP 64/87/112/110/136/137, dep .../28/28, borrow 1395, CWIP FY26 857, debtor 161d/inv 445d/payable 346d, WC 85d)",
            "extracted/enriched/batch_5.json (price 1904, mcap 5212cr, PB 6.15, ROE 3.58%, rev_cagr_3y 8%, D/E 0.91, net debt, promoter 53% infusion Rs161cr@1610, FY27 guide 875-950cr)",
        ],
    ),
    dict(
        company="Transformers & Rectifiers (India) Ltd",
        current_price=321.0, shares_out_cr=30.02, net_debt_cr=225.0, debt_to_equity=0.30,
        beta=1.15, cost_of_debt=0.09,
        hist_rev=[727, 1126, 1375, 1270, 1948, 2395],
        hist_ebitda=[64, 66, 106, 120, 284, 313],
        hist_dep=[18, 15, 23, 23, 24, 23],
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # margin ~13% (FY26 13.1%, FY25 14.6%; held ~13.5%); D&A ~1% decoupled from capex ~3%
        ebitda_margin=0.135, dep_pct=0.011, capex_pct=0.03, nwc_pct=0.27,
        base_rev_growth=[0.20, 0.17, 0.14, 0.11, 0.08],
        demonstrated_3y_rev_cagr_pct=20.0,   # FY23 1375 -> FY26 2395 = ~20%
        notes_extra=(
            "EBITDA margin 13.5% (FY25 14.6%, FY26 13.1%). D&A% only ~1% (asset turns high) DECOUPLED from capex ~3% "
            "(model FIXED) -- normalised down from FY25 investing spike of 543cr; the low D&A and asset-light steady-state "
            "RAISE modelled FCF vs the old dep==capex default. WC-heavy: WC ~99 days => nwc% 27% (transformer order "
            "execution). Net debt ~225cr (borrow 424 - investments 199); raised Rs500cr QIP FY26. 30cr shares (Re1 FV). "
            "beta 1.15 (one source 1.15; the -0.50 reading is a data artifact for a high-vol small-cap that corrected ~49% "
            "from highs). Strong fundamentals: FY26 rev +23%, PAT +20%, 3Y PAT CAGR 82% off low base, ROCE 20.8%, ROE 17%; "
            "order book ~Rs5,005cr; first Indian HVDC-transformer repair order from PGCIL. P/E 42.8."),
        sources=[
            "screener.in/company/TARIL/ (FY21-26 sales 727/1126/1375/1270/1948/2395, OP 64/66/106/120/284/313, dep ~23, borrow 424, investments 199, eq cap 30cr Re1, debtor 130d/inv 121d, WC 99d, FY25 investing 543cr)",
            "extracted/enriched/batch_5.json (price 321, mcap 9638cr, PB 6.7, ROE 17%, ROCE 20.8%, rev_cagr_3y 20%, PAT_cagr_3y 82%, D/E 0.30, QIP 500cr, order book 5005cr)",
        ],
    ),
    dict(
        company="VA Tech Wabag Ltd",
        current_price=1600.0, shares_out_cr=6.233, net_debt_cr=-150.0, debt_to_equity=0.13,
        beta=1.1, cost_of_debt=0.09,
        hist_rev=[2834, 2979, 2960, 2856, 3294, 3944],
        hist_ebitda=[219, 234, 318, 366, 422, 477],
        hist_dep=[12, 10, 9, 8, 6, 6],
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # margin ~12.5% (FY26 12.1%, within 13-15% mgmt guidance band, kept conservative); D&A ~0.2% (asset-light EPC)
        ebitda_margin=0.125, dep_pct=0.003, capex_pct=0.01, nwc_pct=0.27,
        base_rev_growth=[0.15, 0.14, 0.12, 0.10, 0.08],
        demonstrated_3y_rev_cagr_pct=10.0,   # FY23 2960 -> FY26 3944 = ~10%
        notes_extra=(
            "EBITDA margin 12.5% (FY26 12.1%; mgmt guides 13-15% EBITDA -- kept conservative). D&A% only ~0.2% and capex "
            "~1% (asset-light EPC) DECOUPLED (model FIXED) -- the near-zero reinvestment is the whole point of the model and "
            "materially RAISES FCF vs dep==capex. WC ~97 days => nwc% 27% (receivables-heavy water EPC, the key FCF/quality "
            "risk). NET CASH ~150cr (near debt-free, borrow 228 offset by larger cash). 6.23cr shares. beta 1.1 (between "
            "published 0.82 and 1.28). Strong FY26: rev +20%, PAT +25.5%, ROCE 21.3%, ROE 15.9%; order book >Rs17,200cr "
            "(~4x revenue, FY26 intake >Rs7,500cr). Low promoter ~19% (widely held; Rekha Jhunjhunwala ~8%); zero pledge. P/E 26.7."),
        sources=[
            "screener.in/company/WABAG/consolidated/ (FY21-26 sales 2834/2979/2960/2856/3294/3944, OP 219/234/318/366/422/477, dep ~6, borrow 228, debtor 234d, WC 97d)",
            "extracted/enriched/batch_5.json (price 1600, mcap 9973cr, PB 3.88, ROE 15.9%, ROCE 21.3%, rev_cagr_3y 10%, net cash near debt-free, order book >17200cr ~4x rev, promoter 19% zero pledge)",
        ],
    ),
    dict(
        company="Radiant Cash Management Services",
        current_price=38.2, shares_out_cr=10.68, net_debt_cr=159.0, debt_to_equity=0.58,
        beta=0.9, cost_of_debt=0.09, confidence="Low",
        hist_rev=[222, 286, 355, 385, 405, 401],
        hist_ebitda=[62, 77, 105, 82, 88, 52],
        hist_dep=[3, 4, 4, 6, 8, 10],
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # margin NORMALISED ~18% (FY26 13% is a margin-compression trough; FY23 29.6%, FY24-25 ~21%); D&A 2.5%, capex 3%
        ebitda_margin=0.18, dep_pct=0.025, capex_pct=0.03, nwc_pct=0.0,
        base_rev_growth=[0.08, 0.07, 0.06, 0.05, 0.05],
        demonstrated_3y_rev_cagr_pct=4.0,    # FY23 355 -> FY26 401 = ~4%
        notes_extra=(
            "NON-FINANCIAL services co (retail cash-logistics) -> reverse-DCF (NOT P/B). CONFIDENCE LOW: the 'Undemanding' "
            "verdict + positive forward upside are ENTIRELY CONDITIONAL on EBITDA margin recovering to ~18%; on the actual "
            "FY26 trough margin of 13% the stock is roughly fairly valued, and the implied flat g of -4.6% says the MARKET is "
            "pricing the deterioration to persist (consistent with the -15% 3Y PAT CAGR). The verdict flips to Reasonable/"
            "Demanding if 13% is the new normal. EBITDA margin NORMALISED to 18% "
            "(FY26 OPM collapsed to 13% on margin compression; FY24-25 were ~21%, FY23 29.6%). D&A% 2.5% DECOUPLED from "
            "capex 3% (model FIXED). NWC% set ~0 (working-capital DAYS are NEGATIVE, -77d: float/payables fund operations -- "
            "a genuine FCF tailwind the model captures via ~zero reinvestment). Net debt 159cr (D/E 0.58). 10.68cr shares "
            "(eq cap 11cr Re1). beta 0.9 (small defensive cash-logistics, below-market). RED FLAG: FY26 PAT -17%, Q4 -44% "
            "YoY, 3Y PAT CAGR -15%, 5Y EBIT growth -11.7% -- earnings deteriorating despite the modest +4% rev CAGR. "
            "Promoter 56.92%, zero pledge; div yield 6.54%. P/E 10.7."),
        sources=[
            "screener.in/company/RADIANTCMS/ (FY21-26 sales 222/286/355/385/405/401, OP 62/77/105/82/88/52, dep .../8/10, borrow 159, eq cap 11cr Re1, debtor 71d, WC -77d)",
            "extracted/enriched/batch_4.json (price 38.2, mcap 408cr, PB 1.44, ROE 13.7%, rev_cagr_3y 4%, PAT_cagr_3y -15%, D/E 0.58, Q4 PAT -44.4%, promoter 56.92% zero pledge, div yield 6.54%)",
        ],
    ),
]


# =====================================================================================
# (B) FINANCIALS  -- justified-P/B (NO DCF)
# =====================================================================================
FIN = [
    dict(
        company="Northern Arc Capital",
        current_price=297.0, beta=1.20,
        pb=1.23, roe_pct=11.1,
        retention=1.0,                 # 0% dividend -> ~100% retention
        growth_cap_pct=22.0,           # lending AUM +22% YoY (Rs16,594cr)
        notes_extra=(
            "NBFC (diversified lending), method=justified-P/B (NO DCF). Inputs: P/B 1.23, ROE 11.1% (FY26; Q4 run-rate "
            "3.3% ROA implies higher forward ROE), beta 1.20 (published ~1.25, capped to the 1.0-1.2 band). Retention ~100% "
            "(0% dividend). Sustainable g = ROE x retention = 11.1%, CAPPED at AUM growth 22% (not binding -> 11.1%). "
            "SANITY: ROE 11.1% > Ke 13.5%? NO -- ROE (11.1%) is BELOW Ke (13.5%), yet P/B 1.23 > 1, so the market is pricing "
            "a FUTURE ROE LIFT (mgmt targets 3%+ ROA / 15-17% ROE over 8-10 quarters); on TRAILING ROE a sub-Ke return "
            "arguably warrants P/B<1, so the modest premium is an expectations bet. Implied book growth from the justified-P/B "
            "identity is therefore NEGATIVE/degenerate (numerator P_B*Ke-ROE = 1.23*13.5-11.1 = +5.5%; /(P_B-1)=0.23 -> ~24%) "
            "and is fragile because the denominator (P/B-1) is small. RED FLAG: 0% promoter (PE/VC overhang, prior backers "
            "selling down; retail ~84%). AUM Rs16,594cr (+22%), GNPA 1.2%/NNPA 0.6%, CAR 22.6%, credit cost improving to 2.8%."),
        sources=[
            "extracted/enriched/batch_4.json (price 297, mcap 4796cr, PB 1.23, ROE 11.1%, ROA 2.8%, NIM 9.4%, GNPA 1.2%, CAR 22.6%, D/E 3.0, AUM 16594cr +22%, 0% promoter, div 0%)",
            "screener.in/company/NORTHARC/consolidated/ ; alphastreet Q4FY26 call (mgmt target 3%+ ROA, 15-17% ROE)",
        ],
    ),
    dict(
        company="Ujjivan Small Finance Bank",
        current_price=53.6, beta=1.05,
        pb=1.55, roe_pct=10.8,
        retention=1.0,                 # 0% dividend yield -> ~100% retention
        growth_cap_pct=26.6,           # gross loan book +26.6% YoY (Rs40,655cr)
        notes_extra=(
            "Small Finance Bank, method=justified-P/B (NO DCF). Inputs: P/B 1.55, annual ROE 10.8% (FY26; Q4 ROE run-rate "
            "17.2% is much higher -- FY26 PAT was dented by MFI stress earlier in the year), beta 1.05 (published ~0.45-0.56 "
            "but lifted into the 1.0-1.2 band per brief; bank betas understate true equity risk). Retention ~100% (0% div). "
            "Sustainable g = ROE x retention = 10.8%, CAPPED at loan growth 26.6% (not binding -> 10.8%). SANITY: ROE 10.8% "
            "< Ke 12.68%, yet P/B 1.55 > 1 -> market is pricing a FUTURE ROE LIFT (the 17.2% Q4 run-rate, ROA 2.1% +135bps "
            "YoY, GNPA 2.26% / NNPA 0.43% record-low). On trailing ROE the 1.55x is rich; on the Q4 run-rate it is justified -- "
            "this is the crux. Implied book growth = (1.55*12.68-10.8)/(1.55-1) = (19.65-10.8)/0.55 = ~16.1%. 0% promoter "
            "(holdco reverse-merged, RBI-mandated; now widely held). Gross loans Rs40,655cr (+26.6%), ~49% secured. CAR 21.14%."),
        sources=[
            "extracted/enriched/batch_2.json (price 53.6, mcap 10414cr, PB 1.55, ROE 10.8% annual / Q4 17.2%, ROA 2.1%, NIM 8.5%, GNPA 2.26%, NNPA 0.43%, CAR 21.14%, gross loans 40655cr +26.6%, 0% promoter, div 0%)",
            "screener.in/company/UJJIVANSFB/ ; freepressjournal Q4FY26 (PAT +238% YoY off low base)",
        ],
    ),
    dict(
        company="PTC India Ltd",
        current_price=184.0, beta=1.0,
        pb=0.91, roe_pct=10.3,
        retention=0.58,                # ~42% dividend payout -> retention ~58%
        growth_cap_pct=3.0,            # ~flat power-trading volumes / sales (3Y rev CAGR 2%)
        notes_extra=(
            "Power-trading company (treated as financial/utility), method=justified-P/B (NO DCF). Inputs: P/B 0.91, ROE 10.3%, "
            "beta 1.0 (published ~0.79-0.88, lifted to the low end of the 1.0-1.2 band). Payout ~42% (div yield 6.35%) -> "
            "retention ~58%. Sustainable g = ROE x retention = 10.3% x 0.58 = ~6.0%, CAPPED at ~flat trading-volume/sales "
            "growth ~3% (BINDING -> use ~3%; a power-trading intermediary cannot durably grow book faster than throughput). "
            "SANITY: trades BELOW book (P/B 0.91 < 1) with ROE 10.3% < Ke 12.4% -- consistent: a sub-Ke return rationally earns "
            "P/B<1, no future-lift premium embedded (if anything a discount). Implied book growth = (0.91*12.4-10.3)/(0.91-1) "
            "= (11.28-10.3)/(-0.09) = -10.97% -> NEGATIVE/degenerate because P/B<1 makes the denominator negative; the "
            "identity is ill-conditioned sub-book, so the implied figure is reported as the algebraic value with a strong caveat "
            "and the verdict leans on the sub-book discount + low sustainable growth (cheap/Undemanding). PAT fell 26.5% FY26 "
            "(Q4 PAT Rs121cr vs Rs372cr); debt cut to Rs1,769cr; PSU-promoted, 16.22% promoter (widely held)."),
        sources=[
            "extracted/enriched/batch_4.json (price 184, mcap 5458cr, PB 0.91, ROE 10.3%, ROCE 13.4%, rev_cagr_3y 2%, PAT FY26 -26.5%, div yield 6.35% ~42% payout, promoter 16.22%, debt 1769cr)",
            "screener.in/company/PTC/consolidated/",
        ],
    ),
]


# =====================================================================================
# Shared mechanics
# =====================================================================================
def compute_ke_wacc(beta, debt_to_equity, cost_of_debt):
    m = DCFModel("x")
    m.set_assumptions(projection_years=N, tax_rate=TAX)
    wacc = m.calculate_wacc(risk_free_rate=RFR, beta=beta, market_premium=ERP,
                            cost_of_debt=cost_of_debt, debt_to_equity=debt_to_equity, tax_rate=TAX)
    ke = RFR + beta * ERP
    return ke, wacc


def project_value(spec, rev_growth, discount):
    """One reverse-DCF valuation -> value_per_share, using the FIXED model:
    depreciation_percent decoupled (set to dep_pct), terminal dNWC normalised
    internally by the model -> monotonic in growth."""
    m = DCFModel(spec["company"])
    nwc_hist = [round(r * spec["nwc_pct"], 2) for r in spec["hist_rev"]]
    m.set_historical_financials(
        revenue=spec["hist_rev"], ebitda=spec["hist_ebitda"],
        capex=[round(r * spec["capex_pct"], 2) for r in spec["hist_rev"]],
        nwc=nwc_hist, years=spec["hist_years"],
    )
    m.set_assumptions(
        projection_years=N,
        revenue_growth=list(rev_growth),
        ebitda_margin=[spec["ebitda_margin"]] * N,
        tax_rate=TAX,
        capex_percent=[spec["capex_pct"]] * N,
        depreciation_percent=[spec["dep_pct"]] * N,   # DECOUPLED (FIXED model)
        nwc_percent=[spec["nwc_pct"]] * N,
        terminal_growth=TERMINAL,
    )
    m.wacc_components = {"wacc": discount}
    m.project_cash_flows()
    m.calculate_enterprise_value(terminal_method="growth")
    eq = m.calculate_equity_value(net_debt=spec["net_debt_cr"], shares_outstanding=spec["shares_out_cr"])
    return eq["value_per_share"]


def reverse_solve(spec, discount, lo=-0.10, hi=0.80, tol=0.004, iters=200):
    """Binary-search the FLAT growth g so value_per_share == current_price.
    FIXED model -> value is monotonically increasing in g, so bisection is valid.
    Returns (g, flag) with flag in {None,'low','high'}."""
    px = spec["current_price"]
    v_lo = project_value(spec, [lo] * N, discount)
    v_hi = project_value(spec, [hi] * N, discount)
    if v_lo > px:                      # even -10% over-values -> market pricing a steeper decline
        return lo, "low"
    if v_hi < px:                      # even +80% under-values -> price unreachable on the high side
        return hi, "high"
    a, b = lo, hi
    g = (a + b) / 2
    for _ in range(iters):
        g = (a + b) / 2
        v = project_value(spec, [g] * N, discount)
        if abs(v - px) / px <= tol:
            break
        if v < px:
            a = g
        else:
            b = g
    return g, None


def classify(implied_pct, demonstrated_pct):
    """Verdict + score. Uses ratio implied/demonstrated with an absolute >30% Heroic gate.
    When demonstrated growth is <=0 the ratio is not meaningful; caller passes a flag."""
    dem = demonstrated_pct
    ratio = implied_pct / dem if dem > 1e-6 else float("inf")
    heroic = (ratio > 1.5) or (implied_pct > 30.0)
    if heroic:
        verdict = "Heroic"
        score = 1.0 if (implied_pct > 45 or ratio > 3) else (1.25 if (implied_pct > 35 or ratio > 2) else 1.5)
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


# =====================================================================================
# Run
# =====================================================================================
v2 = []

# ---- (A) reverse-DCF non-financials ----
for spec in NONFIN:
    ke, wacc = compute_ke_wacc(spec["beta"], spec["debt_to_equity"], spec["cost_of_debt"])
    fv = project_value(spec, spec["base_rev_growth"], wacc)
    upside = fv / spec["current_price"] - 1.0
    g, hit = reverse_solve(spec, wacc)
    implied_pct = g * 100.0
    dem = spec["demonstrated_3y_rev_cagr_pct"]

    bound = ""
    if hit == "low":
        bound = " REVERSE SOLVE CLAMPED AT LOWER BOUND (-10%): market pricing a decline steeper than -10% flat."
    elif hit == "high":
        bound = " REVERSE SOLVE CLAMPED AT UPPER BOUND (+80%): price not reachable below +80% flat growth."

    if dem <= 0:
        # demonstrated growth negative/zero -> ratio undefined; absolute gate governs
        if implied_pct > 30:
            verdict, score = "Heroic", (1.0 if implied_pct > 45 else (1.25 if implied_pct > 35 else 1.5))
        elif implied_pct > 0:
            # market prices growth while the firm shrank -> demanding by construction
            verdict, score = "Demanding", 2.0
        else:
            verdict, score = "Undemanding", 4.5
        ratio = float("nan")
        ratio_txt = "n/a (demonstrated 3Y rev CAGR <=0)"
    elif implied_pct < 0:
        # Market prices a flat-revenue DECLINE while the firm has a positive demonstrated CAGR
        # -> undemanding on revenue, but the negative/positive ratio is degenerate; do not award
        # the full 5.0 (which is reserved for an unambiguous low-ratio read). Cap at 4.5.
        verdict, score = "Undemanding", 4.5
        ratio = implied_pct / dem
        ratio_txt = (f"{ratio:.2f}x (DEGENERATE: implied growth is NEGATIVE while demonstrated is positive -> market "
                     f"prices a revenue decline; undemanding on the top line but the ratio sign is not meaningful)")
    else:
        verdict, score, ratio = classify(implied_pct, dem)
        ratio_txt = f"{ratio:.2f}x"

    notes = (f"Reverse-DCF (FIXED model, dep decoupled). Ke={ke*100:.2f}% (rf 6.9% + beta {spec['beta']} x ERP 5.5%); "
             f"WACC(discount)={wacc*100:.2f}% (D/E {spec['debt_to_equity']:.2f}); terminal {TERMINAL*100:.1f}%; 5y. "
             f"EBITDA margin {spec['ebitda_margin']*100:.0f}%, D&A {spec['dep_pct']*100:.1f}%, capex {spec['capex_pct']*100:.0f}%, "
             f"NWC {spec['nwc_pct']*100:.0f}% of sales. Implied flat rev growth {implied_pct:.1f}% vs demonstrated 3Y CAGR "
             f"{dem:.1f}% -> ratio {ratio_txt}.{bound} ")
    fv_out = round(fv, 1)
    upside_out = round(upside * 100, 1)
    if fv < 0:
        notes += (f"NOTE: the forward base fair value is NEGATIVE (Rs{fv:.0f}/sh) -- a structural artifact of high "
                  f"net debt (Rs{spec['net_debt_cr']:.0f}cr) on a small equity base combined with high NWC/capex, NOT a "
                  f"genuine valuation; treat fair_value_base/upside as NON-MEANINGFUL and read the reverse-implied "
                  f"growth instead. ")
        fv_out, upside_out = 0, 0
    notes += spec["notes_extra"] + " Illustrative only."

    v2.append({
        "company": spec["company"],
        "method": "reverseDCF",
        "current_price": round(spec["current_price"], 2),
        "discount_rate_ke": round(ke, 4),
        "implied_growth_pct": round(implied_pct, 1),
        "demonstrated_growth_pct": round(dem, 1),
        "verdict": verdict,
        "valuation_score_1to5": round(score, 2),
        "fair_value_base": fv_out,
        "upside_pct": upside_out,
        "confidence": spec.get("confidence", "Medium"),
        "notes": notes,
        "sources": spec["sources"],
    })

# ---- (B) justified-P/B financials ----
for spec in FIN:
    ke = RFR + spec["beta"] * ERP
    pb = spec["pb"]
    roe = spec["roe_pct"] / 100.0
    # implied book growth from justified-P/B identity: g = (P/B*Ke - ROE)/(P/B - 1)
    denom = pb - 1.0
    if abs(denom) < 1e-6:
        implied_g = float("nan")
    else:
        implied_g = (pb * ke - roe) / denom
    implied_pct = implied_g * 100.0
    # sustainable g = ROE * retention, capped at loan/AUM growth
    sustainable_pct = min(spec["roe_pct"] * spec["retention"], spec["growth_cap_pct"])

    # Verdict logic for financials:
    #  - well-conditioned (P/B>1, implied finite & >0): use ratio implied/sustainable + absolute gate.
    #  - sub-book (P/B<1): identity ill-conditioned (negative denom). Lean on the discount: a stock
    #    below book with sub-Ke ROE and low sustainable growth is CHEAP -> Undemanding, unless the
    #    sustainable growth itself is high.
    if pb < 1.0:
        verdict, score = "Undemanding", 4.5
        ratio_txt = "n/a (P/B<1: justified-P/B identity ill-conditioned; verdict from sub-book discount)"
    else:
        # implied book growth the price demands vs what the franchise can sustainably fund
        verdict, score, ratio = classify(implied_pct, sustainable_pct)
        ratio_txt = f"{ratio:.2f}x (implied book g / sustainable g)"

    sanity = ""
    if roe < ke and pb > 1.0:
        sanity = (f" SANITY: ROE {spec['roe_pct']:.1f}% < Ke {ke*100:.2f}% but P/B {pb:.2f}>1 -> price embeds a FUTURE ROE LIFT.")
    elif roe < ke and pb < 1.0:
        sanity = (f" SANITY: ROE {spec['roe_pct']:.1f}% < Ke {ke*100:.2f}% AND P/B {pb:.2f}<1 -> consistent (sub-Ke return rationally earns sub-book).")

    notes = (f"Justified-P/B (NO DCF). Ke={ke*100:.2f}% (rf 6.9% + beta {spec['beta']} x ERP 5.5%). P/B {pb:.2f}, ROE "
             f"{spec['roe_pct']:.1f}%, retention {spec['retention']*100:.0f}%, growth cap {spec['growth_cap_pct']:.1f}%. "
             f"Implied book growth g=(P/B*Ke-ROE)/(P/B-1)={implied_pct:.1f}%; sustainable g=ROE*retention(capped)="
             f"{sustainable_pct:.1f}%. ratio={ratio_txt}.{sanity} {spec['notes_extra']} Illustrative only.")

    v2.append({
        "company": spec["company"],
        "method": "justifiedPB",
        "current_price": round(spec["current_price"], 2),
        "discount_rate_ke": round(ke, 4),
        "implied_growth_pct": round(implied_pct, 1),
        "demonstrated_growth_pct": round(sustainable_pct, 1),
        "verdict": verdict,
        "valuation_score_1to5": round(score, 2),
        "fair_value_base": 0,
        "upside_pct": 0,
        "confidence": "Medium",
        "notes": notes,
        "sources": spec["sources"],
    })

with open("/Users/Dhiraj/dev/invest/extracted/valuation/v2/g3.json", "w") as f:
    json.dump({"v2": v2}, f, indent=2, ensure_ascii=False)

# Console table
print("=" * 130)
print(f"{'Company':<42}{'Method':>12}{'Ke%':>7}{'Impl%':>8}{'Sust/Dem%':>10}{'Verdict':>13}{'Score':>7}{'FV':>9}{'Up%':>8}{'Conf':>8}")
print("-" * 130)
for r in v2:
    fv = "-" if r["fair_value_base"] == 0 else f"{r['fair_value_base']:.0f}"
    up = "-" if r["upside_pct"] == 0 and r["method"] == "justifiedPB" else f"{r['upside_pct']:.0f}"
    print(f"{r['company'][:40]:<42}{r['method']:>12}{r['discount_rate_ke']*100:>7.2f}"
          f"{r['implied_growth_pct']:>8.1f}{r['demonstrated_growth_pct']:>10.1f}{r['verdict']:>13}"
          f"{r['valuation_score_1to5']:>7.2f}{fv:>9}{up:>8}{r['confidence'][:6]:>8}")
print("=" * 130)
print("WROTE /Users/Dhiraj/dev/invest/extracted/valuation/v2/g3.json")
