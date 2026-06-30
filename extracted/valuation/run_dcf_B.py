#!/usr/bin/env python3
"""
DCF valuations for 3 Indian listed companies using the installed
creating-financial-models skill (DCFModel).

Money in Rs crore; shares in crore => value_per_share in Rs.
All inputs pulled fresh from screener.in (fallback moneycontrol/tickertape/
investor presentations). Reasoned estimates are labelled in the JSON caveats.
"""
import sys, json, copy
sys.path.insert(0, "/Users/Dhiraj/.claude/skills/creating-financial-models")
from dcf_model import DCFModel


def taper(start, terminal, years, cap=0.30):
    """Linear taper of growth from `start` toward `terminal` over `years`,
    capped each year at `cap`."""
    out = []
    for i in range(years):
        g = start + (terminal - start) * (i / (years - 1))
        out.append(round(min(g, cap), 4))
    return out


def build(spec, rev_growth, terminal_growth, wacc_override=None):
    """Build one DCF run; returns (ev_results, equity_results, model)."""
    m = DCFModel(spec["company"])
    yrs = len(spec["hist_rev"])
    m.set_historical_financials(
        revenue=spec["hist_rev"],
        ebitda=spec["hist_ebitda"],
        capex=spec["hist_capex"],
        nwc=spec["hist_nwc"],
        years=spec["hist_years"],
    )
    n = 5
    m.set_assumptions(
        projection_years=n,
        revenue_growth=rev_growth,
        ebitda_margin=[spec["ebitda_margin"]] * n,
        tax_rate=0.25,
        capex_percent=[spec["capex_pct"]] * n,
        nwc_percent=[spec["nwc_pct"]] * n,
        terminal_growth=terminal_growth,
    )
    wacc = m.calculate_wacc(
        risk_free_rate=0.069,
        beta=spec["beta"],
        market_premium=0.075,
        cost_of_debt=spec["cost_of_debt"],
        debt_to_equity=spec["debt_to_equity"],
    )
    if wacc_override is not None:
        m.wacc_components["wacc"] = wacc_override
    p = m.project_cash_flows()
    # --- Correct the skill's hardcoded NWC seed artifact ---------------------
    # dcf_model.project_cash_flows seeds prev_nwc = last_revenue * 0.10, which
    # injects a spurious one-time year-1 dNWC whenever the true nwc_percent != 10%
    # (dominant for Sharda at 35%). We re-anchor prev_nwc to the ACTUAL latest
    # historical NWC level and recompute dNWC + FCF with the model's own formula.
    # depreciation = revenue * capex_percent (per the skill); capex cancels it.
    prev_nwc = spec["hist_nwc"][-1]
    for i in range(n):
        rev = p["revenue"][i]
        dep = rev * spec["capex_pct"]
        nwc_level = rev * spec["nwc_pct"]
        dnwc = nwc_level - prev_nwc
        p["nwc_change"][i] = dnwc
        p["fcf"][i] = p["nopat"][i] + dep - p["capex"][i] - dnwc
        prev_nwc = nwc_level
    m.projections = p
    # ------------------------------------------------------------------------
    ev = m.calculate_enterprise_value(terminal_method="growth")
    eq = m.calculate_equity_value(
        net_debt=spec["net_debt"], shares_outstanding=spec["shares_out_cr"]
    )
    return ev, eq, m, m.wacc_components["wacc"]


def sensitivity_grid(spec, base_rev_growth):
    """WACC (rows) x terminal growth (cols {4,4.5,5,5.5%}) -> fair value/share."""
    tg_list = [0.04, 0.045, 0.05, 0.055]
    # base wacc first to anchor the rows
    _, _, _, base_wacc = build(spec, base_rev_growth, 0.05)
    wacc_list = [round(base_wacc + d, 4) for d in (-0.01, 0.0, 0.01, 0.015)]
    grid = {}
    for w in wacc_list:
        row = {}
        for tg in tg_list:
            ev, eq, _, _ = build(spec, base_rev_growth, tg, wacc_override=w)
            row[f"{tg*100:.1f}%"] = round(eq["value_per_share"], 1)
        grid[f"{w*100:.2f}%"] = row
    return grid, base_wacc


