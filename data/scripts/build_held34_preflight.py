#!/usr/bin/env python3
"""Build held34 preflight artifacts: inventory, scope, model map."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

from sheet_config import node_sheet_vars  # noqa: E402

from nse_symbols import yahoo_symbol, yahoo_overrides  # noqa: E402
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from dossier_fm import load_all_dossiers, normalize_brain_model

IND_RAW = REPO_ROOT / "extracted/portfolio/_mcp_holdings_raw_held34.json"
OLD_INV = REPO_ROOT / "extracted/portfolio/holdings_inventory_20260619.json"
OUT_INV = REPO_ROOT / "extracted/portfolio/holdings_inventory_held34.json"
OUT_SCOPE = REPO_ROOT / "extracted/portfolio/stage0_scope_held34.json"
OUT_MAP = REPO_ROOT / "extracted/portfolio/head_window_model_map_held34.json"

ETF_REIT_NAMES = {
    "Aditya Birla Sun Life Nifty 50 ETF",
    "Embassy Office Parks REIT",
    "Mirae Asset NYSE FANG+ ETF",
    "Mirae Asset S&P 500 Top 50 ETF",
    "Motilal Oswal NASDAQ 100 ETF",
    "Motilal Oswal S&P BSE Enhanced Value ETF Fund",
    "Nippon India ETF Nifty PSU Bank BeES",
    "UTI - Gold Exchange Traded Fund",
    "Aditya Birla Sun Life Silver ETF",
}

# Manual overrides beyond old inventory map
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

HELD34_TICKERS = [
    "BAJFINANCE", "AWL", "SUZLON", "PAISALO", "LEMONTREE", "KNRCON", "ASHOKLEY", "BEL",
    "UFLEX", "PETRONET", "TEXRAIL", "SUNTECK", "M&M", "COROMANDEL", "NFL", "KIRLOSBROS",
    "WELSPUNLIV", "NHPC", "PRESTIGE", "ASHOKA", "DLF", "VMM", "FINCABLES", "KPRMILL",
    "MSUMI", "GODREJIND", "BRIGADE", "KEC", "SOMANYCERA", "PNBHOUSING", "JKIL", "GAIL", "VEDL",
]

MODEL_BY_TICKER = {
    "BAJFINANCE": ("bank", "justified-P/B"),
    "PNBHOUSING": ("bank", "justified-P/B"),
    "NHPC": ("utility-psu", "DCF"),
    "GAIL": ("utility-psu", "DCF"),
    "PETRONET": ("utility-psu", "DCF"),
    "SUZLON": ("capital-goods", "DCF"),
    "KIRLOSBROS": ("capital-goods", "DCF"),
    "KNRCON": ("capital-goods", "DCF"),
    "ASHOKA": ("capital-goods", "DCF"),
    "JKIL": ("capital-goods", "DCF"),
    "KEC": ("capital-goods", "DCF"),
    "TEXRAIL": ("capital-goods", "DCF"),
    "BEL": ("capital-goods", "DCF"),
    "ASHOKLEY": ("capital-goods", "DCF"),
    "M&M": ("consumer-brand", "DCF"),
    "AWL": ("consumer-brand", "DCF"),
    "PAISALO": ("bank", "justified-P/B"),
    "NFL": ("commodity-cyclical", "mid-cycle-EPS"),
    "COROMANDEL": ("commodity-cyclical", "mid-cycle-EPS"),
    "VEDL": ("commodity-cyclical", "mid-cycle-EPS"),
    "WELSPUNLIV": ("commodity-cyclical", "mid-cycle-EPS"),
    "KPRMILL": ("commodity-cyclical", "mid-cycle-EPS"),
    "SOMANYCERA": ("commodity-cyclical", "mid-cycle-EPS"),
    "FINCABLES": ("capital-goods", "DCF"),
    "MSUMI": ("capital-goods", "DCF"),
    "GODREJIND": ("general", "DCF"),
    "PRESTIGE": ("general", "DCF"),
    "SUNTECK": ("general", "DCF"),
    "DLF": ("general", "DCF"),
    "BRIGADE": ("general", "DCF"),
    "VMM": ("consumer-brand", "DCF"),
    "LEMONTREE": ("consumer-brand", "DCF"),
    "UFLEX": ("commodity-cyclical", "mid-cycle-EPS"),
}

WRITER_SEEDS = {
    "LEMONTREE": "extracted/research/source_captures/LEMONTREE.md",
    "SUZLON": "FirstPrinciples audit8 2024-03-21",
    "KIRLOSBROS": "FirstPrinciples audit8 2026-04-12",
    "VEDL": "FirstPrinciples audit8 2025-01-28 demerger SOTP",
    "KPRMILL": "PUBLISH_NEXT P3 textile+FMCG pivot",
    "GODREJIND": "PUBLISH_NEXT P3 holding company NAV",
    "PETRONET": "PUBLISH_NEXT P3 regulated infra",
    "SOMANYCERA": "PUBLISH_NEXT P3 tiles brand",
    "FINCABLES": "PUBLISH_NEXT P3 cables",
}

NSE_OVERRIDES = {"M&M": "M&M.NS"}  # ZOMATO override dropped: ETERNAL not in HELD34_TICKERS, override was dead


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
    if OLD_INV.exists():
        inv = json.loads(OLD_INV.read_text())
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
        sym = NSE_OVERRIDES.get(t, f"{t}.NS")
        try:
            hist = yf.Ticker(sym).history(period="5d")
            out[t] = round(float(hist["Close"].iloc[-1]), 2) if not hist.empty else None
        except Exception:
            out[t] = None
        if i % 10 == 9:
            time.sleep(0.3)
    return out


def main():
    if not IND_RAW.exists():
        print(f"ERROR: save INDmoney MCP output to {IND_RAW}", file=sys.stderr)
        sys.exit(1)

    ind = json.loads(IND_RAW.read_text())
    holdings = ind.get("holdings") or []
    name_map = load_name_map()
    sheet = fetch_sheet_tickers()
    all_d = load_all_dossiers()

    positions = []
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
            "pnl": h.get("total_pnl"),
            "is_etf": False,
            "on_dashboard": ticker in sheet,
            "tier": "T1" if mv >= 10000 else ("T2" if mv >= 5000 else "T3"),
            "mapped": True,
        }
        positions.append(rec)
        if ticker not in by_ticker or mv > by_ticker[ticker]["market_value"]:
            by_ticker[ticker] = rec

    equities = [p for p in positions if not p["is_etf"]]
    on_dash = [p for p in by_ticker.values() if p["on_dashboard"]]
    off_dash = [p for p in by_ticker.values() if not p["on_dashboard"]]

    inv_doc = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "source": "INDmoney networth_holdings IND_STOCK",
        "summary": {
            "total_line_items": len(positions),
            "unique_equity_tickers": len(by_ticker),
            "on_dashboard": len(on_dash),
            "off_dashboard": len(off_dash),
            "equity_value": round(sum(p["market_value"] for p in by_ticker.values()), 2),
        },
        "positions": sorted(by_ticker.values(), key=lambda x: -x["market_value"]),
    }
    OUT_INV.write_text(json.dumps(inv_doc, indent=2))
    print(f"wrote {OUT_INV}")

    new_dossiers = []
    for t in HELD34_TICKERS:
        if t == "LEMONTREE":
            continue
        p = by_ticker.get(t, {})
        model, val = MODEL_BY_TICKER.get(t, ("general", "DCF"))
        new_dossiers.append({
            "ticker": t,
            "nse": NSE_OVERRIDES.get(t, f"{t}.NS"),
            "company": p.get("name", t),
            "brain_model": model,
            "val_method": val,
            "market_value_inr": int(p.get("market_value") or 0),
            "avg_cost": p.get("avg_cost"),
            "writer_seeds": WRITER_SEEDS.get(t),
            "has_dossier": t in all_d,
        })

    scope = {
        "as_of": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "batch": "held34",
        "add_tickers": HELD34_TICKERS,
        "new_dossiers": new_dossiers,
        "publish_only": [
            {
                "ticker": "LEMONTREE",
                "dossier": "vault/research/dossiers/LEMONTREE.md",
                "actions": ["update status owned", "refresh live price"],
            }
        ],
        "exclude": ["CASTROLIND", "PARASDEF"],
        "waves": {
            "W1": ["BAJFINANCE", "AWL", "SUZLON", "PAISALO", "KNRCON"],
            "W2": ["ASHOKLEY", "BEL", "UFLEX", "PETRONET", "TEXRAIL", "SUNTECK", "M&M", "COROMANDEL", "NFL", "KIRLOSBROS", "WELSPUNLIV", "NHPC", "PRESTIGE"],
            "W3": ["ASHOKA", "DLF", "VMM", "FINCABLES", "KPRMILL", "MSUMI", "GODREJIND", "BRIGADE", "KEC", "SOMANYCERA", "PNBHOUSING", "JKIL", "GAIL", "VEDL"],
        },
    }
    OUT_SCOPE.write_text(json.dumps(scope, indent=2))
    print(f"wrote {OUT_SCOPE}")

    live = fetch_live_prices(HELD34_TICKERS)
    model_map = {}
    for t in HELD34_TICKERS:
        p = by_ticker.get(t, {})
        model, val = MODEL_BY_TICKER.get(t, ("general", "DCF"))
        lp = live.get(t)
        if t in all_d:
            _, fm, _ = all_d[t]
            dp = float(fm.get("current_price") or 0) or None
        else:
            dp = None
        stale = bool(lp and dp and abs(lp - dp) / dp > 0.05)
        model_map[t] = {
            "ticker": t,
            "company": p.get("name", t),
            "brain_model": model,
            "val_method": val,
            "live_price": lp,
            "dossier_price": dp,
            "price_stale": stale,
            "market_value_inr": int(p.get("market_value") or 0),
            "avg_cost": p.get("avg_cost"),
        }
    OUT_MAP.write_text(json.dumps(model_map, indent=2))
    print(f"wrote {OUT_MAP} ({len(model_map)} tickers)")


if __name__ == "__main__":
    main()
