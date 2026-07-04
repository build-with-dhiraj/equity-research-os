#!/usr/bin/env python3
"""Build v2 re-grade order + newStocks for dashboard publish."""
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

from sheet_config import node_sheet_vars, spreadsheet_id, tab_title  # noqa: E402
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from dossier_fm import (
    MOS_MISSING,
    compute_buy_below,
    get_conviction,
    get_iv_triple,
    get_mos,
    get_verdict,
    load_all_dossiers,
    parse_float,
    required_mos,
)
from extract_dashboard_why import extract_why_from_dossier
from build_sweep_universe import build_dossier_authority

OUT = PORTFOLIO_DIR
HOLDINGS_AVG = REPO_ROOT / "extracted/portfolio/holdings_inventory_held34.json"


def load_avg_costs() -> dict[str, float]:
    if not HOLDINGS_AVG.exists():
        return {}
    inv = json.loads(HOLDINGS_AVG.read_text())
    return {
        p["ticker"]: p["avg_cost"]
        for p in inv.get("positions", [])
        if p.get("ticker") and p.get("avg_cost")
    }

VERDICT_ORDER = {"FOREVER": 0, "COMPOUND": 1, "WATCH": 2, "AVOID": 3, "TOO_HARD": 4}

NEW_TICKERS: list[str] = []


def load_dossier_grades(skip_missing_verdict: bool = False, universe: list[str] | None = None):
    grades = {}
    missing_verdict = []
    all_d = load_all_dossiers()
    # alias→canonical map (e.g. live "ZOMATO" → dossier "ETERNAL"), same authority
    # build_sweep_universe uses, so the live col-B label resolves to its dossier.
    by_alias = build_dossier_authority(DOSSIER_DIR)["by_alias"]
    tickers = universe if universe is not None else list(all_d.keys())
    for ticker in tickers:
        # Resolve a live label not filed directly as a dossier (ZOMATO→ETERNAL) to its
        # canonical dossier for the GRADE DATA, but keep the row keyed/labelled under the
        # live universe ticker so the re-rank carries the EXISTING live row by ticker.
        dossier_key = ticker if ticker in all_d else by_alias.get(ticker)
        if dossier_key not in all_d:
            continue
        fp, fm, text = all_d[dossier_key]
        verdict = get_verdict(fm)
        if not verdict:
            missing_verdict.append(ticker)
            if skip_missing_verdict:
                continue
            verdict = "WATCH"  # only when explicitly allowed for legacy migration
        conv = get_conviction(fm)
        mos = get_mos(fm)
        iv_low, iv_base, iv_high = get_iv_triple(fm, text)
        buy_below = parse_float(fm.get("buy_below"))
        if not buy_below and iv_base:
            buy_below = compute_buy_below(iv_base, conv)
        current = parse_float(fm.get("current_price"), 0) or 0
        company = fm.get("company") or ticker
        why = extract_why_from_dossier(text)
        grades[ticker] = {
            "ticker": ticker,
            "company": company,
            "verdict": verdict,
            "conv": conv,
            "mos": mos if mos != MOS_MISSING else round(mos, 1),
            "buy_below": buy_below or 0,
            "sell_target": iv_high or iv_base or 0,
            "current_price": current,
            "why": why or f"{company} — v2 graded {verdict} conv{conv}.",
            "symbol": ticker,  # dossier ticker is now ETERNAL (live NSE symbol); ZOMATO shim removed
            "exch": "NSE",
        }
    return grades, missing_verdict