# ---------------------------------------------------------------------------
# Company specs. Sources tracked per company in `data_sources`.
# hist_* are FY history (Rs cr). ebitda_margin/capex_pct/nwc_pct are the
# forward base-case ratios used in projection.
# ---------------------------------------------------------------------------
specs = {
    "CAMS": {
        "company": "Computer Age Management Services (CAMS)",
        "current_price": 761.0,
        "shares_out_cr": 24.8,            # 18,872cr mcap / 761
        "net_debt": -382.0,               # net cash: borrowings 64 - investments 446 (conservative; excl ~871cr other liquid assets)
        "hist_years": [2023, 2024, 2025, 2026],
        "hist_rev": [972.0, 1137.0, 1422.0, 1516.0],
        "hist_ebitda": [421.0, 505.0, 652.0, 683.0],
        "hist_capex": [150.0, 188.0, 132.0, 270.0],   # FY26 elevated (tech/property build)
        "hist_nwc": [97.0, 114.0, 142.0, 152.0],      # ~10% of revenue (RTA, asset-light)
        "ebitda_margin": 0.45,            # FY26 actual 45%
        "capex_pct": 0.10,                # normalized vs FY26 spike (~6-8% recurring + buffer)
        "nwc_pct": 0.10,
        "beta": 0.85,                     # ASSUMED (low-beta financial-infra/RTA), noted
        "cost_of_debt": 0.085,            # ASSUMED ~8.5%
        "debt_to_equity": 0.06,           # screener D/E
        "rev_cagr_3y": 0.16,
    },
    "AJAXENGG": {
        "company": "Ajax Engineering",
        "current_price": 602.0,
        "shares_out_cr": 11.43,           # 6,884cr mcap / 602
        "net_debt": -1120.8,              # net cash Rs 1,120.8cr (FY26), debt ~2cr
        "hist_years": [2023, 2024, 2025, 2026],
        "hist_rev": [1151.0, 1741.0, 2074.0, 2103.0],
        "hist_ebitda": [171.0, 278.0, 270.0, 266.0],
        "hist_capex": [40.0, 60.0, 65.0, 63.0],        # est ~3% of sales (manufacturer, capex-light), labelled
        "hist_nwc": [69.0, 104.0, 124.0, 121.0],       # NWC days fell to 21 in FY26; ~6% of sales
        "ebitda_margin": 0.135,           # normalize 13-13.5% (post emission-norm transition)
        "capex_pct": 0.03,                # ESTIMATE ~3% of sales
        "nwc_pct": 0.06,                  # ESTIMATE (NWC days ~21, low)
        "beta": 1.1,                      # ASSUMED 1.1 (recently-listed cyclical capital-goods), noted
        "cost_of_debt": 0.09,             # ASSUMED ~9% (near debt-free)
        "debt_to_equity": 0.0,
        "rev_cagr_3y": 0.22,
    },
    "SHARDACROP": {
        "company": "Sharda Cropchem",
        "current_price": 893.0,
        "shares_out_cr": 9.02,            # 8,054cr mcap / 893
        "net_debt": -702.0,               # net cash Rs ~702cr (cash+bank+liquid invts, FY26); debt-free
        "hist_years": [2023, 2024, 2025, 2026],
        "hist_rev": [4045.0, 3163.0, 4320.0, 5268.0],
        "hist_ebitda": [659.0, 303.0, 615.0, 1076.0],
        "hist_capex": [350.0, 393.0, 496.0, 513.0],    # incl capitalized product-registration intangibles (material)
        "hist_nwc": [1416.0, 1107.0, 1512.0, 1844.0],  # ~127 WC days => ~35% of sales (working-capital heavy)
        "ebitda_margin": 0.18,            # FY26 actual 20% elevated; normalize to ~18% (cyclical)
        "capex_pct": 0.10,                # ~10% of sales (registration capex continues)
        "nwc_pct": 0.35,                  # ~127 WC days
        "beta": 1.1,                      # ASSUMED 1.1 (cyclical global agrochem), noted
        "cost_of_debt": 0.09,             # ASSUMED ~9% (debt-free)
        "debt_to_equity": 0.0,
        "rev_cagr_3y": 0.09,
    },
}

