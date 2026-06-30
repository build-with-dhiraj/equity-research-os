"""
v2 reverse-DCF + forward-DCF on the FIXED dcf_model.py.
Group g1: IGI, MSTC, Shilchar, CAMS, Ajax, Sharda Cropchem, IKS, Tinna.

Fixed-model behaviour relied upon:
- depreciation_percent decoupled from capex_percent (set ~ historical D&A/rev).
- terminal value normalises dNWC so equity/share is MONOTONIC increasing in
  flat revenue growth g -> a plain bisection reverse-solve is valid.

All figures in Rs crore. Shares in CRORE. Illustrative only.
"""
import sys
sys.path.insert(0, "/Users/Dhiraj/.claude/skills/creating-financial-models")
from dcf_model import DCFModel

RF = 0.069
ERP = 0.055
TERMINAL = 0.045
PROJ_YEARS = 5
TAX = 0.25


def build(co):
    """Construct a configured (assumptions+WACC) model for company dict `co`
    at a given FLAT revenue growth g via the returned closure."""
    m = DCFModel(co["company"])
    m.set_historical_financials(
        revenue=co["rev_hist"],
        ebitda=[r * co["ebitda_margin"] for r in co["rev_hist"]],
        capex=[r * co["capex_pct"] for r in co["rev_hist"]],
        nwc=[r * co["nwc_pct"] for r in co["rev_hist"]],
        years=co["years"],
    )
    beta = co["beta"]
    # debt_to_equity for WACC weighting: use a small positive number when net cash
    # (still gives ~Ke-dominated WACC); use provided D/E otherwise.
    dte = co.get("debt_to_equity", 0.0)
    m.calculate_wacc(
        risk_free_rate=RF,
        beta=beta,
        market_premium=ERP,
        cost_of_debt=co.get("cost_of_debt", 0.09),
        debt_to_equity=dte,
        tax_rate=TAX,
    )
    return m


def equity_per_share_at_g(co, g):
    """Equity fair value per share holding margins/capex/dep/nwc fixed, revenue
    growth FLAT at g across all projection years."""
    m = build(co)
    m.set_assumptions(
        projection_years=PROJ_YEARS,
        revenue_growth=[g] * PROJ_YEARS,
        ebitda_margin=[co["ebitda_margin"]] * PROJ_YEARS,
        tax_rate=TAX,
        capex_percent=[co["capex_pct"]] * PROJ_YEARS,
        depreciation_percent=[co["dep_pct"]] * PROJ_YEARS,
        nwc_percent=[co["nwc_pct"]] * PROJ_YEARS,
        terminal_growth=TERMINAL,
    )
    m.project_cash_flows()
    m.calculate_enterprise_value(terminal_method="growth")
    eq = m.calculate_equity_value(net_debt=co["net_debt"], shares_outstanding=co["shares_cr"])
    return eq["value_per_share"], m.wacc_components["wacc"], m.wacc_components["cost_of_equity"]


def reverse_solve(co):
    """Bisection on flat g in [-0.10, 0.80] so per-share == price.
    Monotone increasing => standard bisection."""
    lo, hi = -0.10, 0.80
    price = co["price"]
    vlo, _, _ = equity_per_share_at_g(co, lo)
    vhi, wacc, ke = equity_per_share_at_g(co, hi)
    # Clamp / unreachable handling
    if vhi < price:
        return hi, wacc, ke, True  # hit upper bound
    if vlo > price:
        return lo, wacc, ke, True  # below lower bound (very cheap)
    for _ in range(80):
        mid = (lo + hi) / 2
        vmid, wacc, ke = equity_per_share_at_g(co, mid)
        if vmid < price:
            lo = mid
        else:
            hi = mid
    g = (lo + hi) / 2
    return g, wacc, ke, False


def verdict(implied, demonstrated):
    """Ratio-based verdict with absolute >30% sustained -> Heroic gate."""
    if demonstrated <= 0:
        ratio = float("inf")
    else:
        ratio = implied / demonstrated
    if implied > 0.30:
        # heroic gate, but if ratio is benign (<1.1) keep at the top of heroic band
        v = "Heroic"
        if ratio <= 1.1:
            score = 1.5
        elif ratio <= 1.5:
            score = 1.25
        else:
            score = 1.0
        return v, score, ratio
    if ratio <= 0.8:
        return "Undemanding", 4.75, ratio
    if ratio <= 1.1:
        return "Reasonable", 3.75, ratio
    if ratio <= 1.5:
        return "Demanding", 2.25, ratio
    return "Heroic", 1.25, ratio


