#!/usr/bin/env python3
"""Compare live Action Dashboard rank vs v2 lexicographic sort key."""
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
from pathlib import Path

DOSSIER = REPO_ROOT / "vault/research/dossiers"
GDRIVE = BRIDGE

VERDICT_ORDER = {"FOREVER": 0, "COMPOUND": 1, "WATCH": 2, "AVOID": 3, "TOO_HARD": 4}
REQ_MOS = {5: 10, 4: 15, 3: 25, 2: 40, 1: 55}


def fetch_sheet_rows():
    node = node_sheet_vars(bridge=GDRIVE) + """
import { google } from "googleapis";
import { readFileSync } from "fs";
const c=JSON.parse(readFileSync("credentials.json"));
const auth=new google.auth.OAuth2(c.client_id,c.client_secret);
auth.setCredentials({refresh_token:c.refresh_token});
const sheets=google.sheets({version:"v4",auth});
const got=await sheets.spreadsheets.values.get({
  spreadsheetId:SS,
  range:`'${TAB}'!A4:M300`,
  valueRenderOption:"UNFORMATTED_VALUE",
});
console.log(JSON.stringify(got.data.values||[]));
"""
    raw = subprocess.check_output(["node", "-e", node], cwd=GDRIVE, text=True)
    return json.loads(raw)