def fetch_dashboard_tickers():
    node = node_sheet_vars(bridge=BRIDGE) + """
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const c=JSON.parse(await fs.readFile(path.join(ROOT,"credentials.json"),"utf8"));
const auth=new google.auth.OAuth2(c.client_id,c.client_secret);
auth.setCredentials({refresh_token:c.refresh_token});
const sheets=google.sheets({version:"v4",auth});
const r=await sheets.spreadsheets.values.get({spreadsheetId:SS,range:`'${TAB}'!B4:B300`});
const seen=new Set(); const out=[];
for (const row of (r.data.values||[])) { const t=row[0]; if (!t||seen.has(t)) continue; seen.add(t); out.push(t); }
console.log(JSON.stringify(out));
"""
    p = BRIDGE / "_fetch_dash_tickers.mjs"
    p.write_text(node)
    return json.loads(subprocess.check_output(["node", str(p)], cwd=str(BRIDGE), text=True))


def main():
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-missing-verdict", action="store_true")
    ap.add_argument("--extra", help="Comma tickers to add (e.g. IGI)")
    ap.add_argument("--tag", default="headwindow")
    args = ap.parse_args()

    existing = fetch_dashboard_tickers()
    extra = [t.strip() for t in (args.extra or "").split(",") if t.strip()]
    universe = list(dict.fromkeys(existing + extra + NEW_TICKERS))

    grades, missing_verdict = load_dossier_grades(
        skip_missing_verdict=args.skip_missing_verdict, universe=universe
    )
    if missing_verdict and not args.skip_missing_verdict:
        print(f"ERROR: {len(missing_verdict)} dashboard dossiers missing verdict")
        print("sample:", missing_verdict[:10])
        sys.exit(1)

    rows = []
    missing = []
    for t in universe:
        g = grades.get(t)
        if not g:
            missing.append(t)
            continue
        if g["verdict"] == "TOO_HARD":
            continue
        rows.append(g)

    if missing:
        print("WARN missing dossiers:", missing)

    rows.sort(key=lambda x: (VERDICT_ORDER.get(x["verdict"], 9), -x["conv"], -x["mos"]))

    order = [{"rank": i, "ticker": g["ticker"], "verdict": g["verdict"], "conv": g["conv"], "mos": g["mos"], "is_new": g["ticker"] in extra} for i, g in enumerate(rows, 1)]

    OUT.mkdir(parents=True, exist_ok=True)
    tag = args.tag
    order_path = OUT / f"dashboard_order_{tag}.json"
    grades_path = OUT / f"v2_regrade_{tag}.json"

    json.dump(order, open(order_path, "w"), indent=2)
    json.dump(rows, open(grades_path, "w"), indent=2)

    new_stocks = {}
    avg_costs = load_avg_costs()
    for g in rows:
        if g["ticker"] in extra:
            sym = g["symbol"]
            if g["ticker"] == "M&M":
                sym = "M&M"
            new_stocks[g["ticker"]] = {
                "ticker": g["ticker"],
                "symbol": sym,
                "company": g["company"],
                "verdict": g["verdict"],
                "buyBelow": g["buy_below"],
                "sell": g["sell_target"],
                "conv": g["conv"],
                "why": g["why"],
                "priceFallback": g["current_price"],
                "exch": g["exch"],
                "avg_cost": avg_costs.get(g["ticker"]),
            }
    new_path = OUT / f"new_stocks_{tag}.json"
    json.dump(new_stocks, open(new_path, "w"), indent=2)

    # Tier inversion check on built order
    inversions = 0
    for i in range(len(rows) - 1):
        a, b = rows[i], rows[i + 1]
        ka = (VERDICT_ORDER.get(a["verdict"], 9), -a["conv"], -a["mos"])
        kb = (VERDICT_ORDER.get(b["verdict"], 9), -b["conv"], -b["mos"])
        if ka > kb:
            inversions += 1
    if inversions:
        print(f"WARN tier inversions in built order: {inversions}")

    print(f"universe={len(universe)} dashboard_rows={len(rows)} missing_verdict={len(missing_verdict)}")
    print(f"saved {order_path}")
    print(f"saved {new_path}")
    print("top 10:", [(r["ticker"], r["verdict"], r["conv"], r["mos"]) for r in rows[:10]])


if __name__ == "__main__":
    main()