# Forward base-case growth tapers (start -> terminal), capped 30%.
# Start chosen from recent momentum, not just trailing CAGR (see caveats).
growth_starts = {
    "CAMS": 0.11,        # ~mid of 3Y 16% CAGR and recent ~7% momentum
    "AJAXENGG": 0.12,    # recovery from flat FY25-26 (3Y CAGR 22% but momentum flat)
    "SHARDACROP": 0.10,  # 3Y CAGR 9%; normalize after blowout FY26
}

data_sources = {
    "CAMS": [
        "screener.in/company/CAMS/consolidated/ (price 761, mcap 18872cr, FY23-26 sales/EBITDA, capex, borrowings 64cr, investments 446cr)",
        "enriched/batch_4.json (price, PAT, net cash, ROCE/ROE, Q4 FY26)",
    ],
    "AJAXENGG": [
        "screener.in/company/AJAXENGG/ (price/mcap; detailed financials gated)",
        "FY26 results coverage: revenue 2103cr, EBITDA 266cr/12.6%, net cash 1120.8cr, NWC 21 days (realtynmore.com, constructionworld.in)",
        "equitymaster/IPO data: FY22 763cr, FY23 1151cr/EBITDA 171, FY24 1741cr/EBITDA 278",
        "enriched/batch_1.json (price 602, mcap 6884, PAT, debt-free, promoter 80%)",
    ],
    "SHARDACROP": [
        "screener.in/company/SHARDACROP/consolidated/ (price 893, mcap 8054cr, FY23-26 sales/EBITDA, capex, WC 127 days)",
        "FY26 investor presentation/press: net cash ~702cr, equity 3137cr (agrospectrumindia.com, investywise.com)",
        "enriched/batch_2.json (price, PAT +124%, net cash, zero pledge)",
    ],
}

caveats = {
    "CAMS": (
        "Asset-light MF RTA; DCF appropriate. Net cash shown conservatively as -382cr "
        "(investments 446 less borrowings 64); incl ~871cr other liquid assets net cash is ~1,250cr "
        "(would raise FV ~Rs35/sh). beta 0.85 ASSUMED (low-beta financial infra). cost_of_debt 8.5% ASSUMED. "
        "FY26 capex (270cr) elevated vs ~130-190cr run-rate; base capex% normalized to 10%. "
        "EBITDA margin held at FY26 45%. Model depreciation=capex assumption applies."
    ),
    "AJAXENGG": (
        "Recently-listed cyclical capital-goods (SLCM leader ~73.5% share). Revenue FLAT FY25->FY26 "
        "(emission-norm transition); 3Y CAGR 22% overstates current momentum, so base start set to 12%. "
        "EBITDA margin normalized to 13.5% (FY26 12.6%, historically 15-16%). "
        "capex% (3%) and nwc% (6%) are ESTIMATES (screener financials gated; NWC days ~21 reported). "
        "beta 1.1 ASSUMED, cost_of_debt 9% ASSUMED. Net cash 1,120.8cr is large vs 6,884cr mcap (~16%)."
    ),
    "SHARDACROP": (
        "Asset-light registration-led agrochem but WORKING-CAPITAL & REGISTRATION-CAPEX HEAVY "
        "(WC ~127 days => nwc% 35%; capex ~10% incl capitalized intangibles) — these depress FCF materially, "
        "so DCF FV sits below a simple PE read. FY26 was a cyclical PEAK (PAT +124%, OPM 20%); margin "
        "normalized to 18% and growth to 10% (3Y CAGR 9%). Cash figure 702cr (full liquid position) vs "
        "screener's narrower 'investments' 361cr — using 702cr; lower figure trims FV ~Rs38/sh. "
        "beta 1.1 ASSUMED, cost_of_debt 9% ASSUMED. Inherently cyclical to global agrochem pricing."
    ),
}


