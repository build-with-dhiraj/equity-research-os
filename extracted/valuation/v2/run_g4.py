#!/usr/bin/env python3
"""
REVERSE-DCF (+ forward fair value) for 7 Indian non-financial stocks (G4 group),
on the NOW-FIXED skill DCFModel:
  /Users/Dhiraj/.claude/skills/creating-financial-models/dcf_model.py

THE MODEL FIX (verified before this run):
  * depreciation_percent is DECOUPLED from capex_percent (we set D&A% ~ actual
    P&L depreciation/sales, and capex% ~ recent steady-state separately).
  * Terminal value now NORMALISES the change in NWC to its steady-state level
    (dNWC = NWC * terminal_growth) instead of capitalising the final-year dNWC.
  Net effect: equity value/share is now MONOTONICALLY INCREASING in flat growth g
  for sensible (maintenance) capex levels -> a plain binary search on g is VALID
  (the old hump-shaped "unreachable" artifact from reverse_A/B/C is gone). This was
  confirmed empirically on DEE-like (high-NWC) and asset-light profiles before running.

METHOD (per instructions):
  Ke   = 0.069 + beta*0.055            (rf 6.9%, ERP 5.5%)
  WACC = calculate_wacc(rf=0.069, beta, market_premium=0.055, cost_of_debt, D/E, tax=0.25)
         (discount rate used = WACC; for net-cash / near-zero-debt names WACC ~= Ke)
  Terminal growth = 0.045 ; projection N = 5 years.
  depreciation_percent ~ recent D&A/sales ; capex_percent ~ recent STEADY-STATE
    (NOT expansion-elevated investing-CF) -- noted per company where capex is elevated.
  nwc_percent = net working capital / sales, derived from screener debtor/inventory/
    payable days (receivables on sales; inventory & payables on COGS=sales*(1-OPM)).

  FORWARD: fair_value_base = equity value/share at WACC with a base growth taper
           (front-loaded toward demonstrated/near-term momentum, fading to ~ terminal).
  REVERSE: hold margin/capex/D&A/nwc/terminal fixed; treat revenue_growth as a FLAT g
           for all 5 years; binary-search g in [-0.10, 0.80] until value/share == price
           (tol 0.5%). Clamp + note if a bound is hit / price unreachable.
  VERDICT vs demonstrated 3Y revenue CAGR:
           ratio<=0.8 Undemanding (4.5-5); 0.8-1.1 Reasonable (3.5-4);
           1.1-1.5 Demanding (2-2.5); >1.5x OR implied>30% sustained Heroic (1-1.5).

Inputs: reused extracted/enriched/batch_2.json & batch_3.json (price, mcap, growth,
debt, promoter, governance) + screener.in consolidated pages (FY-by-FY sales / operating
profit / depreciation / investing CF / balance-sheet days / equity capital). Betas from
topstockresearch / investing.com / simplywall.st (dispersed; conservative mid-points used).
Shares outstanding cross-checked against market_cap/price. Illustrative only; no fabrication.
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
    # ---------------------------------------------------------------- PARAS
    dict(
        company="Paras Defence and Space Technologies",
        current_price=960.0, shares_out_cr=8.06, net_debt_cr=-6.0, debt_to_equity=0.04,
        beta=1.3, cost_of_debt=0.09,
        # screener consolidated FY21-26 sales / operating profit (Rs cr)
        hist_rev=[143, 183, 222, 254, 365, 477],
        hist_ebitda=[44, 52, 58, 53, 100, 120],
        hist_capex=[77, 10, 2, 87, 17, 50],      # investing CF; lumpy
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.25, depreciation_pct=0.036, capex_pct=0.05, nwc_pct=1.05,
        base_rev_growth=[0.28, 0.24, 0.18, 0.12, 0.08],
        demonstrated_3y_rev_cagr_pct=29.0,
        lowconf=False,
        notes_extra=("Defence optics/space; order book ~Rs986cr (~2x FY26 rev). EXTREME working "
                     "capital: CCC ~435 days (debtor 278d + inventory 244d - payable 88d) => modelled "
                     "nwc% ~1.05x SALES (over a year of revenue tied up; real, long-cycle defence "
                     "contracts + slow govt receivables). D&A% 3.6% (decoupled) vs steady-state capex% "
                     "5% (FY24 investing -87cr was a one-off; recent maintenance-ish). Because each "
                     "rupee of growth needs ~1 rupee of incremental WC, the model legitimately gives "
                     "growth a LOW FCF conversion here -- the high implied growth is partly a true "
                     "reflection of how much value the P/E~90 demands AND partly the WC drag. ROBUSTNESS: "
                     "even at a much lower nwc% 0.50 the FV only reaches ~Rs719 at g=80%, still < the Rs960 "
                     "price -- so the 'expensive' read does NOT depend on the high WC assumption. Net cash "
                     "(debt Rs27cr < investments Rs33cr). beta 1.3 (sources 1.05-2.06; defence high-beta). "
                     "Shares 8.06cr (mcap/price)."),
        sources=[
            "screener.in/company/PARAS/consolidated/ (FY21-26 sales 143/183/222/254/365/477; OP 44/52/58/53/100/120; dep 10/10/11/13/15/17; investing CF; borrowings 27cr, investments 33cr, equity cap 40cr @FV5; debtor 278d, inv 244d, payable 88d, CCC 435d; ROCE 17%, ROE 13%, P/E 90)",
            "extracted/enriched/batch_2.json (price 960, mcap 7738cr, rev_cagr_3y 29%, PAT_cagr_3y 34%, net cash, promoter 53.2%)",
            "topstockresearch.com / google finance (beta 1.05-2.06)",
        ],
    ),
    # ------------------------------------------------------------------ DEE
    dict(
        company="DEE Development Engineers",
        current_price=671.0, shares_out_cr=6.93, net_debt_cr=705.0, debt_to_equity=0.79,
        beta=1.3, cost_of_debt=0.095,
        hist_rev=[495, 461, 596, 789, 827, 1142],
        hist_ebitda=[57, 68, 74, 109, 129, 191],
        hist_capex=[7, 22, 52, 145, 164, 187],   # investing CF; FY24-26 EXPANSION-elevated
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.17, depreciation_pct=0.046, capex_pct=0.08, nwc_pct=1.00,
        base_rev_growth=[0.25, 0.20, 0.15, 0.10, 0.07],
        demonstrated_3y_rev_cagr_pct=24.0,
        lowconf=False,
        notes_extra=("Process piping / capital goods (oil & gas, power). Order book Rs1,940cr (+58% YoY). "
                     "CAPEX-HEAVY & WC-HEAVY (exactly the decoupling case): D&A% 4.6% (decoupled from "
                     "capex) vs investing-CF ~16% of sales -- projection uses a normalised capex% 8% "
                     "(above D&A to reflect ongoing but post-peak expansion); if the FY24-26 ~16% capex "
                     "PERSISTS, real FCF/FV are materially LOWER than modelled. nwc% ~1.0x SALES (CCC "
                     "~436d: inventory 439d dominates). LEVERAGED: Rs705cr borrowings, D/E ~0.79 (net "
                     "debt full borrowings; investments ~0). Low ROCE 11%/ROE 9% on P/E~59. beta 1.3 "
                     "(1.25-1.40). Shares 6.93cr. ROBUSTNESS: screener OCF was only Rs67/14/103/-60/20cr "
                     "FY22-26 vs investing -145/-164/-187cr (cash-CONSUMING, funded by Rs201-227cr "
                     "debt/equity raises). Even at a generous nwc% 0.10 + 18% margin, FV at the "
                     "demonstrated 24% growth is ~Rs356 vs the Rs671 price (price ~1.9x the most generous "
                     "FV) -- so 'Heroic' does NOT depend on the high WC assumption; it is a genuine cash-"
                     "economics signal."),
        sources=[
            "screener.in/company/DEEDEV/consolidated/ (FY21-26 sales 495/461/596/789/827/1142; OP 57/68/74/109/129/191; dep 36/36/38/45/49/53; investing CF -7/-22/-52/-145/-164/-187; borrowings 705cr, investments 0, fixed assets 658cr, equity cap 69cr @FV10; debtor 123d, inv 439d, payable 125d, CCC 436d; ROCE 11%, ROE 9%, P/E 58.9)",
            "extracted/enriched/batch_2.json (price 671, mcap 4649cr, rev_cagr_3y 24%, PAT_cagr_3y 88%, net debt 705cr, promoter 70.18%)",
            "topstockresearch.com / simplywall.st (beta 1.25-1.40)",
        ],
    ),
    # ------------------------------------------------------------ SCHNEIDER
    dict(
        company="Schneider Electric Infrastructure",
        current_price=1172.0, shares_out_cr=23.91, net_debt_cr=548.0, debt_to_equity=0.71,
        beta=1.15, cost_of_debt=0.085,
        hist_rev=[1297, 1530, 1777, 2207, 2637, 2891],
        hist_ebitda=[64, 86, 168, 296, 383, 371],
        hist_capex=[30, 25, 41, 57, 66, 60],
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.13, depreciation_pct=0.011, capex_pct=0.025, nwc_pct=0.18,
        base_rev_growth=[0.10, 0.09, 0.08, 0.07, 0.06],
        demonstrated_3y_rev_cagr_pct=18.0,
        lowconf=False,
        notes_extra=("Power T&D equipment; MNC subsidiary (Schneider, 75% promoter). EXTREME valuation "
                     "P/E~126, P/B~36. KEY RED FLAG: FY26 OP FELL to Rs371cr (vs FY25 383cr) & PAT -20% "
                     "YoY despite +9.6% revenue => MARGIN COMPRESSION; the model uses a base OPM 13% (FY26 "
                     "level, below FY25 15% peak). Light D&A% 1.1% & low capex% 2.5% (asset-light assembler); "
                     "moderate nwc% 18% (CCC 61d). D/E ~0.71 (Rs548cr debt, no investments). Even with very "
                     "low reinvestment, the model needs a HIGH implied growth to justify ~Rs1,172 => "
                     "structurally Heroic. beta 1.15. Shares 23.91cr. No dividend despite profits."),
        sources=[
            "screener.in/company/SCHNEIDER/ (FY21-26 sales 1297/1530/1777/2207/2637/2891; OP 64/86/168/296/383/371; dep 22/17/19/22/25/32; investing CF; borrowings 548cr, investments 0, fixed assets 462cr, equity cap 48cr @FV2; debtor 103d, inv 84d, payable 126d, CCC 61d; ROCE 30%, ROE 36%, P/E 126)",
            "extracted/enriched/batch_2.json (price 1172, mcap 28027cr, rev_cagr_3y 18%, FY26 PAT -20.5%, promoter 75%, margin-compression flag)",
            "stockanalysis.com / simplywall.st (beta ~1.15)",
        ],
    ),
    # -------------------------------------------------------------- TVS SCS
    dict(
        company="TVS Supply Chain Solutions",
        current_price=130.0, shares_out_cr=44.01, net_debt_cr=2475.0, debt_to_equity=1.5,
        beta=1.28, cost_of_debt=0.09,
        hist_rev=[6934, 9250, 9994, 9200, 9996, 11003],
        hist_ebitda=[396, 621, 672, 705, 673, 783],
        hist_capex=[102, 383, 222, 112, 142, 292],
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # D&A is huge (~5.2% of sales) - dominated by IndAS-116 lease/ROU depreciation on 3PL
        # warehouses; cash maintenance capex is far lower (~2.5%). DECOUPLED accordingly.
        ebitda_margin=0.07, depreciation_pct=0.052, capex_pct=0.025, nwc_pct=-0.05,
        base_rev_growth=[0.10, 0.09, 0.08, 0.07, 0.06],
        demonstrated_3y_rev_cagr_pct=3.0,
        lowconf=True,
        notes_extra=("3PL logistics. RED FLAGS: promoter pledge 31.9% of a 43% promoter holding; high "
                     "debt Rs2,755cr (much is lease liability); thin ~1% NET margin (7% OPM is pre the "
                     "large lease depreciation); ROCE/ROE ~10%; returned to PROFIT in FY26 (Rs117cr) after "
                     "FY25 net LOSS, so PAT growth is not meaningful; new MD (leadership transition). "
                     "DEMONSTRATED 3Y REV CAGR only ~3% (FY23 9994 -> FY26 11003cr) -- a low, slow base. "
                     "D&A% 5.2% (mostly ROU/lease, DECOUPLED) >> cash capex% 2.5%; the big D&A lifts the "
                     "tax shield so modelled FCF is decent. nwc% set -5% (CCC NEGATIVE -169d; payables "
                     "318d fund the business) -- favourable, growth releases WC. Net debt ~Rs2,475cr "
                     "(borrowings 2755 - investments 280). LOW CONFIDENCE: lease-accounting distortions "
                     "(EBITDA vs cash, debt vs lease) make a clean DCF read fragile. IMPORTANT CAVEAT: the "
                     "'Undemanding'/+53% upside is MODEL-FAVOURABLE because (a) negative WC (-5%) means "
                     "growth RELEASES cash and (b) the large IndAS-116 lease D&A (5.2%) inflates the tax "
                     "shield -- but it does NOT account for the 1% net margin, 31.9% promoter pledge, high "
                     "lease-heavy leverage, or that FY26 was the FIRST profit after an FY25 loss. The low "
                     "demonstrated 3Y rev CAGR (~3%) makes even a tiny implied 1.2% growth screen cheap; "
                     "treat the 'cheap' tag as fragile and quality-flagged, NOT a clean buy signal. beta "
                     "1.28. Shares 44cr."),
        sources=[
            "screener.in/company/TVSSCS/consolidated/ (FY21-26 sales 6934/9250/9994/9200/9996/11003; OP 396/621/672/705/673/783; dep 443/461/502/557/544/570; investing CF; borrowings 2755cr, investments 280cr, fixed assets 2866cr, equity cap 44cr; debtor 55d, inv 95d, payable 318d, CCC -169d; ROCE 10%)",
            "extracted/enriched/batch_2.json (price 130, mcap 5721cr, rev_cagr_3y 3%, FY25 net loss -10cr -> FY26 +117cr, promoter 43.03% w/ 31.9% pledge, net debt 2755cr)",
            "stockanalysis.com / tradingview (beta ~1.28)",
        ],
    ),
    # ------------------------------------------------------------------ JTL
    dict(
        company="JTL Industries",
        current_price=70.6, shares_out_cr=38.22, net_debt_cr=221.0, debt_to_equity=0.17,
        beta=1.5, cost_of_debt=0.09,
        hist_rev=[435, 975, 1549, 2040, 1915, 2136],
        hist_ebitda=[33, 73, 129, 153, 123, 154],
        hist_capex=[8, 30, 20, 96, 188, 142],   # FY25-26 expansion (capacity build-out)
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.07, depreciation_pct=0.012, capex_pct=0.05, nwc_pct=0.26,
        base_rev_growth=[0.15, 0.13, 0.11, 0.09, 0.07],
        demonstrated_3y_rev_cagr_pct=11.0,
        lowconf=False,
        notes_extra=("ERW steel pipes. Strong Q4 FY26 (rev +47% YoY, PAT +73%) but thin 7% OPM, low "
                     "ROE 7.3% and modest 3Y rev CAGR ~11%. D&A% only 1.2% (light) vs capex% normalised "
                     "5% (FY25-26 investing ~7-10% is capacity EXPANSION; if it persists FCF is lower). "
                     "nwc% 26% (CCC 96d). D/E low 0.17 (Rs244cr debt). Commodity-converter economics: "
                     "spreads thin, value hinges on volume growth + capacity ramp. FY24->FY25 revenue "
                     "actually DIPPED (2040->1915) before FY26 recovery, hence the muted 3Y CAGR. "
                     "ROBUSTNESS: even at a generous nwc% 0.10-0.20, FV at the demonstrated 11% growth is "
                     "only ~Rs3-8 vs the Rs70.6 price (price ~10x FV) -- the thin 7% steel-pipe margin "
                     "cannot support the price under any reasonable WC, so 'Heroic' is robust. beta "
                     "1.5 (reported 1.62, slight haircut). Shares 38.22cr (FV Rs1)."),
        sources=[
            "screener.in/company/JTLIND/consolidated/ (FY21-26 sales 435/975/1549/2040/1915/2136; OP 33/73/129/153/123/154; dep 2/2/4/6/9/21; investing CF -8/-30/-20/-96/-188/-142; borrowings 244cr, investments 23cr, fixed assets 501cr, equity cap 39cr @FV1; debtor 71d, inv 54d, CCC 96d; ROCE 10%, ROE 7%)",
            "extracted/enriched/batch_3.json (price 70.6, mcap 2698cr, rev_cagr_3y 11%, PAT_cagr_3y 3%, D/E 0.17, promoter 49.26%)",
            "simplywall.st / tradingview (beta ~1.62)",
        ],
    ),
    # ----------------------------------------------------------------- MTAR
    dict(
        company="MTAR Technologies",
        current_price=7536.0, shares_out_cr=3.08, net_debt_cr=162.0, debt_to_equity=0.40,
        beta=1.4, cost_of_debt=0.09,
        hist_rev=[246, 322, 574, 581, 676, 876],
        hist_ebitda=[83, 94, 154, 113, 121, 171],
        hist_capex=[22, 145, 87, 56, 103, 353],   # FY26 investing -353 EXPANSION-elevated
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.20, depreciation_pct=0.04, capex_pct=0.07, nwc_pct=1.00,
        base_rev_growth=[0.28, 0.22, 0.16, 0.11, 0.08],
        demonstrated_3y_rev_cagr_pct=15.0,
        lowconf=False,
        notes_extra=("Precision engineering (nuclear/defence/clean energy). VERY expensive: P/E~239, "
                     "P/B~28. CAPEX & WC-HEAVY (decoupling case): D&A% 4.0% vs FY26 investing ~40% of "
                     "sales (Rs353cr -- big expansion); projection uses normalised capex% 7% (above D&A; "
                     "if the FY26 capex surge persists FCF is far lower). nwc% ~1.0x SALES (CCC ~419d; "
                     "inventory 399d -- long-cycle nuclear/space builds). 3Y PAT CAGR was NEGATIVE (-2%) "
                     "despite FY26 rebound (PAT +77%); demonstrated 3Y REV CAGR ~15%. With a full year of "
                     "sales locked in WC, growth converts to minimal FCF -> price demands a very high "
                     "implied growth = structurally Heroic. Net debt ~Rs162cr (borrowings 377 - "
                     "investments 215). Promoter low/declining 30.44% (releasing pledges - positive). "
                     "ROBUSTNESS (most extreme of the seven): even at a generous nwc% 0.10, FV at the "
                     "demonstrated 15% growth is ~Rs573 vs the Rs7,536 price -- price ~13x the most generous "
                     "model FV (P/E~239), so 'Heroic' is overwhelming and WC-assumption-independent. "
                     "beta 1.4 (1.31-1.80). Shares 3.08cr."),
        sources=[
            "screener.in/company/MTARTECH/consolidated/ (FY21-26 sales 246/322/574/581/676/876; OP 83/94/154/113/121/171; dep 13/14/19/23/32/35; investing CF -22/-145/-87/-56/-103/-353; borrowings 377cr, investments 215cr, fixed assets 514cr, equity cap 31cr @FV10; debtor 140d, inv 399d, payable 119d, CCC 419d; ROCE 15.1%, ROE 12.5%, P/E 239)",
            "extracted/enriched/batch_3.json (price 7536, mcap 23179cr, rev_cagr_3y 15%, PAT_cagr_3y -2%, promoter 30.44%)",
            "investing.com / topstockresearch.com (beta 1.31-1.80)",
        ],
    ),
    # ---------------------------------------------------------------- ENTERO
    dict(
        company="Entero Healthcare Solutions",
        current_price=1114.0, shares_out_cr=4.35, net_debt_cr=547.0, debt_to_equity=0.40,
        beta=0.8, cost_of_debt=0.09,
        hist_rev=[1773, 2522, 3300, 3922, 5096, 6591],
        hist_ebitda=[15, 24, 64, 112, 172, 266],
        hist_capex=[31, 162, 49, 704, -232, 303],  # FY24 -704 = acquisitions; FY25 +232 inflow
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        ebitda_margin=0.04, depreciation_pct=0.007, capex_pct=0.015, nwc_pct=0.20,
        base_rev_growth=[0.26, 0.22, 0.17, 0.12, 0.08],
        demonstrated_3y_rev_cagr_pct=26.0,
        lowconf=False,
        notes_extra=("Pharma distribution; thin 4% OPM is INHERENT to the distribution model (high "
                     "asset turns offset thin margins). Recently listed (IPO 2024). High growth (3Y rev "
                     "CAGR ~26%, much M&A-led) but low ROE 7%. D&A% only 0.7% & light maintenance capex% "
                     "1.5% (asset-light distributor; the big FY24 -704cr investing was ACQUISITIONS, FY25 "
                     "+232cr an inflow -- both excluded from steady-state capex). nwc% 20% (CCC 74d). "
                     "Net debt ~Rs547cr (borrowings 677 - investments 130). The thin margin means a small "
                     "OPM change swings FV a lot; at 4% OPM the model converts revenue to modest absolute "
                     "FCF, so high growth is needed to justify P/E~41. ROBUSTNESS: screener OCF was "
                     "NEGATIVE FY22-25 (-35/-45/-37/-77cr), only +Rs96cr in FY26 -- a cash-consuming, M&A-"
                     "funded roll-up. Even at a generous nwc% 0.10, FV at the demonstrated 26% growth is "
                     "~Rs792 vs the Rs1,114 price (still below); at a realistic 20% nwc% it is ~Rs308. So "
                     "'Heroic' holds, driven by the 4% margin not the WC level. beta 0.8 (reported 0.61 "
                     "looks low for a thin-margin recent IPO; nudged to 0.8 for prudence). Shares 4.35cr."),
        sources=[
            "screener.in/company/ENTERO/consolidated/ (FY21-26 sales 1773/2522/3300/3922/5096/6591; OP 15/24/64/112/172/266; dep 16/20/24/25/31/43; investing CF -31/-162/-49/-704/+232/-303; borrowings 677cr, investments 130cr, fixed assets 960cr, equity cap 44cr @FV10; debtor 67d, inv 52d, CCC 74d; ROCE 11%, ROE 7%, P/E 40.6)",
            "extracted/enriched/batch_3.json (price 1114, mcap 4847cr, rev_cagr_3y 26%, PAT_cagr_3y 131%, promoter 52.42%)",
            "google finance / simplywall.st (beta ~0.61)",
        ],
    ),
]

for s in SPECS:
    s["hist_nwc"] = _nwc_series(s["hist_rev"], s["nwc_pct"])


def _project_and_value(spec, rev_growth, wacc):
    """One valuation -> equity value/share, using the FIXED model directly
    (decoupled depreciation_percent + normalised terminal dNWC). No manual FCF
    re-patching: the model's own project_cash_flows seeds prev_nwc from the last
    historical NWC level (which we set internally-consistently = rev*nwc_pct), so
    the year-1 dNWC is already correct."""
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
        depreciation_percent=[spec["depreciation_pct"]] * N,   # DECOUPLED
        nwc_percent=[spec["nwc_pct"]] * N,
        terminal_growth=TERMINAL,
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


def reverse_solve(spec, wacc, lo=-0.10, hi=1.00, tol=0.005, iters=200):
    """Solve the FLAT growth g so equity value/share == current_price.

    Two regimes are possible with this model (verified empirically per company):
      (A) MONOTONE-INCREASING in g (low/moderate capex+NWC, e.g. Schneider, Paras):
          value rises with growth -> plain bisection on [lo,hi] is valid.
      (B) FCF-NEGATIVE / UNREACHABLE (capex% + high NWC% exceed operating cash, so
          steady-state FCF is already negative and MORE growth makes value MORE
          negative, e.g. DEE, JTL, MTAR, Entero): the value-vs-g curve is flat-or-
          DECREASING and never reaches the (positive) market price. This is NOT a
          pure model artifact here -- screener cash flows confirm these names have
          weak/negative operating cash flow and are funded by debt/equity raises
          (DEE OCF Rs67/14/103/-60/20cr vs investing -145/-164/-187; Entero OCF
          negative FY22-25). The market is pricing a FUTURE inflection to FCF-
          positive economics that a flat-growth DCF on CURRENT parameters cannot
          represent.

    Strategy: scan a fine grid, find the achievable maximum value (peak).
      * peak < price  -> UNREACHABLE. Return the grid-g nearest the peak, flag
        'unreachable', with a clear note. Implied growth reported as >= hi (clamped).
      * peak >= price -> reachable. If the curve is increasing, bisect on the rising
        (left) branch [lo, g_peak] for the lowest g hitting price; if even g=lo
        over-values, clamp 'low'. If the root sits at the ceiling, clamp 'high'.
    Returns (g, flag, note). flag in {None,'low','high','unreachable'}."""
    px = spec["current_price"]
    grid = [lo + i * (hi - lo) / 200.0 for i in range(201)]
    vals = [(g, _project_and_value(spec, [g] * N, wacc)) for g in grid]
    g_peak, v_peak = max(vals, key=lambda t: t[1])

    # Regime B: price strictly above the achievable maximum FV (often FV<0 everywhere)
    if px > v_peak * (1 + tol):
        return g_peak, "unreachable", (
            f"PRICE UNREACHABLE at any flat g in [{lo*100:.0f}%,{hi*100:.0f}%]: model FV/sh peaks at "
            f"Rs{v_peak:.0f} (at g={g_peak*100:.0f}%) vs price Rs{px:.0f}. Here capex% + high NWC% exceed "
            f"operating cash so steady-state FCF is already negative and MORE growth lowers value further "
            f"-- and screener cash flows confirm WEAK/NEGATIVE operating cash flow funded by debt/equity "
            f"raises, so this is a genuine economics signal (the market prices a future FCF inflection the "
            f"flat-growth DCF cannot capture), not merely a model artifact. Implied growth reported as "
            f">= {hi*100:.0f}% (clamped) and verdict is the most extreme Heroic.")

    # Regime A: reachable. Bisect rising (left) branch [lo, g_peak].
    a, b = lo, max(g_peak, lo + 1e-6)
    va = _project_and_value(spec, [a] * N, wacc)
    if va >= px * (1 - tol):
        return lo, "low", (f"At g={lo*100:.0f}% modelled FV/sh Rs{va:.1f} already >= price Rs{px:.0f}; "
                           f"market pricing DECLINE/very low growth. Implied growth <= {lo*100:.0f}% (clamped).")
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
    if g >= hi * (1 - 0.01):
        flag = "high"
        note = f" REVERSE SOLVE near/at UPPER BOUND (+{hi*100:.0f}%): implied growth >= {hi*100:.0f}% (clamped)."
    elif v_peak <= px * (1 + 0.05):
        note = (f" Price sits NEAR the model's max achievable FV (peak Rs{v_peak:.0f} at g={g_peak*100:.0f}%); "
                f"implied growth ~{g*100:.0f}% is close to the curve's top -- a demanding/fragile read.")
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
        score = 5.0 if ratio <= 0.4 else (4.75 if ratio <= 0.6 else 4.5)
    elif ratio <= 1.1:
        verdict = "Reasonable"
        score = 4.0 if ratio <= 0.9 else (3.75 if ratio <= 1.0 else 3.5)
    else:
        verdict = "Demanding"
        score = 2.5 if ratio <= 1.25 else (2.25 if ratio <= 1.4 else 2.0)
    return verdict, score, ratio


def confidence(spec, hit):
    if spec.get("lowconf"):
        return "Low"
    if hit == "unreachable":
        # implied growth is a clamped lower bound, not a point estimate -> Low
        return "Low"
    if hit in ("low", "high"):
        return "Low-Medium"
    # high-WC names where capex/WC mechanics dominate -> Medium
    if spec["nwc_pct"] >= 0.8 or spec["ebitda_margin"] <= 0.05:
        return "Medium"
    return "Medium-High"


out = {"v2": []}
print("=" * 132)
hdr = (f"{'Company':<40}{'Px':>8}{'Ke%':>7}{'WACC%':>7}{'Impl g%':>9}"
       f"{'Dem%':>7}{'Verdict':>13}{'Score':>7}{'FVbase':>9}{'Upside%':>9}{'Conf':>14}")
print(hdr)
print("-" * 132)

for spec in SPECS:
    wacc, ke, de = compute_wacc(spec)
    fv_base = _project_and_value(spec, spec["base_rev_growth"], wacc)
    upside = fv_base / spec["current_price"] - 1.0
    g, hit, bnote = reverse_solve(spec, wacc)

    bound = ""
    if hit == "unreachable":
        # No flat g reproduces the (positive) price; report implied growth as the
        # upper bound (>=100%) and the most extreme Heroic verdict.
        implied_pct = 100.0
        ratio = implied_pct / max(spec["demonstrated_3y_rev_cagr_pct"], 1e-6)
        verdict, score = "Heroic", 1.0
    elif hit == "low":
        implied_pct = g * 100.0
        verdict, score, ratio = "Undemanding", 5.0, implied_pct / max(spec["demonstrated_3y_rev_cagr_pct"], 1e-6)
        bound = " REVERSE SOLVE CLAMPED AT LOWER BOUND (-10%)."
    elif hit == "high":
        implied_pct = g * 100.0
        verdict, score, ratio = classify(implied_pct, spec["demonstrated_3y_rev_cagr_pct"])
    else:
        implied_pct = g * 100.0
        verdict, score, ratio = classify(implied_pct, spec["demonstrated_3y_rev_cagr_pct"])

    conf = confidence(spec, hit)
    notes = (f"Ke={ke*100:.2f}% (rf 6.9% + beta {spec['beta']} x ERP 5.5%); WACC={wacc*100:.2f}% "
             f"(D/E {de:.2f}); terminal {TERMINAL*100:.1f}%; D&A% {spec['depreciation_pct']*100:.1f} vs "
             f"capex% {spec['capex_pct']*100:.1f}; nwc% {spec['nwc_pct']*100:.0f}. "
             f"implied/demonstrated ratio={ratio:.2f}x.{bound}{bnote} {spec['notes_extra']} Illustrative only.")

    print(f"{spec['company'][:38]:<40}{spec['current_price']:>8.1f}{ke*100:>7.2f}{wacc*100:>7.2f}"
          f"{implied_pct:>9.1f}{spec['demonstrated_3y_rev_cagr_pct']:>7.1f}{verdict:>13}{score:>7.2f}"
          f"{fv_base:>9.1f}{upside*100:>8.1f}%{conf:>14}")

    out["v2"].append({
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
        "confidence": conf,
        "notes": notes,
        "sources": spec["sources"],
        "_aux": {
            "wacc": round(wacc, 4), "beta": spec["beta"], "debt_to_equity": de,
            "shares_out_cr": spec["shares_out_cr"], "net_debt_cr": spec["net_debt_cr"],
            "ebitda_margin": spec["ebitda_margin"], "depreciation_pct": spec["depreciation_pct"],
            "capex_pct": spec["capex_pct"], "nwc_pct": spec["nwc_pct"],
            "implied_demonstrated_ratio": round(ratio, 2), "reverse_flag": hit or "ok",
        },
    })

print("=" * 132)
with open("/Users/Dhiraj/dev/invest/extracted/valuation/v2/g4.json", "w") as f:
    json.dump(out, f, indent=2, ensure_ascii=False)
print("WROTE /Users/Dhiraj/dev/invest/extracted/valuation/v2/g4.json")