def pf(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace(",", "").replace("₹", "").strip()
    if s in ("DON'T SELL", "—", "-"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_fm(text):
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    fm = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        fm[k.strip()] = v.strip().strip('"')
    return fm


def load_dossier_grades():
    out = {}
    for fp in DOSSIER.glob("*.md"):
        fm = parse_fm(fp.read_text(encoding="utf-8", errors="ignore"))
        t = fm.get("ticker") or fp.stem
        try:
            conv = int(float(fm.get("conviction_level") or fm.get("conviction_v2") or fm.get("conviction") or 2))
        except (TypeError, ValueError):
            conv = 2
        try:
            mos = float(fm.get("margin_of_safety_pct") or -999)
        except (TypeError, ValueError):
            mos = -999
        verdict = (fm.get("verdict") or fm.get("verdict_v2") or "WATCH").upper()
        out[t] = {"verdict": verdict, "conv": conv, "mos": round(mos, 1)}
    return out


def sort_key(verdict, conv, mos, ticker=""):
    if mos is None:
        mos = -9999
    return (VERDICT_ORDER.get(verdict, 9), -conv, -mos, ticker)


def main():
    rows_raw = fetch_sheet_rows()
    dossier = load_dossier_grades()

    sheet = []
    for r in rows_raw:
        if not r or len(r) < 2 or not r[1]:
            continue
        ticker = r[1]
        verdict = (r[3] if len(r) > 3 else "WATCH") or "WATCH"
        buy = pf(r[4]) if len(r) > 4 else None
        live = pf(r[6]) if len(r) > 6 else None
        conv = int(pf(r[12]) if len(r) > 12 and r[12] != "" else 2)
        req = REQ_MOS.get(conv, 25)
        mos_live = None
        if buy and live and buy > 0 and live > 0:
            iv_base = buy / (1 - req / 100)
            if iv_base > 0:
                mos_live = round((iv_base - live) / iv_base * 100, 1)
        d = dossier.get(ticker, {})
        sheet.append(
            {
                "rank": int(pf(r[0]) or 0),
                "ticker": ticker,
                "verdict": verdict.upper(),
                "conv": conv,
                "mos_live": mos_live,
                "mos_dossier": d.get("mos"),
                "verdict_d": d.get("verdict", verdict.upper()),
                "conv_d": d.get("conv", conv),
            }
        )

    active = [s for s in sheet if s["verdict"] != "TOO_HARD"]

    # Canonical publish sort: dossier verdict/conv/mos (build_consolidation_publish.py)
    exp_canonical = sorted(
        active,
        key=lambda x: sort_key(x["verdict_d"], x["conv_d"], x["mos_dossier"], x["ticker"]),
    )
    canon_rank = {s["ticker"]: i + 1 for i, s in enumerate(exp_canonical)}

    # Live-price sort: sheet verdict/conv + MoS derived from buy-below & live
    exp_live = sorted(
        active,
        key=lambda x: sort_key(x["verdict"], x["conv"], x["mos_live"], x["ticker"]),
    )
    live_rank = {s["ticker"]: i + 1 for i, s in enumerate(exp_live)}

    mismatch_canon = [s for s in active if s["rank"] != canon_rank[s["ticker"]]]
    mismatch_live = [s for s in active if s["rank"] != live_rank[s["ticker"]]]

    print("=== ACTION DASHBOARD RANK AUDIT ===")
    print(f"Rows (excl TOO_HARD): {len(active)}")
    print(f"Mismatches vs canonical (dossier verdict/conv/mos): {len(mismatch_canon)}")
    print(f"Mismatches vs live-derived MoS reorder: {len(mismatch_live)}")
    print()

    print("Top 12 — ACTUAL sheet:")
    for s in sorted(active, key=lambda x: x["rank"])[:12]:
        print(
            f"  #{s['rank']:3} {s['ticker']:12} {s['verdict']:8} conv{s['conv']:1} "
            f"mos_doss={s['mos_dossier']} mos_live={s['mos_live']}"
        )
    print()
    print("Top 12 — EXPECTED (canonical dossier sort):")
    for i, s in enumerate(exp_canonical[:12], 1):
        print(
            f"  #{i:3} {s['ticker']:12} {s['verdict_d']:8} conv{s['conv_d']:1} mos={s['mos_dossier']}"
        )

    if mismatch_canon:
        print("\n--- OUT OF ORDER (canonical v2 key) ---")
        moves = []
        for s in mismatch_canon:
            exp = canon_rank[s["ticker"]]
            delta = exp - s["rank"]
            moves.append((abs(delta), s["rank"], exp, delta, s))
        moves.sort(reverse=True)
        for _, cur, exp, delta, s in moves:
            print(
                f"  {s['ticker']:12} #{cur:3} → #{exp:3} ({delta:+d})  "
                f"{s['verdict_d']} conv{s['conv_d']} mos={s['mos_dossier']}"
            )

        print("\n--- ADJACENT INVERSIONS (canonical) ---")
        ordered = sorted(active, key=lambda x: x["rank"])
        inv = 0
        for i in range(len(ordered) - 1):
            a, b = ordered[i], ordered[i + 1]
            ka = sort_key(a["verdict_d"], a["conv_d"], a["mos_dossier"], a["ticker"])
            kb = sort_key(b["verdict_d"], b["conv_d"], b["mos_dossier"], b["ticker"])
            if ka > kb:
                inv += 1
                print(
                    f"  #{a['rank']} {a['ticker']} ({a['verdict_d']} c{a['conv_d']} mos{a['mos_dossier']}) "
                    f"should rank BELOW #{b['rank']} {b['ticker']} ({b['verdict_d']} c{b['conv_d']} mos{b['mos_dossier']})"
                )
        if inv == 0:
            print("  (none — order is locally consistent with canonical key)")
    else:
        print("\n✓ Sheet rank matches canonical v2 lexicographic sort (dossier grades).")

    vc_drift = [s for s in active if s["verdict"] != s["verdict_d"] or s["conv"] != s["conv_d"]]
    if vc_drift:
        print(f"\nSheet vs dossier verdict/conv drift ({len(vc_drift)} names — may explain live-MoS mismatch):")
        for s in vc_drift[:20]:
            print(f"  {s['ticker']}: sheet {s['verdict']}/conv{s['conv']} vs dossier {s['verdict_d']}/conv{s['conv_d']}")


if __name__ == "__main__":
    main()
