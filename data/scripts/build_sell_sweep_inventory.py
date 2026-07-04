#!/usr/bin/env python3
"""Build fresh holdings inventory from INDmoney MCP snapshot for sell sweep."""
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
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

IND_RAW = REPO_ROOT / "extracted/portfolio/_mcp_holdings_raw_sell_sweep.json"
OLD_INV = REPO_ROOT / "extracted/portfolio/holdings_inventory_held34.json"
OUT_INV = REPO_ROOT / "extracted/portfolio/holdings_inventory_sell_sweep.json"

ETF_REIT_NAMES = {
    "Aditya Birla Sun Life Nifty 50 ETF",
    "Embassy Office Parks REIT",
    "Mirae Asset NYSE FANG+ ETF",
    "Mirae Asset S&P 500 Top 50 ETF",
    "Motilal Oswal NASDAQ 100 ETF",
    "Motilal Oswal S&P BSE Enhanced Value ETF Fund",
    "Nippon India ETF Nifty PSU Bank BeES",
    "UTI - Gold Exchange Traded Fund",
    "Aditya Birla Silver ETF",
    "Aditya Birla Sun Life Silver ETF",
}

EXTRA_MAP = {
    "Paras Defence and Space Technologies Ltd": "PARAS",
    "Vedanta Aluminium Metal Ltd": "VEDL",
    "Vedanta Ltd": "VEDL",
    "Vedanta Power Ltd": "VEDL",
    "Vedanta Oil and Gas Ltd": "VEDL",
    "Vedanta Iron & Steel Ltd": "VEDL",
    "Mahindra & Mahindra Ltd": "M&M",
    "Eternal Ltd (Zomato)": "ZOMATO",
    "Billionbrains Garage Ventures Ltd (Swiggy)": "SWIGGY",
}


def fetch_sheet_tickers() -> set[str]:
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
    return set(json.loads(out))


def load_name_map() -> dict[str, str]:
    m = dict(EXTRA_MAP)
    for path in (OLD_INV, ROOT / "extracted/portfolio/holdings_inventory_20260619.json"):
        if not path.exists():
            continue
        inv = json.loads(path.read_text())
        for p in inv.get("positions", []):
            if p.get("ticker") and p.get("name"):
                m[p["name"]] = p["ticker"]
    return m


def fetch_live_prices(tickers: list[str]) -> dict[str, float | None]:
    try:
        import yfinance as yf
    except ImportError:
        return {t: None for t in tickers}
    out: dict[str, float | None] = {}
    for i, t in enumerate(tickers):
        sym = yahoo_overrides().get(t, f"{t}.NS")
        try:
            hist = yf.Ticker(sym).history(period="5d")
            out[t] = round(float(hist["Close"].iloc[-1]), 2) if not hist.empty else None
        except Exception:
            out[t] = None
        if i % 12 == 11:
            time.sleep(0.25)
    return out


def main() -> int:
    if not IND_RAW.exists():
        print(f"ERROR: save INDmoney MCP output to {IND_RAW}", file=sys.stderr)
        return 1

    ind = json.loads(IND_RAW.read_text())
    holdings = ind.get("holdings") or []
    name_map = load_name_map()
    sheet = fetch_sheet_tickers()

    by_ticker: dict[str, dict] = {}
    for h in holdings:
        name = h["investment"]
        if name in ETF_REIT_NAMES or h.get("assetclass_l2") != "Equity":
            continue
        ticker = name_map.get(name)
        if not ticker:
            continue
        u = h.get("total_units") or 0
        inv_amt = h.get("invested_amount") or 0
        avg = round(inv_amt / u, 2) if u else None
        mv = h.get("market_value") or 0
        rec = {
            "name": name,
            "ticker": ticker,
            "units": u,
            "avg_cost": avg,
            "market_value": mv,
            "unit_price": h.get("unit_price"),
            "pnl": h.get("total_pnl"),
            "broker": h.get("broker"),
            "is_etf": False,
            "on_dashboard": ticker in sheet,
            "tier": "T1" if mv >= 10000 else ("T2" if mv >= 5000 else "T3"),
            "mapped": True,
        }
        if ticker not in by_ticker or mv > by_ticker[ticker]["market_value"]:
            by_ticker[ticker] = rec

    tickers = list(by_ticker.keys())
    live = fetch_live_prices(tickers)
    for t, p in by_ticker.items():
        lp = live.get(t)
        if lp:
            p["live_price"] = lp
            if p.get("units"):
                p["live_market_value"] = round(lp * p["units"], 2)

    positions = sorted(by_ticker.values(), key=lambda x: -(x.get("live_market_value") or x["market_value"]))
    inv_doc = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "source": "INDmoney networth_holdings IND_STOCK (sell sweep)",
        "summary": {
            "unique_equity_tickers": len(by_ticker),
            "on_dashboard": sum(1 for p in positions if p["on_dashboard"]),
            "off_dashboard": sum(1 for p in positions if not p["on_dashboard"]),
            "equity_value_indmoney": round(sum(p["market_value"] for p in positions), 2),
            "equity_value_live": round(
                sum(p.get("live_market_value") or p["market_value"] for p in positions), 2
            ),
        },
        "positions": positions,
    }
    OUT_INV.write_text(json.dumps(inv_doc, indent=2))
    print(f"wrote {OUT_INV} tickers={len(positions)} equity_value={inv_doc['summary']['equity_value_live']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