# ---------------------------------------------------------------------------
# Company inputs (Rs cr; shares in CRORE). Historical revenue oldest->newest.
# dep_pct = D&A/rev (decoupled). capex_pct = recent/normalised capex/rev.
# ---------------------------------------------------------------------------
COMPANIES = [
    {
        "company": "International Gemmological Institute (IGI)",
        "rev_hist": [491, 639, 1053, 1229],         # Dec FY22-FY25 (CY)
        "years": [2022, 2023, 2024, 2025],
        "ebitda_margin": 0.60,                       # normalised vs ~73% TTM OPM
        "dep_pct": 0.02,                             # asset-light certification labs
        "capex_pct": 0.03,
        "nwc_pct": 0.10,
        "shares_cr": 43.26,
        "net_debt": -130.0,                          # net cash (cash 273 - debt 143)
        "price": 368.0,
        "beta": 1.10,
        "cost_of_debt": 0.09,
        "debt_to_equity": 0.009,
        "demonstrated_pct": 36.0,                    # FY22 491 -> FY25 1229
        "conf": "Med",
    },
    {
        "company": "MSTC Limited",
        "rev_hist": [316, 311, 370],                 # NEW asset-light e-auction base FY24-FY26
        "years": [2024, 2025, 2026],
        "ebitda_margin": 0.55,                        # ~59% OPM, slight haircut
        "dep_pct": 0.01,                              # asset-light PSU platform
        "capex_pct": 0.01,
        "nwc_pct": 0.02,                              # minimal WC for e-auction; commission model
        "shares_cr": 7.04,
        "net_debt": -233.0,                           # net cash (cash ~378 - borrow 145)
        "price": 512.0,
        "beta": 1.00,
        "cost_of_debt": 0.09,
        "debt_to_equity": 0.040,
        "demonstrated_pct": 8.0,                      # forward e-auction base (3Y trailing is NEGATIVE)
        "conf": "Med",
    },
    {
        "company": "Shilchar Technologies Ltd",
        "rev_hist": [280, 397, 623, 652],             # FY23-FY26
        "years": [2023, 2024, 2025, 2026],
        "ebitda_margin": 0.29,
        "dep_pct": 0.02,
        "capex_pct": 0.04,                            # capacity expansion to 14000 MVA
        "nwc_pct": 0.15,
        "shares_cr": 1.144,
        "net_debt": -246.0,                           # net cash (cash 44 + ST inv 202)
        "price": 4069.0,
        "beta": 1.15,
        "cost_of_debt": 0.09,
        "debt_to_equity": 0.0,
        "demonstrated_pct": 32.0,                     # FY23 280 -> FY26 652
        "conf": "Med",
    },
    {
        "company": "Computer Age Management Services (CAMS)",
        "rev_hist": [972, 1290, 1422, 1516],          # FY23-FY26
        "years": [2023, 2024, 2025, 2026],
        "ebitda_margin": 0.43,
        "dep_pct": 0.05,                              # MF RTA platform/software amort
        "capex_pct": 0.10,                            # FY26 elevated; normalised
        "nwc_pct": 0.05,
        "shares_cr": 24.80,                           # mktcap 18872 / price 761 (see note re split)
        "net_debt": -382.0,                           # conservative; ~ -1250 incl other liquid
        "price": 761.0,
        "beta": 0.85,
        "cost_of_debt": 0.09,
        "debt_to_equity": 0.060,
        "demonstrated_pct": 16.0,                     # FY23 972 -> FY26 1516
        "conf": "Med",
    },
    {
        "company": "Ajax Engineering",
        "rev_hist": [1151, 1741, 2074, 2103],         # FY23-FY26 (approx FY24 1741)
        "years": [2023, 2024, 2025, 2026],
        "ebitda_margin": 0.135,
        "dep_pct": 0.015,
        "capex_pct": 0.02,
        "nwc_pct": 0.15,                              # ~21 days CCC + inventory; estimate
        "shares_cr": 11.44,
        "net_debt": -1120.8,                          # net cash (~16% of mcap)
        "price": 602.0,
        "beta": 1.10,
        "cost_of_debt": 0.09,
        "debt_to_equity": 0.0,
        "demonstrated_pct": 22.0,                     # FY23 1151 -> FY26 2103
        "conf": "Med",
    },
    {
        "company": "Sharda Cropchem",
        "rev_hist": [3613, 3225, 4320, 5268],         # FY23-FY26 (FY24 trough ~3225)
        "years": [2023, 2024, 2025, 2026],
        "ebitda_margin": 0.20,
        "dep_pct": 0.07,                              # heavy product-registration amortisation
        "capex_pct": 0.09,                            # registrations capitalised (intangible capex)
        "nwc_pct": 0.30,                              # working-capital heavy distributor
        "shares_cr": 9.02,
        "net_debt": -702.0,                           # net cash, debt-free
        "price": 893.0,
        "beta": 1.00,
        "cost_of_debt": 0.09,
        "debt_to_equity": 0.0,
        "demonstrated_pct": 9.0,                      # 3Y CAGR (cyclical; FY25 was trough base)
        "conf": "Med",
    },
    {
        "company": "Inventurus Knowledge Solutions (IKS Health)",
        "rev_hist": [1638, 1882, 2664, 3194],         # FY23-FY26 (FY24 inflated by acq)
        "years": [2023, 2024, 2025, 2026],
        "ebitda_margin": 0.34,
        "dep_pct": 0.03,
        "capex_pct": 0.03,                            # asset-light RCM/IT
        "nwc_pct": 0.05,
        "shares_cr": 17.17,
        "net_debt": 742.0,                            # net debt (borrow 856 - inv 114)
        "price": 1659.0,
        "beta": 1.10,
        "cost_of_debt": 0.09,
        "debt_to_equity": 0.48,
        "demonstrated_pct": 20.0,                     # ORGANIC (3Y reported 46% acq-distorted)
        "conf": "Med",
    },
    {
        "company": "Tinna Rubber and Infrastructure Ltd",
        "rev_hist": [294, 363, 505, 546],             # FY23-FY26 (approx FY23 294, FY24 363)
        "years": [2023, 2024, 2025, 2026],
        "ebitda_margin": 0.17,
        "dep_pct": 0.04,                              # ~ true D&A on Rs249cr net block
        "capex_pct": 0.07,                            # STEADY-STATE/maintenance (reported is expansion-elevated ~19%)
        "nwc_pct": 0.17,                              # CCC ~64 days
        "shares_cr": 1.8,
        "net_debt": 95.0,                             # net debt (borrow 129 - inv 34)
        "price": 870.0,
        "beta": 1.00,
        "cost_of_debt": 0.09,
        "debt_to_equity": 0.42,
        "demonstrated_pct": 23.0,                     # 3Y CAGR
        "conf": "Med",
    },
]


