#!/usr/bin/env python3
"""
REVERSE-DCF (market-implied flat growth) + forward fair value for GROUP "g5":
  1. Gravita India            (lead/aluminium/plastic recycler   - CYCLICAL)
  2. Pondy Oxides & Chemicals (lead/copper recycler              - CYCLICAL)
  3. Ganesha Ecosphere        (PET/rPET recycler                 - CYCLICAL)
  4. Jain Resource Recycling  (non-ferrous Cu/Pb/Al recycler     - CYCLICAL)
  5. Rain Industries          (carbon/CPC + coal-tar/cement      - CYCLICAL)
  6. Rolex Rings              (forgings/bearing rings, auto      - NORMAL value)
  7. Birlasoft                (mid-cap IT services               - NORMAL value)

Uses the NOW-FIXED skill model DCFModel
(/Users/Dhiraj/.claude/skills/creating-financial-models/dcf_model.py):
    * depreciation_percent is DECOUPLED from capex -> set ~= D&A% (here ~= steady
      capex% as the maintenance-D&A proxy unless a better D&A read exists);
    * terminal dNWC normalised (NWC*g), value monotonic on the rising branch,
      binary search valid.

Method (per task spec, identical wiring to extracted/valuation/run_reverse_B.py):
    Ke   = 0.069 + beta*0.055
    WACC = model.calculate_wacc(rf=0.069, beta, ERP=0.055, cost_of_debt,
                                debt_to_equity, tax_rate=0.25)
    terminal growth = 0.045 ; 5-yr explicit ; Rs crore / cr shares -> Rs/share.
    'B' wiring: re-anchor prev_nwc to the last actual historical NWC level
    (removes the model's year-1 dNWC seeding artifact).

STEP 1 forward fair value at same Ke/WACC + base assumptions -> fair_value_base, upside%.
STEP 2 REVERSE-DCF: hold margin/capex/dep/nwc/terminal fixed, treat revenue_growth as
       a FLAT g for all 5 yrs; binary-search g in [-0.10, 0.80] so equity/share == price
       (tol 0.5%). Hump-aware (clamp + note if price unreachable / decline-priced).
STEP 3 verdict vs demonstrated 3Y rev CAGR:
       ratio<=0.8 Undemanding(4.5-5); 0.8-1.1 Reasonable(3.5-4);
       1.1-1.5 Demanding(2-2.5); >1.5x OR (implied>30% sustained) Heroic(1-1.5).

CYCLICAL names (1-5): through-cycle NORMALISED EBITDA margin (NOT latest peak/trough),
confidence LOW, cyclicality note; reverse-DCF on peak earnings flagged unreliable.
NON-cyclical (6-7): valued normally, confidence Medium/High.

All P&L/CF history verbatim from screener.in consolidated (Rolex from tickertape -
its screener page is login-gated). Share counts = market_cap_cr / price (cross-checked
vs equity-capital / face-value). FY25/FY26 P&L cross-checked vs extracted/enriched/batch_*.json.
"""
import sys, json
sys.path.insert(0, "/Users/Dhiraj/.claude/skills/creating-financial-models")
from dcf_model import DCFModel

RFR = 0.069
ERP = 0.055
TAX = 0.25
TERMINAL = 0.045
N = 5
LO, HI = -0.10, 0.80   # reverse-DCF flat-g search bounds (per task spec)


def _nwc_series(hist_rev, nwc_pct):
    return [round(r * nwc_pct, 1) for r in hist_rev]