def run_one(key):
    spec = specs[key]
    n = 5
    start = growth_starts[key]
    base_rg = taper(start, 0.05, n)
    # base
    ev_b, eq_b, m_b, wacc = build(spec, base_rg, 0.05)
    # bear: rev growth -5pp, terminal 0.04, wacc +1.5pp
    bear_rg = taper(max(start - 0.05, 0.0), 0.04, n)
    ev_be, eq_be, _, _ = build(spec, bear_rg, 0.04, wacc_override=wacc + 0.015)
    # bull: rev growth +5pp, terminal 0.055, wacc -1pp
    bull_rg = taper(start + 0.05, 0.055, n)
    ev_bu, eq_bu, _, _ = build(spec, bull_rg, 0.055, wacc_override=wacc - 0.01)

    grid, _ = sensitivity_grid(spec, base_rg)

    fv_base = round(eq_b["value_per_share"], 1)
    fv_bear = round(eq_be["value_per_share"], 1)
    fv_bull = round(eq_bu["value_per_share"], 1)
    upside = round(fv_base / spec["current_price"] - 1, 4)

    # sanity: fair value should be within ~10x of price
    ratio = fv_base / spec["current_price"]
    sanity = "OK" if 0.1 <= ratio <= 10 else f"WARN ratio={ratio:.2f}"

    sens_note = (
        f"WACC x terminal-growth grid (FV Rs/share). "
        f"Base WACC {wacc*100:.2f}%, terminal 5.0% -> FV Rs{fv_base}. "
        f"Grid: {json.dumps(grid)} | sanity:{sanity}"
    )

    return {
        "company": spec["company"],
        "current_price": spec["current_price"],
        "shares_out_cr": spec["shares_out_cr"],
        "net_debt_cr": spec["net_debt"],
        "wacc": round(wacc, 4),
        "assumptions": {
            "rev_growth": base_rg,
            "ebitda_margin": spec["ebitda_margin"],
            "capex_pct": spec["capex_pct"],
            "nwc_pct": spec["nwc_pct"],
            "terminal_growth": 0.05,
            "beta": spec["beta"],
            "cost_of_debt": spec["cost_of_debt"],
        },
        "ev_cr": round(ev_b["enterprise_value"], 1),
        "equity_value_cr": round(eq_b["equity_value"], 1),
        "fair_value_base": fv_base,
        "fair_value_bear": fv_bear,
        "fair_value_bull": fv_bull,
        "upside_pct_base": upside,
        "terminal_pct_of_ev": round(ev_b["terminal_percent"], 1),
        "sensitivity_note": sens_note,
        "data_sources": data_sources[key],
        "caveats": caveats[key],
    }


out = {"valuations": [run_one(k) for k in ["CAMS", "AJAXENGG", "SHARDACROP"]]}

with open("/Users/Dhiraj/dev/invest/extracted/valuation/dcf_B.json", "w") as f:
    json.dump(out, f, indent=2)

# console report
print("=" * 92)
hdr = f"{'Company':<42}{'Px':>7}{'BaseFV':>9}{'Bear-Bull':>16}{'Upside':>9}{'WACC':>8}{'Term%EV':>9}"
print(hdr)
print("-" * 92)
for v in out["valuations"]:
    name = v["company"][:40]
    rng = f"{v['fair_value_bear']:.0f}-{v['fair_value_bull']:.0f}"
    print(f"{name:<42}{v['current_price']:>7.0f}{v['fair_value_base']:>9.0f}"
          f"{rng:>16}{v['upside_pct_base']*100:>8.1f}%{v['wacc']*100:>7.1f}%"
          f"{v['terminal_pct_of_ev']:>8.1f}%")
print("=" * 92)
for v in out["valuations"]:
    print(f"\n[{v['company']}]  base rev_growth taper={v['assumptions']['rev_growth']}, "
          f"EBITDA margin={v['assumptions']['ebitda_margin']*100:.1f}%, "
          f"capex%={v['assumptions']['capex_pct']*100:.1f}, nwc%={v['assumptions']['nwc_pct']*100:.1f}, "
          f"beta={v['assumptions']['beta']}, EV={v['ev_cr']:.0f}cr, equity={v['equity_value_cr']:.0f}cr")
print("\nWrote /Users/Dhiraj/dev/invest/extracted/valuation/dcf_B.json")