def run():
    out = {"v2": []}
    for co in COMPANIES:
        g, wacc, ke, clamped = reverse_solve(co)
        # forward DCF at demonstrated growth rate
        fv_base, _, _ = equity_per_share_at_g(co, co["demonstrated_pct"] / 100.0)
        upside = fv_base / co["price"] - 1.0
        v, score, ratio = verdict(g, co["demonstrated_pct"] / 100.0)
        clamp_note = ""
        if clamped and g >= 0.80:
            # report ~80 clamped
            g = 0.80
            vps_at_cap, _, _ = equity_per_share_at_g(co, 0.80)
            clamp_note = (f" REVERSE SOLVE HIT UPPER BOUND (+80%): at g=80% model FV/sh "
                          f"Rs{vps_at_cap:.0f} still < price Rs{co['price']:.0f}; implied growth >=80% (clamped).")
        notes = (
            f"Ke={ke*100:.2f}% (rf 6.9% + beta {co['beta']} x ERP 5.5%); WACC={wacc*100:.2f}%; "
            f"terminal 4.5%; 5y; dep%={co['dep_pct']*100:.1f} vs capex%={co['capex_pct']*100:.1f}. "
            f"implied/demonstrated ratio={ratio:.2f}x. "
            f"FWD DCF at demonstrated {co['demonstrated_pct']:.0f}% -> FV/sh Rs{fv_base:.0f} (upside {upside*100:+.1f}%)."
            + clamp_note
        )
        rec = {
            "company": co["company"],
            "method": "reverseDCF",
            "current_price": round(co["price"], 2),
            "discount_rate_ke": round(ke, 4),
            "implied_growth_pct": round(g * 100, 1),
            "demonstrated_growth_pct": round(co["demonstrated_pct"], 1),
            "verdict": v,
            "valuation_score_1to5": score,
            "fair_value_base": round(fv_base, 2),
            "upside_pct": round(upside * 100, 1),
            "confidence": co["conf"],
            "notes": notes,
            "sources": [
                f"screener.in/company (FY P&L, balance sheet, shares); extracted/enriched batch hint",
                "extracted/valuation reverse_A.json / dcf_IKS.json / dcf_TINNARUBR.json (prior inputs, pre-fix model)",
            ],
        }
        out["v2"].append(rec)
        print(f"{co['company'][:34]:34s} implied={g*100:6.1f}%  demo={co['demonstrated_pct']:5.1f}%  "
              f"{v:12s} score={score:4.2f}  FVbase=Rs{fv_base:8.1f}  up={upside*100:+7.1f}%  Ke={ke*100:.2f}%"
              + ("  [CLAMPED]" if clamp_note else ""))
    import json
    with open("/Users/Dhiraj/dev/invest/extracted/valuation/v2/g1.json", "w") as f:
        json.dump(out, f, indent=2)
    print("\nWrote /Users/Dhiraj/dev/invest/extracted/valuation/v2/g1.json")


if __name__ == "__main__":
    run()
