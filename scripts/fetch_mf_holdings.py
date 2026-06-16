#!/usr/bin/env python3
"""Fetch MF holdings via IndMoney MCP and write to extracted/mf/holdings.json.

Run from Cursor/Claude with IndMoney MCP connected:
  networth_holdings(asset_type=MF)
  mf_sips
  get_mf_funds_details for each scheme

This script is a post-fetch normalizer — paste MCP JSON output or point to agent-tools cache.
"""
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "extracted" / "mf" / "holdings.json"


def tier(value: float) -> str:
    if value >= 100_000:
        return "Tier 1"
    if value >= 25_000:
        return "Tier 2"
    if value >= 5_000:
        return "Tier 3"
    return "Tracker"


def normalize(raw: dict) -> dict:
    holdings = raw.get("holdings", [])
    rows = []
    for h in sorted(holdings, key=lambda x: -x.get("market_value", 0)):
        mv = h.get("market_value", 0)
        rows.append({
            "scheme": h.get("investment"),
            "code": h.get("investment_code"),
            "market_value": mv,
            "invested_amount": h.get("invested_amount"),
            "total_pnl": h.get("total_pnl"),
            "pnl_per": h.get("pnl_per"),
            "xirr": h.get("xirr"),
            "units": h.get("total_units"),
            "nav": h.get("unit_price"),
            "broker": h.get("broker"),
            "assetclass_l2": h.get("assetclass_l2"),
            "tier": tier(mv),
        })
    total_mv = sum(r["market_value"] for r in rows)
    total_inv = sum(r["invested_amount"] for r in rows)
    return {
        "as_of": "from_indmoney_mcp",
        "count": len(rows),
        "total_market_value": total_mv,
        "total_invested": total_inv,
        "total_pnl": total_mv - total_inv,
        "holdings": rows,
    }


def main():
    if len(sys.argv) < 2:
        print("Usage: fetch_mf_holdings.py <path-to-networth_holdings-mf.json>")
        print(f"Writes: {OUT}")
        sys.exit(1)
    raw = json.loads(Path(sys.argv[1]).read_text())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(normalize(raw), indent=2))
    print(f"Wrote {len(normalize(raw)['holdings'])} schemes → {OUT}")


if __name__ == "__main__":
    main()
