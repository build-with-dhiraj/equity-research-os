#!/usr/bin/env python3
"""Fetch ROCE/ROE/FCF for held34 tickers via yfinance statements."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

from nse_symbols import yahoo_symbol, yahoo_overrides  # noqa: E402
import json
import sys
import time
from pathlib import Path

SCOPE = REPO_ROOT / "extracted/portfolio/stage0_scope_held34.json"
OUT = REPO_ROOT / "extracted/portfolio/fundamentals_held34.json"

NSE_OVERRIDES = {"M&M": "M&M.NS"}  # ZOMATO override dropped: not in stage0_scope_held34 scope, override was dead


def roce_roe_fcf(ticker: str) -> dict:
    import yfinance as yf

    sym = yahoo_symbol(ticker)
    t = yf.Ticker(sym)
    info = {}
    try:
        info = t.info or {}
    except Exception:
        pass
    price = info.get("currentPrice") or info.get("regularMarketPrice")
    hist = t.history(period="5d")
    if price is None and not hist.empty:
        price = float(hist["Close"].iloc[-1])

    roce = None
    roe = info.get("returnOnEquity")
    if roe is not None:
        roe = round(float(roe) * 100, 2)

    fcf_years = []
    try:
        cf = t.cashflow
        if cf is not None and not cf.empty and "Free Cash Flow" in cf.index:
            for col in sorted(cf.columns, reverse=True)[:4]:
                v = cf.loc["Free Cash Flow", col]
                if v == v:
                    fcf_years.append(float(v))
    except Exception:
        pass

    try:
        bs = t.balance_sheet
        inc = t.financials
        if bs is not None and inc is not None and not bs.empty and not inc.empty:
            col = bs.columns[0]
            equity = float(bs.loc["Stockholders Equity", col]) if "Stockholders Equity" in bs.index else None
            debt = 0.0
            for k in ("Total Debt", "Long Term Debt"):
                if k in bs.index:
                    debt += float(bs.loc[k, col] or 0)
            ebit = None
            for k in ("EBIT", "Operating Income"):
                if k in inc.index:
                    ebit = float(inc.loc[k, inc.columns[0]])
                    break
            if ebit and equity and (equity + debt) > 0:
                roce = round(ebit / (equity + debt) * 100, 2)
    except Exception:
        pass

    return {
        "symbol": sym,
        "price": round(float(price), 2) if price else None,
        "roce_pct": roce,
        "roe_pct": roe,
        "fcf_4yr": fcf_years,
        "fcf_positive_years": sum(1 for x in fcf_years if x > 0),
        "market_cap_cr": round((info.get("marketCap") or 0) / 1e7, 2) if info.get("marketCap") else None,
        "pe": info.get("trailingPE"),
        "ps": info.get("priceToSalesTrailing12Months"),
        "sector": info.get("sector"),
        "industry": info.get("industry"),
    }


def main():
    scope = json.loads(SCOPE.read_text())
    tickers = [d["ticker"] for d in scope["new_dossiers"]] + ["LEMONTREE"]
    out = {}
    for i, t in enumerate(tickers):
        try:
            out[t] = roce_roe_fcf(t)
            print(f"OK {t} price={out[t].get('price')} roce={out[t].get('roce_pct')}")
        except Exception as e:
            out[t] = {"error": str(e)}
            print(f"FAIL {t}: {e}", file=sys.stderr)
        time.sleep(0.35)
    OUT.write_text(json.dumps(out, indent=2))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