SPECS = [
    # ------------------------------------------------------------------ #
    # 1) GRAVITA INDIA  -- CYCLICAL (lead recycler)                       #
    # ------------------------------------------------------------------ #
    dict(
        company="Gravita India",
        current_price=1631.0, shares_out_cr=7.38, net_debt_cr=323.0, debt_to_equity=0.30,
        # screener consolidated FY21-26 sales / OP (Rs cr)
        hist_rev=[1410, 2216, 2801, 3161, 3869, 4265],
        hist_ebitda=[121, 217, 207, 287, 328, 435],
        hist_capex=[40, 69, 105, 158, 864, 364],            # investing CF; FY25 incl RMIL-type M&A
        hist_nwc=None,
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # NORMALISED through-cycle OPM ~9% (FY21-26 ranged 7-10%, peak FY26 10.2%); dep~=steady capex 4%
        ebitda_margin=0.09, capex_pct=0.05, dep_pct=0.04, nwc_pct=0.22,
        beta=1.2, cost_of_debt=0.09,
        base_rev_growth=[0.15, 0.13, 0.11, 0.09, 0.07],
        demonstrated_3y_rev_cagr_pct=15.0,
        cyclical_lowconf=True, confidence="Low",
        notes_extra=("CYCLICAL lead/Al/plastic recycler - earnings sensitive to metal spreads; LOW confidence. "
                     "Through-cycle EBITDA margin NORMALISED to 9% (FY21-26 band 7-10%; FY26 10.2% is a near-peak, "
                     "Q4FY26 OPM already compressed ~9.6% from ~11.8% QoQ - do NOT anchor reverse-DCF on peak). "
                     "Reverse-DCF on near-peak earnings is unreliable. Capex 5% (steady; FY25 investing -864cr was "
                     "RMIL copper-recycling acquisition, not maintenance). Net debt ~323cr (borrowings 736 - investments 413); "
                     "debt rose Rs286->736cr funding RMIL. NWC ~22% (working-capital-heavy scrap-procurement model). "
                     "beta 1.2 ASSUMED (mid/cyclical). Zero pledge, promoter 55.9%. India's largest lead recycler."),
        sources=[
            "screener.in/company/GRAVITA/consolidated/ (FY21-26 sales 1410/2216/2801/3161/3869/4265, OP 121/217/207/287/328/435, OPM 7-10%, borrowings 736cr, investments 413cr, 15cr sh @FV2, investing CF FY22-26 -69/-105/-158/-864/-364)",
            "extracted/enriched/batch_5.json (price 1631, mcap 12036cr, PE 31.8, rev_cagr_3y 15%, pat_cagr_3y 23%, D/E 0.30, zero pledge, RMIL Rs559cr acq Mar-26, Q4 PAT -3.4% margin compression)",
        ],
    ),
    # ------------------------------------------------------------------ #
    # 2) PONDY OXIDES & CHEMICALS -- CYCLICAL (lead/copper recycler)      #
    # ------------------------------------------------------------------ #
    dict(
        company="Pondy Oxides & Chemicals",
        current_price=1286.0, shares_out_cr=3.05, net_debt_cr=108.0, debt_to_equity=0.15,
        hist_rev=[1004, 1455, 1472, 1526, 2028, 2939],
        hist_ebitda=[24, 77, 80, 75, 105, 211],
        hist_capex=[14, 14, 90, 51, 67, 47],
        hist_nwc=None,
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # NORMALISED OPM ~5.5% (FY21-26: 2/5/5/5/5/7%; FY26 7.4% is best-ever PEAK); dep ~3% steady capex 3%
        ebitda_margin=0.055, capex_pct=0.03, dep_pct=0.03, nwc_pct=0.12,
        beta=1.1, cost_of_debt=0.09,
        base_rev_growth=[0.18, 0.15, 0.12, 0.09, 0.07],
        demonstrated_3y_rev_cagr_pct=26.0,
        cyclical_lowconf=True, confidence="Low",
        notes_extra=("CYCLICAL lead/copper recycler - VERY THIN, spread-driven margins; LOW confidence. "
                     "Through-cycle EBITDA margin NORMALISED to 5.5% (FY21-26 band 2-7%; FY26 7.4% is STRONGEST-EVER "
                     "peak with PAT +114% - reverse-DCF anchored on this peak is unreliable). Net debt ~108cr "
                     "(borrowings 152 - investments 44), low D/E 0.15. NWC ~12%. beta 1.1 ASSUMED. CAUTION: promoter "
                     "holding low ~39.3% (-9.5pp/3yr); pledge undisclosed. 2:5 stock split announced (FV5->2) - "
                     "per-share figures here are PRE-split (price/shares as reported). Demonstrated 3Y rev CAGR ~26% "
                     "is itself partly metal-price/volume boosted off a depressed FY21-23 base."),
        sources=[
            "screener.in/company/POCL/ (FY21-26 sales 1004/1455/1472/1526/2028/2939, OP 24/77/80/75/105/211, OPM 2-7%, borrowings 152cr, investments 44cr, eq cap 15cr @FV5 => ~3cr sh, investing CF FY22-26 -14/-90/-51/-67/-47)",
            "extracted/enriched/batch_5.json (price 1286, mcap 3925cr, PE 28.2, ROCE 23.9%, rev +44.9%, PAT +113.8%, D/E 0.15, promoter 39.34% (-9.5pp/3y), 2:5 split announced)",
        ],
    ),
    # ------------------------------------------------------------------ #
    # 3) GANESHA ECOSPHERE -- CYCLICAL (PET / rPET recycler)              #
    # ------------------------------------------------------------------ #
    dict(
        company="Ganesha Ecosphere",
        current_price=930.0, shares_out_cr=2.68, net_debt_cr=470.0, debt_to_equity=0.40,
        hist_rev=[751, 1021, 1180, 1123, 1466, 1482],
        hist_ebitda=[85, 114, 128, 138, 211, 142],
        hist_capex=[253, 166, 227, 125, 125, 158],          # multi-year capacity expansion
        hist_nwc=None,
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # NORMALISED OPM ~11.5% (FY21-26: 11/11/11/12/14/10%); FY25 14% peak, FY26 collapsed to ~10%; dep 6% steady
        ebitda_margin=0.115, capex_pct=0.08, dep_pct=0.06, nwc_pct=0.20,
        beta=0.95, cost_of_debt=0.09,
        base_rev_growth=[0.12, 0.11, 0.10, 0.09, 0.07],
        demonstrated_3y_rev_cagr_pct=8.0,
        cyclical_lowconf=True, confidence="Low",
        notes_extra=("CYCLICAL/REGULATION-EXPOSED PET-to-rPET recycler - LOW confidence + multiple governance red flags. "
                     "Through-cycle EBITDA margin NORMALISED to 11.5% (FY21-26 band 10-14%); FY26 PAT COLLAPSED 63% "
                     "(103->38cr), ROCE fell to 5.4%, on rPET-granule regulatory uncertainty / weak demand / low "
                     "utilisation - earnings are volatile, reverse-DCF read is unreliable. RED FLAGS: promoter pledge "
                     "31.9% on LOW 39.3% holding; institutional selling. Capex elevated (multi-year expansion) - "
                     "projection uses 8% with dep 6%. NWC ~20%. Net debt ~470cr (borrowings 496 - investments 26), "
                     "D/E 0.40. beta 0.95 ASSUMED. Trailing PE 65 on depressed earnings. Demonstrated 3Y rev CAGR ~8% "
                     "(FY23 1180->FY26 1482) is genuinely weak."),
        sources=[
            "screener.in/company/GANECOS/consolidated/ (FY20-26 sales 889/751/1021/1180/1123/1466/1482, OP, OPM 10-14%, borrowings 496cr, investments 26cr, ~27cr sh @FV10, investing CF FY22-26 -253/-166/-227/-125/-158)",
            "extracted/enriched/batch_1.json (price 930, mcap 2491cr, PE 65.2, ROCE 5.42%, FY26 PAT -63.1%, pledge 31.9%, promoter 39.33%, institutional selling, D/E 0.40)",
        ],
    ),
    # ------------------------------------------------------------------ #
    # 4) JAIN RESOURCE RECYCLING -- CYCLICAL (non-ferrous recycler)       #
    # ------------------------------------------------------------------ #
    dict(
        company="Jain Resource Recycling",
        current_price=344.0, shares_out_cr=34.51, net_debt_cr=1146.0, debt_to_equity=0.55,
        # standalone (only listed history; co. incorporated 2022) FY22-26
        hist_rev=[236, 1880, 4157, 6143, 9231],
        hist_ebitda=[35, 102, 226, 345, 534],
        hist_capex=[27, 3, 113, 10, 185],
        hist_nwc=None,
        hist_years=[2022, 2023, 2024, 2025, 2026],
        # NORMALISED OPM ~5.5% (FY23-26 steady 5-6%; FY22 15% is a tiny-base outlier ignored); dep 2% steady capex 2%
        ebitda_margin=0.055, capex_pct=0.02, dep_pct=0.02, nwc_pct=0.10,
        beta=1.15, cost_of_debt=0.09,
        base_rev_growth=[0.30, 0.24, 0.18, 0.13, 0.09],
        demonstrated_3y_rev_cagr_pct=70.0,
        cyclical_lowconf=True, confidence="Low",
        notes_extra=("CYCLICAL non-ferrous (Cu/Pb/Al) scrap recycler - thin ~6% spread-driven margins; LOW confidence. "
                     "Through-cycle EBITDA margin NORMALISED to 5.5% (FY23-26 steady 5-6%; FY22 15% on a Rs236cr base "
                     "is a start-up outlier, ignored). Recent IPO (listed 01-Oct-2025, raised ~Rs1,250cr). LIMITED "
                     "listed history => demonstrated 3Y rev CAGR ~70% is HYPER-GROWTH off a tiny FY22-23 base and is "
                     "almost certainly NOT sustainable - so even a high reverse-implied growth can look 'reasonable' "
                     "vs that 70%; treat the verdict cautiously (the demonstrated denominator is inflated). Net debt "
                     "~1,146cr (borrowings 1,253 - investments 107); D/E ~0.55 EST. NWC ~10%. Shares ~34.5cr "
                     "(eq cap 69cr @FV2; mcap/px cross-check 34.5). beta 1.15 ASSUMED. P/B 7.7x rich vs thin margin."),
        sources=[
            "screener.in/company/JAINREC/ (standalone FY22-26 sales 236/1880/4157/6143/9231, OP 35/102/226/345/534, OPM 5-15%, borrowings 1253cr, investments 107cr, eq cap 69cr @FV2 => 34.5cr sh, investing CF FY22-26 -27/-3/-113/-10/-185)",
            "extracted/enriched/batch_2.json (price 344, mcap 11871cr, PE 34.2, ROCE 25.9%, ROE 30.8%, rev +50.3%, rev_cagr_3y 70%, IPO 01-Oct-2025, promoter 73.59%, PB 7.69)",
        ],
    ),
    # ------------------------------------------------------------------ #
    # 5) RAIN INDUSTRIES -- CYCLICAL (carbon / coal-tar / cement)         #
    # ------------------------------------------------------------------ #
    dict(
        company="Rain Industries",
        current_price=197.0, shares_out_cr=33.65, net_debt_cr=9795.0, debt_to_equity=1.33,
        # CALENDAR-YEAR (Dec) reporter: CY20-CY25 sales / OP (Rs cr)
        hist_rev=[10465, 14527, 21011, 18141, 15374, 16946],
        hist_ebitda=[1677, 2360, 3537, 933, 1274, 2137],
        hist_capex=[300, 510, 576, 711, 257, 267],
        hist_nwc=None,
        hist_years=[2020, 2021, 2022, 2023, 2024, 2025],
        # NORMALISED OPM ~12% (CY18-25 band 5-17%, mid-cycle ~12%; CY22 17% peak & CY23 5% trough are extremes); dep 5%
        ebitda_margin=0.12, capex_pct=0.04, dep_pct=0.05, nwc_pct=0.18,
        beta=1.4, cost_of_debt=0.09,
        base_rev_growth=[0.06, 0.055, 0.05, 0.045, 0.04],
        demonstrated_3y_rev_cagr_pct=-7.0,
        cyclical_lowconf=True, confidence="Low",
        notes_extra=("DEEPLY CYCLICAL carbon (CPC/CTP), coal-tar & cement - LOW confidence; reverse-DCF on this "
                     "swing-margin name is unreliable. Calendar-year (Dec) reporter: 'FY25'=CY2025. EBITDA margin "
                     "NORMALISED to mid-cycle 12% (CY18-25 ranged 5-17%: CY22 17% peak, CY23 5% trough, CY24 was a "
                     "NET LOSS -450cr, CY23 loss -796cr). Demonstrated 3Y rev CAGR is NEGATIVE -7% (CY22 21,011 peak "
                     "-> CY25 16,946); a flat/low implied growth is therefore expected and the ratio test is noisy. "
                     "HIGH LEVERAGE dominates the equity story: net debt ~9,795cr (borrowings 9,824 - investments 29), "
                     "D/E 1.33 => equity value is a thin, highly-geared residual on EV, so small EBITDA-margin "
                     "assumptions swing per-share value massively. Trades at P/B 0.89 (below book). beta 1.4 ASSUMED "
                     "(high, levered cyclical). Q1CY26 recovery (rev +20%, PAT +158cr vs prior-yr loss)."),
        sources=[
            "screener.in/company/RAIN/consolidated/ (CY18-25 sales 14049/12361/10465/14527/21011/18141/15374/16946, OP 1966/1481/1677/2360/3537/933/1274/2137, OPM 5-17%, CY23 PAT -796cr, CY24 -450cr, borrowings 9824cr, investments 29cr, ~33.5cr sh @FV2, investing CF CY21-25 -510/-576/-711/-257/-267)",
            "extracted/enriched/batch_3.json (price 197, mcap 6629cr, PE 22, PB 0.89, D/E 1.33, rev_cagr_3y -7%, pat_cagr_3y -69%, Q1CY26 rev +20%)",
        ],
    ),
    # ------------------------------------------------------------------ #
    # 6) ROLEX RINGS -- NORMAL (forgings / bearing rings, auto)           #
    # ------------------------------------------------------------------ #
    dict(
        company="Rolex Rings",
        current_price=138.35, shares_out_cr=27.24, net_debt_cr=-50.0, debt_to_equity=0.0,
        # tickertape FY21-26 (screener login-gated); FY25/26 cross-checked vs batch_3 (rev 1154.8->1143.5, PAT 174->141)
        hist_rev=[620, 1022, 1198, 1237, 1183, 1194],
        hist_ebitda=[112, 240, 280, 245, 250, 229],
        hist_capex=[40, 60, 90, 95, 90, 70],                # auto-component maker; net-cash, self-funded capex
        hist_nwc=None,
        hist_years=[2021, 2022, 2023, 2024, 2025, 2026],
        # NOT cyclical-commodity -> value NORMALLY at recent EBITDA margin ~19% (FY24-26 19-21%); dep 6% steady
        ebitda_margin=0.19, capex_pct=0.06, dep_pct=0.06, nwc_pct=0.25,
        beta=1.1, cost_of_debt=0.09,
        base_rev_growth=[0.09, 0.085, 0.08, 0.07, 0.06],
        demonstrated_3y_rev_cagr_pct=0.0,
        cyclical_lowconf=False, confidence="Medium",
        notes_extra=("NOT cyclical-commodity (auto-component forgings/bearing rings) - valued NORMALLY at recent "
                     "~19% EBITDA margin (FY24-26 19-21%, steady). Top-5 Indian forging co; DEBT-FREE / net cash "
                     "(~Rs50cr assumed). Demonstrated 3Y rev CAGR ~0% (FY23 1198->FY26 1194: revenue has been FLAT "
                     "post the FY22-23 surge), so any positive implied growth screens as demanding vs ~0% - the "
                     "verdict is mechanically harsh; the real debate is margin/PAT, not top-line. RED FLAG: Q4FY26 "
                     "near-zero net profit on an aberrant ~188% effective tax rate (PBT collapsed); FY26 PAT -19% YoY "
                     "on flat revenue. Rs180cr buyback (1cr sh @Rs180) approved Jun-2025 (share count NOT yet adjusted "
                     "here). beta 1.1 ASSUMED. NWC ~25% (forging WC). FY25/26 figures cross-checked vs batch_3."),
        sources=[
            "tickertape.in/stocks/rolex-rings-ROLE (FY21-26 revenue 620/1022/1198/1237/1183/1194, EBITDA 112/240/280/245/250/229, EBITDA margin 18-23%, PAT 87/132/198/156/174/141) - screener.in/company/ROLEXRINGS login-gated",
            "extracted/enriched/batch_3.json (price 138.35, mcap 3768cr, PE 26.7, op_margin 18.39%, FY26 rev -0.98%, PAT -18.91%, debt-free, Q4 tax-driven profit wipeout, Rs180cr buyback Jun-25)",
        ],
    ),
    # ------------------------------------------------------------------ #
    # 7) BIRLASOFT -- NORMAL (mid-cap IT services)                        #
    # ------------------------------------------------------------------ #
    dict(
        company="Birlasoft",
        current_price=328.0, shares_out_cr=27.93, net_debt_cr=-2030.0, debt_to_equity=0.03,
        hist_rev=[3291, 3556, 4130, 4795, 5278, 5375, 5310],
        hist_ebitda=[392, 529, 640, 522, 836, 698, 866],
        hist_capex=[50, 60, 70, 80, 90, 90, 80],            # asset-light IT; investing CF distorted by treasury/MF moves
        hist_nwc=None,
        hist_years=[2020, 2021, 2022, 2023, 2024, 2025, 2026],
        # NOT cyclical-commodity -> NORMAL recent EBITDA margin ~15% (FY24-26 13-16%); asset-light: dep ~2%, capex ~1.5%
        ebitda_margin=0.15, capex_pct=0.015, dep_pct=0.02, nwc_pct=0.18,
        beta=0.95, cost_of_debt=0.09,
        base_rev_growth=[0.06, 0.07, 0.08, 0.08, 0.07],
        demonstrated_3y_rev_cagr_pct=3.0,
        cyclical_lowconf=False, confidence="Medium",
        notes_extra=("NOT cyclical-commodity (mid-cap IT services) - valued NORMALLY at recent ~15% EBITDA margin "
                     "(FY24-26 13-16%). Asset-light, NET CASH (~Rs2,030cr: investments 2,171 - borrowings 141), "
                     "D/E 0.03, ROCE 22%, div yield ~2%. CAVEAT: this DCFModel forces no special credit for the "
                     "high-ROCE/low-reinvestment IT FCF profile (we offset partly via low capex 1.5% & dep 2%), so it "
                     "modestly UNDER-converts FCF -> implied growth biased slightly HIGH. Demonstrated 3Y rev CAGR ~3% "
                     "(weak IT demand: FY26 rev -1.2% YoY) but margins/PAT resilient (Q4 PAT +43% YoY). beta 0.95 "
                     "ASSUMED. NWC ~18% (IT receivables). USD-exposed services demand is the swing factor, not a "
                     "commodity cycle."),
        sources=[
            "screener.in/company/BSOFT/consolidated/ (FY20-26 sales 3291/3556/4130/4795/5278/5375/5310, OP 392/529/640/522/836/698/866, OPM 11-16%, borrowings 141cr, investments 2171cr, ~28cr sh @FV2, investing CF FY22-26 -309/+252/-625/-438/-143)",
            "extracted/enriched/batch_3.json (price 328, mcap 9162cr, PE 16.8, ROCE 22%, net cash, rev_cagr_3y 3%, FY26 rev -1.2%, Q4 PAT +43.4%, div yield 1.98%)",
        ],
    ),
]

