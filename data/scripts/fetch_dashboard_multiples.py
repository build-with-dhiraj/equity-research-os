#!/usr/bin/env python3
"""Fetch P/E, P/S, EV/Sales for all Action Dashboard tickers via yfinance."""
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
from sheet_config import node_sheet_vars  # noqa: E402
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

OUT = REPO_ROOT / "extracted/research/dashboard_multiples_live.json"
NSE_MAP = BRIDGE / "lib/nse-symbol-map.json"

BSE_SUFFIX = {"543225": ".BO"}  # ALTIUS


def load_symbol_map() -> dict[str, str]:
    m = yahoo_overrides()
    if NSE_MAP.exists():
        raw = json.loads(NSE_MAP.read_text())
        for k, v in raw.items():
            if k in ("DAILY_SPARKLINE",):
                continue
            if isinstance(v, str) and v.isdigit():
                m[k] = f"{v}.BO"
            else:
                m[k] = f"{v}.NS"
    return m


def fetch_sheet_tickers() -> list[str]:
    script = node_sheet_vars(bridge=BRIDGE) + r"""
import { google } from 'googleapis'; import { promises as fs } from 'node:fs'; import path from 'node:path';
const c=JSON.parse(await fs.readFile(path.join(ROOT,'credentials.json'),'utf8'));
const auth=new google.auth.OAuth2(c.client_id,c.client_secret); auth.setCredentials({refresh_token:c.refresh_token});
const sheets=google.sheets({version:'v4',auth});
const r=await sheets.spreadsheets.values.get({spreadsheetId:SS,range:`'${TAB}'!B4:B300`,valueRenderOption:'UNFORMATTED_VALUE'});
console.log(JSON.stringify((r.data.values||[]).map(x=>x[0]).filter(Boolean)));
"""
    out = subprocess.check_output(
        ["node", "--input-type=module", "-e", script],
        cwd=str(BRIDGE),
        text=True,
    )
    return json.loads(out)


def round1(v):
    if v is None or v != v:
        return None
    return round(float(v), 1)


def fetch_multiples(ticker: str, sym_map: dict[str, str]) -> dict:
    import yfinance as yf

    sym = sym_map.get(ticker, f"{ticker}.NS")
    t = yf.Ticker(sym)
    info = {}
    try:
        info = t.info or {}
    except Exception:
        pass

    pe = info.get("trailingPE") or info.get("forwardPE")
    if pe is not None and pe < 0:
        pe = None
    ps = info.get("priceToSalesTrailing12Months")
    if ps is not None and ps < 0:
        ps = None
    ev = info.get("enterpriseValue")
    rev = info.get("totalRevenue")
    if rev is not None and rev <= 0:
        rev = None
    ev_sales = None
    if ev and rev and rev > 0:
        ev_sales = ev / rev

    fin = bs = None
    fin_revenue = None
    try:
        fin = t.financials
        bs = t.balance_sheet
        if fin is not None and not fin.empty and "Total Revenue" in fin.index:
            fin_revenue = float(fin.loc["Total Revenue", fin.columns[0]])
            if fin_revenue <= 0:
                fin_revenue = None
    except Exception:
        pass

    mcap = info.get("marketCap")
    revenue = rev or fin_revenue

    # Fallback EV/Sales from financials if info missing
    if ev_sales is None and fin_revenue and mcap:
        try:
            debt = cash = 0.0
            if bs is not None and not bs.empty:
                col = bs.columns[0]
                for k in ("Total Debt", "Long Term Debt", "Short Long Term Debt"):
                    if k in bs.index:
                        debt += float(bs.loc[k, col] or 0)
                for k in ("Cash And Cash Equivalents", "Cash"):
                    if k in bs.index:
                        cash += float(bs.loc[k, col] or 0)
            ev_sales = (mcap + debt - cash) / fin_revenue
        except Exception:
            pass

    # Fallback P/S from mcap / revenue (info or financials)
    if ps is None and mcap and revenue and revenue > 0:
        ps = mcap / revenue

    return {
        "ticker": ticker,
        "pe_trailing": round1(pe),
        "pe": round1(pe),
        "ps": round1(ps),
        "ev_sales": round1(ev_sales),
        "symbol": sym,
    }


def main():
    tickers = fetch_sheet_tickers()
    sym_map = load_symbol_map()
    rows = []
    missing_any = 0
    for i, t in enumerate(tickers):
        try:
            row = fetch_multiples(t, sym_map)
            if row["pe"] is None and row["ps"] is None and row["ev_sales"] is None:
                missing_any += 1
            rows.append(row)
            print(f"OK {t} pe={row['pe']} ps={row['ps']} ev={row['ev_sales']}")
        except Exception as e:
            rows.append({"ticker": t, "pe": None, "ps": None, "ev_sales": None, "error": str(e)})
            missing_any += 1
            print(f"FAIL {t}: {e}")
        if i % 15 == 14:
            time.sleep(0.4)

    doc = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "source": "yfinance .info + financials fallback",
        "rows": rows,
    }
    OUT.write_text(json.dumps(doc, indent=2))
    print(f"wrote {OUT} rows={len(rows)} fully_missing={missing_any}")


if __name__ == "__main__":
    main()
