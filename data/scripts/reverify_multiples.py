"""Deep re-verify multiples from yfinance STATEMENTS (not .info ratios)."""
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import time, json
import yfinance as yf

TICKERS = ["RAIN", "IRIS", "PARADEEP", "ALIVUS", "CGRAPHICS", "COALINDIA", "ALTIUS", "HCG"]
# symbol overrides
SYM = {t: f"{t}.NS" for t in TICKERS}

def ttm_from_quarterly(df, row_names):
    if df is None or df.empty:
        return None
    for rn in row_names:
        if rn in df.index:
            vals = df.loc[rn].dropna()
            if len(vals) >= 4:
                return float(vals.iloc[:4].sum())
            elif len(vals) > 0:
                # annualize partial? no - just sum available, flag
                return float(vals.iloc[:min(4,len(vals))].sum())
    return None

def latest_bs(df, row_names):
    if df is None or df.empty:
        return None
    for rn in row_names:
        if rn in df.index:
            vals = df.loc[rn].dropna()
            if len(vals) > 0:
                return float(vals.iloc[0])
    return None

out = {}
for t in TICKERS:
    sym = SYM[t]
    rec = {"symbol": sym}
    try:
        tk = yf.Ticker(sym)
        info = {}
        try:
            info = tk.info or {}
        except Exception as e:
            rec["info_err"] = str(e)[:80]
        qf = None; qbs = None
        try:
            qf = tk.quarterly_financials
        except Exception as e:
            rec["qf_err"] = str(e)[:80]
        try:
            qbs = tk.balance_sheet
        except Exception as e:
            rec["bs_err"] = str(e)[:80]

        ttm_rev = ttm_from_quarterly(qf, ["Total Revenue", "Operating Revenue"])
        ttm_ni = ttm_from_quarterly(qf, ["Net Income", "Net Income Common Stockholders", "Net Income Continuous Operations"])

        # n quarters available
        nq = 0
        if qf is not None and not qf.empty and "Total Revenue" in qf.index:
            nq = int(qf.loc["Total Revenue"].dropna().shape[0])
        rec["n_quarters"] = nq

        debt = latest_bs(qbs, ["Total Debt"])
        if debt is None:
            ltd = latest_bs(qbs, ["Long Term Debt"]) or 0
            std = latest_bs(qbs, ["Current Debt", "Short Long Term Debt", "Other Current Borrowings"]) or 0
            debt = (ltd + std) if (ltd or std) else None
        cash = latest_bs(qbs, ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments", "Cash"])

        mcap = info.get("marketCap")
        price = info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
        shares = info.get("sharesOutstanding")
        if mcap is None and price and shares:
            mcap = price * shares

        rec["ttm_rev_cr"] = round(ttm_rev/1e7, 1) if ttm_rev else None
        rec["ttm_ni_cr"] = round(ttm_ni/1e7, 1) if ttm_ni else None
        rec["debt_cr"] = round(debt/1e7, 1) if debt else None
        rec["cash_cr"] = round(cash/1e7, 1) if cash else None
        rec["mcap_cr"] = round(mcap/1e7, 1) if mcap else None
        rec["price"] = price

        pe = ps = evs = None
        if mcap and ttm_ni and ttm_ni > 0:
            pe = round(mcap / ttm_ni, 1)
        if mcap and ttm_rev and ttm_rev > 0:
            ps = round(mcap / ttm_rev, 1)
        if mcap and ttm_rev and ttm_rev > 0:
            ev = mcap + (debt or 0) - (cash or 0)
            evs = round(ev / ttm_rev, 1)
        rec["PE"] = pe
        rec["PS"] = ps
        rec["EVS"] = evs
    except Exception as e:
        rec["fatal"] = str(e)[:120]
    out[t] = rec
    print(json.dumps({t: rec}))
    time.sleep(0.4)

print("=====FINAL=====")
print(json.dumps(out, indent=2))