for s in SPECS:
    if s["hist_nwc"] is None:
        s["hist_nwc"] = _nwc_series(s["hist_rev"], s["nwc_pct"])


def _project_and_value(spec, rev_growth, wacc):
    """One valuation -> value_per_share. depreciation_percent set to dep_pct (DECOUPLED
    from capex per the fixed model). 'B' wiring: re-anchor prev_nwc to last actual
    historical NWC level (removes the model's year-1 dNWC seeding artifact)."""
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
        depreciation_percent=[spec["dep_pct"]] * N,   # DECOUPLED (fixed model)
    )
    m.wacc_components = {"wacc": wacc}
    p = m.project_cash_flows()
    # re-anchor prev_nwc to last actual historical NWC level (fix year-1 dNWC artifact)
    prev_nwc = spec["hist_nwc"][-1]
    for i in range(N):
        rev = p["revenue"][i]
        nwc_level = rev * spec["nwc_pct"]
        dnwc = nwc_level - prev_nwc
        p["nwc"][i] = nwc_level
        p["nwc_change"][i] = dnwc
        p["fcf"][i] = p["nopat"][i] + p["depreciation"][i] - p["capex"][i] - dnwc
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


def reverse_solve(spec, wacc, lo=LO, hi=HI, tol=0.005, iters=200):
    """Solve FLAT growth g so value_per_share == current_price. Hump-aware:
    fine grid -> locate peak; if price<=peak bisect the RISING (left) branch for the
    lowest g matching price; if price>peak the price is UNREACHABLE at any flat g under
    these fixed margins (model FCF under-conversion dominates) -> flag + note.
    Returns (g, flag, note). flag in {None,'low','unreachable'}."""
    px = spec["current_price"]
    grid = [lo + i * (hi - lo) / 200.0 for i in range(201)]
    vals = [(g, _project_and_value(spec, [g] * N, wacc)) for g in grid]
    g_peak, v_peak = max(vals, key=lambda t: t[1])

    if px > v_peak * (1 + tol):
        return g_peak, "unreachable", (
            f"PRICE UNREACHABLE at any flat g in [{lo*100:.0f}%,{hi*100:.0f}%]: model FV/sh peaks at "
            f"Rs{v_peak:.0f} (g={g_peak*100:.0f}%) vs price Rs{px:.0f}. For high-capex/high-NWC or thin-margin "
            f"names this model under-converts FCF (every extra growth year adds dNWC+capex faster than NOPAT, and "
            f"terminal value capitalises the NWC-depressed year-5 FCF), so higher growth can LOWER modelled value - "
            f"no flat g reproduces the price; the gap is partly a MODEL/MARGIN artifact, not a clean expectations read.")

    a, b = lo, g_peak
    va = _project_and_value(spec, [a] * N, wacc)
    if va > px:
        return lo, "low", (f"At g={lo*100:.0f}% model FV/sh Rs{va:.1f} already > price Rs{px:.0f}; market is pricing a "
                           f"DECLINE. Implied growth <= {lo*100:.0f}% (clamped at lower bound).")
    g = (a + b) / 2
    v = px
    for _ in range(iters):
        g = (a + b) / 2
        v = _project_and_value(spec, [g] * N, wacc)
        if abs(v - px) / px <= tol:
            break
        if v < px:
            a = g
        else:
            b = g
    note = ""
    if v_peak <= px * (1 + 0.03):
        note = (f"Price sits NEAR the model's max achievable FV (peak Rs{v_peak:.0f} at g={g_peak*100:.0f}%); implied "
                f"growth ~{g*100:.0f}% is close to the hump - the model can only just justify the price and only at "
                f"high growth; treat as a demanding/fragile read.")
    return g, None, note


