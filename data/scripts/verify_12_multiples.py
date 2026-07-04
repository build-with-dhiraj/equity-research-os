"""Cross-check P/E, P/S, EV/Sales for 12 tickers via yfinance STATEMENTS (not .info ratios)."""
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import json
import time
import yfinance as yf

TICKERS = {
    "CIPLA": "CIPLA.NS",
    "UNIPARTS": "UNIPARTS.NS",
    "SAILIFE": "SAILIFE.NS",
    "V2RETAIL": "V2RETAIL.NS",
    "TTKPRESTIG": "TTKPRESTIG.NS",
    "IRCTC": "IRCTC.NS",
    "GRWRHITECH": "GRWRHITECH.NS",
    "ZOMATO": "ETERNAL.NS",
    "RELAXO": "RELAXO.NS",
    "TINNA": "TINNARUBR.NS",
    "BIOCON": "BIOCON.NS",
    "ENTERO": "ENTERO.NS",
}
CR = 1e7  # 1 crore = 10 million


def ttm_from_quarterly(df, row_names):
    if df is None or df.empty:
        return None
    for rn in row_names:
        if rn in df.index:
            vals = df.loc[rn].dropna()
            if len(vals) >= 4:
                return float(vals.iloc[:4].sum())
            elif len(vals) > 0:
                return float(vals.sum())  # partial
    return None


def bs_val(df, row_names):
    if df is None or df.empty:
        return None
    for rn in row_names:
        if rn in df.index:
            v = df.loc[rn].dropna()
            if len(v) > 0:
                return float(v.iloc[0])
    return None


out = {}
for tk, sym in TICKERS.items():
    rec = {"symbol": sym}
    try:
        t = yf.Ticker(sym)
        info = {}
        try:
            info = t.info or {}
        except Exception:
            pass
        mcap = info.get("marketCap")
        price = info.get("currentPrice") or info.get("regularMarketPrice")
        shares = info.get("sharesOutstanding")
        if not mcap and price and shares:
            mcap = price * shares

        qf = None
        qbs = None
        try:
            qf = t.quarterly_financials
        except Exception:
            pass
        try:
            qbs = t.quarterly_balance_sheet
        except Exception:
            pass

        ttm_rev = ttm_from_quarterly(qf, ["Total Revenue", "Operating Revenue"])
        ttm_ni = ttm_from_quarterly(qf, ["Net Income", "Net Income Common Stockholders", "Net Income Continuous Operations"])

        debt = bs_val(qbs, ["Total Debt"])
        if debt is None:
            ltd = bs_val(qbs, ["Long Term Debt"]) or 0
            std = bs_val(qbs, ["Current Debt", "Short Long Term Debt"]) or 0
            debt = ltd + std if (ltd or std) else None
        cash = bs_val(qbs, ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"])

        mcap_cr = (mcap / CR) if mcap else None
        rev_cr = (ttm_rev / CR) if ttm_rev else None
        ni_cr = (ttm_ni / CR) if ttm_ni else None
        debt_cr = (debt / CR) if debt else None
        cash_cr = (cash / CR) if cash else None

        pe = (mcap / ttm_ni) if (mcap and ttm_ni and ttm_ni > 0) else None
        ps = (mcap / ttm_rev) if (mcap and ttm_rev and ttm_rev > 0) else None
        evs = None
        if mcap and ttm_rev and ttm_rev > 0:
            ev = mcap + (debt or 0) - (cash or 0)
            evs = ev / ttm_rev

        def r1(x):
            return round(x, 1) if x is not None else None

        rec.update({
            "mcap_cr": r1(mcap_cr), "rev_ttm_cr": r1(rev_cr), "ni_ttm_cr": r1(ni_cr),
            "debt_cr": r1(debt_cr), "cash_cr": r1(cash_cr),
            "pe": r1(pe), "ps": r1(ps), "evs": r1(evs), "price": price,
        })
        print(f"{tk}: mcap={r1(mcap_cr)}cr rev_ttm={r1(rev_cr)}cr ni_ttm={r1(ni_cr)}cr "
              f"debt={r1(debt_cr)}cr cash={r1(cash_cr)}cr | PE={r1(pe)} PS={r1(ps)} EVS={r1(evs)} price={price}")
    except Exception as e:
        rec["error"] = str(e)
        print(f"{tk}: ERROR {e}")
    out[tk] = rec
    time.sleep(0.4)

with open(SCRIPTS_DIR / "verify_12_out.json", "w") as f:
    json.dump(out, f, indent=2)
print("WROTE verify_12_out.json")
