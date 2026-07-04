#!/usr/bin/env python3
"""TTM multiples from yfinance STATEMENTS (not .info ratios) for verification."""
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

TICKERS = ["SHILCTECH","JTLIND","MRF","INDIGOPNTS","E2E","LEMONTREE",
           "HCLTECH","ADVENZYMES","INTELLECT","ROLEXRINGS","SANSERA","INDGN"]

def ttm_sum(df, row_names):
    if df is None or df.empty:
        return None
    for rn in row_names:
        if rn in df.index:
            vals = df.loc[rn].dropna()
            if len(vals) >= 4:
                return float(vals.iloc[:4].sum())
            elif len(vals) > 0:
                # scale partial to annual estimate? No - just return what we have flagged
                return None
    return None

def bs_val(bs, row_names):
    if bs is None or bs.empty:
        return None
    col = bs.columns[0]
    for rn in row_names:
        if rn in bs.index:
            v = bs.loc[rn, col]
            if v == v and v is not None:
                return float(v)
    return None

out = {}
for tk in TICKERS:
    sym = tk + ".NS"
    rec = {"symbol": sym}
    try:
        t = yf.Ticker(sym)
        info = {}
        try: info = t.info or {}
        except Exception as e: rec["info_err"] = str(e)[:80]
        qf = None; qis = None; bs = None
        try: qf = t.quarterly_income_stmt
        except Exception: pass
        try: bs = t.balance_sheet
        except Exception: pass

        ttm_rev = ttm_sum(qf, ["Total Revenue","TotalRevenue"])
        ttm_ni = ttm_sum(qf, ["Net Income","NetIncome","Net Income Common Stockholders"])
        total_debt = bs_val(bs, ["Total Debt"])
        if total_debt is None:
            ltd = bs_val(bs, ["Long Term Debt"]) or 0
            std = bs_val(bs, ["Current Debt","Short Term Debt","Current Debt And Capital Lease Obligation"]) or 0
            total_debt = (ltd + std) if (ltd or std) else None
        cash = bs_val(bs, ["Cash And Cash Equivalents","Cash Cash Equivalents And Short Term Investments","Cash And Cash Equivalents And Short Term Investments"])
        mcap = info.get("marketCap")
        price = info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
        shares = info.get("sharesOutstanding")
        if not mcap and price and shares:
            mcap = price * shares

        rec.update({
            "mcap": mcap, "price": price, "shares": shares,
            "ttm_rev": ttm_rev, "ttm_ni": ttm_ni,
            "total_debt": total_debt, "cash": cash,
        })
        if mcap and ttm_ni and ttm_ni > 0:
            rec["pe"] = round(mcap/ttm_ni, 1)
        if mcap and ttm_rev and ttm_rev > 0:
            rec["ps"] = round(mcap/ttm_rev, 1)
        if mcap and ttm_rev and ttm_rev > 0:
            ev = mcap + (total_debt or 0) - (cash or 0)
            rec["evs"] = round(ev/ttm_rev, 1)
        # show available quarterly columns count
        if qf is not None and not qf.empty:
            rec["q_cols"] = [str(c.date()) for c in qf.columns[:5]]
    except Exception as e:
        rec["err"] = str(e)[:120]
    out[tk] = rec
    print(tk, json.dumps({k:rec.get(k) for k in ("mcap","ttm_rev","ttm_ni","total_debt","cash","pe","ps","evs")}, default=str))
    time.sleep(0.3)

with open(EXTRACTED_DIR / "research/verify_multiples_yf.json","w") as f:
    json.dump(out, f, indent=2, default=str)
print("DONE")