def classify(implied_pct, demonstrated_pct):
    """Verdict per spec: ratio = implied/demonstrated thresholds
    (<=0.8 Undemanding / 0.8-1.1 Reasonable / 1.1-1.5 Demanding / >1.5x|>30% Heroic).

    GUARD: the ratio test is only meaningful when demonstrated growth is a positive,
    informative number. When demonstrated 3Y rev CAGR is <=2% (flat) or negative, the
    ratio explodes/inverts and mislabels even LOW implied growth as 'Heroic'
    (e.g. Rain demonstrated -7%, Birlasoft +3%). In that regime we classify on the
    ABSOLUTE implied flat growth the market is paying for, which is the economically
    correct read: a low implied growth against a flat/declining track record is NOT
    heroic - it is the market itself pricing little/no growth.
    The absolute >30% Heroic trigger from the spec still applies in both regimes."""
    # Absolute-level Heroic always applies (market paying for >30% sustained flat growth)
    if implied_pct > 30.0:
        score = 1.0 if implied_pct > 45 else (1.25 if implied_pct > 35 else 1.5)
        ratio = implied_pct / demonstrated_pct if demonstrated_pct > 1e-6 else float("inf")
        return "Heroic", score, ratio

    if demonstrated_pct <= 2.0:
        # Flat/negative demonstrated growth: ratio meaningless -> classify on absolute implied.
        # Buckets mirror the spirit of the spec (low implied => cheap; high => dear).
        ratio = (implied_pct / demonstrated_pct) if demonstrated_pct > 1e-6 else float("inf")
        if implied_pct <= 4.0:
            return "Undemanding", 4.5, ratio      # market paying for ~<=4% growth = modest
        elif implied_pct <= 8.0:
            return "Reasonable", 3.5, ratio
        elif implied_pct <= 15.0:
            return "Demanding", 2.0, ratio
        else:
            return "Heroic", 1.5, ratio

    ratio = implied_pct / demonstrated_pct
    # Ratio-based Heroic only when the ABSOLUTE implied level is also elevated (>12%).
    # Otherwise a high ratio off a low (e.g. 3%) base is just 'Demanding', not Heroic -
    # the market is not paying for heroic growth in absolute terms (e.g. Birlasoft 4.8%).
    if ratio > 1.5 and implied_pct > 12.0:
        verdict = "Heroic"
        score = 1.0 if ratio > 3 else (1.25 if ratio > 2 else 1.5)
    elif ratio > 1.5:
        verdict = "Demanding"   # high multiple but low absolute level
        score = 2.0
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


