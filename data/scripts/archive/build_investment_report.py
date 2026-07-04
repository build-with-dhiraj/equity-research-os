#!/usr/bin/env python3
"""Build full investment report from INDmoney MCP snapshot files."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

SCRATCH = REPO_ROOT / "data/scratch"


def rs(n: float) -> str:
    return f"Rs {n:,.0f}"


def pct(n: float) -> str:
    return f"{n:+.1f}%"


def load_json(path: Path) -> dict | list:
    return json.loads(path.read_text())


def consolidate_mf_folios(rows: list[dict]) -> list[dict]:
    by_code: dict[str, dict] = {}
    for r in rows:
        code = str(r["investment_code"])
        if code not in by_code:
            by_code[code] = {
                "code": code,
                "scheme": r["investment"],
                "assetclass_l2": r.get("assetclass_l2", ""),
                "invested": 0.0,
                "value": 0.0,
                "pnl": 0.0,
                "folios": 0,
                "folio_detail": [],
            }
        b = by_code[code]
        inv = float(r["invested_amount"])
        mv = float(r["market_value"])
        pnl = float(r["total_pnl"])
        b["invested"] += inv
        b["value"] += mv
        b["pnl"] += pnl
        b["folios"] += 1
        b["folio_detail"].append({"invested": inv, "value": mv, "pnl_pct": r.get("pnl_per", 0)})
    out = []
    for b in by_code.values():
        b["pnl_pct"] = (b["pnl"] / b["invested"] * 100) if b["invested"] else 0.0
        out.append(b)
    return sorted(out, key=lambda x: -x["value"])


def classify_investment(inv: float, monthly_sip: float, has_active_sip: bool) -> str:
    if has_active_sip:
        if inv > monthly_sip * 18:
            return "SIP + lump sum / stopped SIP history"
        if inv > monthly_sip * 3:
            return "SIP + prior installments"
        return "Mostly SIP (few months)"
    if inv >= 15000:
        return "Lump sum (no active SIP)"
    if inv >= 5000:
        return "Likely lump sum or stopped SIP"
    return "Small tracker / trial"


def parse_sips(mf_sips: list[dict]) -> dict:
    """Map fund_id -> {monthly, schemes, folios, start_dates}"""
    by_fund: dict[str, dict] = defaultdict(lambda: {"monthly": 0, "entries": []})
    for fund in mf_sips:
        for sip in fund.get("active_sips", []):
            fid = str(sip.get("fund_id", ""))
            by_fund[fid]["monthly"] += int(sip.get("amount", 0))
            by_fund[fid]["entries"].append(
                {
                    "amount": sip.get("amount"),
                    "start": sip.get("sip_start_date"),
                    "type": sip.get("sip_type"),
                    "folio": sip.get("folio_id"),
                    "scheme_name": fund.get("name"),
                }
            )
    return dict(by_fund)


def main() -> None:
    stocks_path = SCRATCH / "stocks_holdings_live.json"
    mf_path = SCRATCH / "mf_holdings_live.json"
    sips_path = SCRATCH / "mf_sips_live.json"

    if not stocks_path.exists():
        print("Missing", stocks_path, file=sys.stderr)
        sys.exit(1)
    if not mf_path.exists():
        print("Missing", mf_path, file=sys.stderr)
        sys.exit(1)

    stocks_raw = load_json(stocks_path)
    stocks = stocks_raw.get("holdings", stocks_raw)
    mf_raw = load_json(mf_path)
    mf_folio = mf_raw.get("holdings", mf_raw)
    mf_sips_data = load_json(sips_path) if sips_path.exists() else {"mf_sips": []}
    mf_sips_list = mf_sips_data.get("mf_sips", mf_sips_data)

    sip_by_fund = parse_sips(mf_sips_list)
    schemes = consolidate_mf_folios(mf_folio)

    # Active SIP fund ids
    active_fund_ids = set(sip_by_fund.keys())

    stock_inv = sum(h["invested_amount"] for h in stocks)
    stock_val = sum(h["market_value"] for h in stocks)
    mf_inv = sum(s["invested"] for s in schemes)
    mf_val = sum(s["value"] for s in schemes)
    monthly_sip_total = sum(v["monthly"] for v in sip_by_fund.values())

    lines: list[str] = []
    lines.append("# INDmoney — Full Investments Report")
    lines.append("")
    lines.append("Live INDmoney data. Includes **all holdings**, **active SIPs**, and **holdings without active SIP** (lump sum / stopped SIP).")
    lines.append("")

    lines.append("## Portfolio snapshot")
    lines.append("")
    lines.append(f"| Sleeve | Invested | Current | P&L | Return |")
    lines.append(f"|--------|----------|---------|-----|--------|")
    sp = (stock_val - stock_inv) / stock_inv * 100 if stock_inv else 0
    mp = (mf_val - mf_inv) / mf_inv * 100 if mf_inv else 0
    lines.append(f"| Indian stocks ({len(stocks)} pos) | {rs(stock_inv)} | {rs(stock_val)} | {rs(stock_val-stock_inv)} | **{pct(sp)}** |")
    lines.append(f"| Mutual funds ({len(schemes)} schemes, {len(mf_folio)} folios) | {rs(mf_inv)} | {rs(mf_val)} | {rs(mf_val-mf_inv)} | **{pct(mp)}** |")
    lines.append(f"| **Invested total (stocks+MF)** | **{rs(stock_inv+mf_inv)}** | **{rs(stock_val+mf_val)}** | | |")
    lines.append("")
    lines.append(f"- **Active MF SIPs:** {len(mf_sips_list)} folio-entries with running SIP · **{rs(monthly_sip_total)}/month**")
    lines.append(f"- **MF schemes with NO active SIP:** {sum(1 for s in schemes if str(s['code']) not in active_fund_ids)}")
    lines.append(f"- **Stock SIPs:** none active")
    lines.append("")

    # STOCKS by sleeve
    by_l2 = defaultdict(lambda: {"n": 0, "inv": 0, "val": 0})
    for h in stocks:
        l2 = h.get("assetclass_l2", "Equity")
        by_l2[l2]["n"] += 1
        by_l2[l2]["inv"] += h["invested_amount"]
        by_l2[l2]["val"] += h["market_value"]

    lines.append("---")
    lines.append("")
    lines.append("## 1. Stocks — complete book (100 positions)")
    lines.append("")
    lines.append("### By sleeve")
    lines.append("")
    lines.append("| Sleeve | Positions | Value | % book | P&L |")
    lines.append("|--------|-----------|-------|--------|-----|")
    for l2, v in sorted(by_l2.items(), key=lambda x: -x[1]["val"]):
        p = (v["val"] - v["inv"]) / v["inv"] * 100 if v["inv"] else 0
        lines.append(f"| {l2} | {v['n']} | {rs(v['val'])} | {v['val']/stock_val*100:.1f}% | {pct(p)} |")

    lines.append("")
    lines.append("### All stock holdings (sorted by value)")
    lines.append("")
    lines.append("| Stock | Value | Invested | P&L % | Units | Price | Cap |")
    lines.append("|-------|-------|----------|-------|-------|-------|-----|")
    for h in sorted(stocks, key=lambda x: -x["market_value"]):
        name = h["investment"][:42]
        lines.append(
            f"| {name} | {rs(h['market_value'])} | {rs(h['invested_amount'])} | {pct(h['pnl_per'])} | "
            f"{h['total_units']} | {h['unit_price']:.2f} | {h.get('market_cap','')} |"
        )

    # MF summary
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(f"## 2. Mutual funds — complete book ({len(schemes)} schemes)")
    lines.append("")
    lines.append("### By sleeve")
    lines.append("")
    mf_by_l2 = defaultdict(lambda: {"n": 0, "inv": 0, "val": 0})
    for s in schemes:
        mf_by_l2[s["assetclass_l2"]]["n"] += 1
        mf_by_l2[s["assetclass_l2"]]["inv"] += s["invested"]
        mf_by_l2[s["assetclass_l2"]]["val"] += s["value"]
    lines.append("| Sleeve | Schemes | Value | % MF book | P&L |")
    lines.append("|--------|---------|-------|-----------|-----|")
    for l2, v in sorted(mf_by_l2.items(), key=lambda x: -x[1]["val"]):
        p = (v["val"] - v["inv"]) / v["inv"] * 100 if v["inv"] else 0
        lines.append(f"| {l2} | {v['n']} | {rs(v['val'])} | {v['val']/mf_val*100:.1f}% | {pct(p)} |")

    # MF with active SIP
    lines.append("")
    lines.append("### A. Schemes WITH active SIP (running monthly)")
    lines.append("")
    lines.append("| Scheme | Value | Invested | P&L % | Monthly SIP | Folios | How built |")
    lines.append("|--------|-------|----------|-------|-------------|--------|-----------|")
    active_schemes = [s for s in schemes if str(s["code"]) in active_fund_ids]
    for s in sorted(active_schemes, key=lambda x: -sip_by_fund.get(str(x["code"]), {}).get("monthly", 0)):
        fid = str(s["code"])
        monthly = sip_by_fund.get(fid, {}).get("monthly", 0)
        how = classify_investment(s["invested"], monthly, True)
        lines.append(
            f"| {s['scheme'][:45]} | {rs(s['value'])} | {rs(s['invested'])} | {pct(s['pnl_pct'])} | "
            f"{rs(monthly)}/mo | {s['folios']} | {how} |"
        )

    lines.append("")
    lines.append("**Active SIP schedule (detail)**")
    lines.append("")
    lines.append("| Rs/mo | Fund | SIP start | Type | Folio |")
    lines.append("|-------|------|-----------|------|-------|")
    sip_rows = []
    for fund in mf_sips_list:
        for sip in fund.get("active_sips", []):
            sip_rows.append((sip.get("amount", 0), fund.get("name", ""), sip.get("sip_start_date"), sip.get("sip_type"), sip.get("folio_id")))
    for amt, name, start, typ, folio in sorted(sip_rows, key=lambda x: -x[0]):
        lines.append(f"| {rs(amt)} | {name[:40]} | {start} | {typ} | {folio} |")
    lines.append(f"| **Total** | | | | **{rs(monthly_sip_total)}/mo** |")

    # MF without active SIP
    lines.append("")
    lines.append("### B. Schemes held but NO active SIP (lump sum / stopped SIP / trackers)")
    lines.append("")
    lines.append("| Scheme | Value | Invested | P&L % | Folios | Likely source |")
    lines.append("|--------|-------|----------|-------|--------|---------------|")
    inactive = [s for s in schemes if str(s["code"]) not in active_fund_ids]
    for s in sorted(inactive, key=lambda x: -x["value"]):
        how = classify_investment(s["invested"], 0, False)
        lines.append(
            f"| {s['scheme'][:45]} | {rs(s['value'])} | {rs(s['invested'])} | {pct(s['pnl_pct'])} | "
            f"{s['folios']} | {how} |"
        )

    lines.append("")
    lines.append("### C. Full MF scheme list (all schemes, sorted by value)")
    lines.append("")
    lines.append("| # | Scheme | Sleeve | Value | Invested | P&L % | SIP? |")
    lines.append("|---|--------|--------|-------|----------|-------|------|")
    for i, s in enumerate(schemes, 1):
        sip_flag = f"Active {rs(sip_by_fund.get(str(s['code']), {}).get('monthly', 0))}/mo" if str(s["code"]) in active_fund_ids else "No active SIP"
        lines.append(
            f"| {i} | {s['scheme'][:40]} | {s['assetclass_l2']} | {rs(s['value'])} | {rs(s['invested'])} | "
            f"{pct(s['pnl_pct'])} | {sip_flag} |"
        )

    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 3. Where your money actually sits (stocks + MF combined)")
    lines.append("")
    combined_val = stock_val + mf_val
    lines.append("| Bucket | Value | % of stocks+MF |")
    lines.append("|--------|-------|----------------|")
    buckets = {
        "Indian equity (stocks)": sum(h["market_value"] for h in stocks if h.get("assetclass_l2") == "Equity"),
        "Gold/Silver ETFs (stocks)": sum(h["market_value"] for h in stocks if h.get("assetclass_l2") in ("Gold", "Silver")),
        "Indian equity MF": sum(s["value"] for s in schemes if s["assetclass_l2"] == "Equity"),
        "Global equity MF": sum(s["value"] for s in schemes if s["assetclass_l2"] == "Global Equity"),
    }
    for k, v in sorted(buckets.items(), key=lambda x: -x[1]):
        lines.append(f"| {k} | {rs(v)} | {v/combined_val*100:.1f}% |")

    lines.append("")
    lines.append("## Notes")
    lines.append("")
    lines.append("- **Invested amount** = cumulative capital put in (SIP installments + lump sums). INDmoney does not split SIP vs lump sum per scheme in holdings API; classification above uses active SIP + size heuristics.")
    lines.append("- **Stopped/paused SIPs** appear as holdings with **no active SIP** — capital remains until you redeem.")
    lines.append("- **Folio rows** (63) vs **unique schemes** (37): same fund in multiple folios is consolidated in scheme tables.")
    lines.append("- Stock wallet liquid (Rs 55,556), savings, EPF, bonds are in net worth but outside this stocks+MF drill-down.")

    out = SCRATCH / "INVESTMENT_REPORT.md"
    out.write_text("\n".join(lines))
    print(out)
    print(f"Stocks: {len(stocks)} | MF schemes: {len(schemes)} | MF folios: {len(mf_folio)}")
    print(f"Active SIP schemes: {len(active_schemes)} | No active SIP: {len(inactive)} | Monthly SIP: {rs(monthly_sip_total)}")


if __name__ == "__main__":
    main()