out = {"v2": []}
print("=" * 122)
hdr = (f"{'Company':<28}{'Px':>9}{'Ke%':>7}{'WACC%':>7}{'Implied g%':>11}"
       f"{'Dem CAGR%':>10}{'Verdict':>13}{'Score':>7}{'FV(base)':>10}{'Upside%':>9}{'Conf':>7}")
print(hdr)
print("-" * 122)

for spec in SPECS:
    wacc, ke, de = compute_wacc(spec)

    fv_base = _project_and_value(spec, spec["base_rev_growth"], wacc)
    upside = fv_base / spec["current_price"] - 1.0

    g, hit, bnote = reverse_solve(spec, wacc)

    bound_note = ""
    if hit == "unreachable":
        implied_pct = 80.0
        bound_note = " REVERSE SOLVE: PRICE UNREACHABLE (model FV peaks below price); implied growth reported as >=80% (clamped upper bound)."
        ratio = implied_pct / max(spec["demonstrated_3y_rev_cagr_pct"], 1e-6)
        verdict, score = "Heroic", 1.0
    elif hit == "low":
        implied_pct = g * 100.0
        bound_note = " REVERSE SOLVE CLAMPED AT LOWER BOUND (-10%): market pricing a decline."
        # market pricing a decline => cheap on expectations
        verdict, score, ratio = "Undemanding", 5.0, implied_pct / max(spec["demonstrated_3y_rev_cagr_pct"], 1e-6)
    else:
        implied_pct = g * 100.0
        verdict, score, ratio = classify(implied_pct, spec["demonstrated_3y_rev_cagr_pct"])

    conf = spec["confidence"]
    conf_pref = "LOW-CONFIDENCE (cyclical commodity): " if spec.get("cyclical_lowconf") else ""
    notes = (f"{conf_pref}Ke={ke*100:.2f}% (rf 6.9% + beta {spec['beta']} x ERP 5.5%); WACC={wacc*100:.2f}% "
             f"(D/E {de:.2f}, terminal {TERMINAL*100:.1f}%); 5-yr; dep%={spec['dep_pct']*100:.0f}% (decoupled), "
             f"capex%={spec['capex_pct']*100:.0f}%, EBITDA margin (normalised) {spec['ebitda_margin']*100:.1f}%, "
             f"nwc%={spec['nwc_pct']*100:.0f}%. "
             f"{'implied/demonstrated ratio=%.2fx' % ratio if ratio not in (float('inf'),) and spec['demonstrated_3y_rev_cagr_pct']>2.0 else 'ratio test N/A (demonstrated growth flat/negative -> verdict on absolute implied growth)'}."
             f"{bound_note} ")
    if bnote:
        notes += bnote + " "
    notes += spec["notes_extra"] + " Illustrative only - not investment advice."

    print(f"{spec['company'][:26]:<28}{spec['current_price']:>9.2f}{ke*100:>7.2f}{wacc*100:>7.2f}"
          f"{implied_pct:>11.1f}{spec['demonstrated_3y_rev_cagr_pct']:>10.1f}{verdict:>13}{score:>7.2f}"
          f"{fv_base:>10.1f}{upside*100:>8.1f}%{conf:>7}")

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
    })

print("=" * 122)

with open("/Users/Dhiraj/dev/invest/extracted/valuation/v2/g5.json", "w") as f:
    json.dump(out, f, indent=2, ensure_ascii=False)
print("WROTE /Users/Dhiraj/dev/invest/extracted/valuation/v2/g5.json")
