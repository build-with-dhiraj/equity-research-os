#!/usr/bin/env python3
"""Build and publish companion tab updates for consolidation batch."""
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import json, glob, re, subprocess
from pathlib import Path

GDRIVE = BRIDGE
ORDER_DASH = json.load(open(ROOT / "extracted/portfolio/consolidation_order_20260619.json"))
GRADES = {g["ticker"]: g for g in json.load(open(ROOT / "extracted/portfolio/v2_regrade_20260619.json"))}
FUND = json.load(open(ROOT / "extracted/portfolio/fundamentals_holdings_t1_20260619.json"))
NEW = set(json.load(open(ROOT / "extracted/portfolio/consolidation_new_stocks_20260619.json")).keys())

def parse_fm(fp):
    text = fp.read_text(encoding="utf-8", errors="ignore")
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    fm = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                fm[k.strip()] = v.strip().strip('"')
    return fm, text

def dossier_extra(ticker):
    fp = ROOT / f"vault/research/dossiers/{ticker}.md"
    if not fp.exists():
        return "", ""
    fm, text = parse_fm(fp)
    rat = ""
    sell = ""
    for line in text.splitlines():
        if line.startswith("> ") and "Conviction" in line and not rat:
            rat = line.lstrip("> ")[:200]
    m = re.search(r"## One-line thesis\n\n(.+)", text)
    if m:
        rat = m.group(1).strip()[:200]
    if fm.get("verdict") in ("AVOID", "WATCH"):
        sell = f"Sell/trim above IV-high Rs {fm.get('iv_high') or fm.get('sell_target') or fm.get('sell','?')}; live above buy-below."
    elif fm.get("verdict") == "COMPOUND":
        sell = "DON'T SELL — compounder; sell only on thesis break."
    return rat, sell

def conv_row(ticker, g):
    f = FUND.get(ticker, {})
    fm_fp = ROOT / f"vault/research/dossiers/{ticker}.md"
    fm, _ = parse_fm(fm_fp) if fm_fp.exists() else ({}, "")
    iv_l = float(fm.get("iv_low") or g.get("buy_below") or 0)
    iv_b = float(fm.get("iv_base") or fm.get("intrinsic_value_estimate") or 0)
    iv_h = float(g.get("sell_target") or 0)
    live = float(g.get("current_price") or f.get("price") or 0)
    mos = float(g.get("mos") or 0)
    conv = int(g.get("conv") or 2)
    req = int(float(fm.get("required_mos_pct") or (40 if conv <= 2 else 25 if conv == 3 else 15 if conv == 4 else 10)))
    bb = float(g.get("buy_below") or 0)
    clears = "yes" if mos >= req else "no"
    rat, sell = dossier_extra(ticker)
    roce = f.get("roce_pct") or "?"
    roe = f.get("roe_pct") or "?"
    fcf = f"{f.get('fcf_positive_years','?')}/4"
    moat = fm.get("filter_2_moat", "partial")
    return [
        ticker,
        g.get("company", ticker),
        "in",
        "new",
        conv,
        roce,
        roe,
        fcf,
        moat,
        iv_l,
        iv_b,
        iv_h,
        live,
        mos,
        req,
        clears,
        bb,
        g.get("verdict", "WATCH"),
        rat or g.get("why", "")[:200],
        sell or f"Verdict {g.get('verdict')}; buy below Rs {bb:.0f}.",
    ]

def deep_row(ticker, g):
    fm_fp = ROOT / f"vault/research/dossiers/{ticker}.md"
    fm, text = parse_fm(fm_fp) if fm_fp.exists() else ({}, "")
    live = float(g.get("current_price") or 0)
    bb = float(g.get("buy_below") or 0)
    iv_h = float(g.get("sell_target") or 0)
    verdict = g.get("verdict", "WATCH")
    conv = int(g.get("conv") or 2)
    rat, _ = dossier_extra(ticker)
    lifelong = f"Not a FOREVER candidate at conviction {conv}/5. {rat[:300]}"
    sell_cell = iv_h if verdict not in ("FOREVER", "COMPOUND") else "DON'T SELL"
    if verdict in ("FOREVER", "COMPOUND"):
        sell_disp = "DON'T SELL (lifelong hold thesis)"
    else:
        sell_disp = f"₹{iv_h:,.0f}" if iv_h else "—"
    max_size = "≤1%" if conv <= 2 else "≤2%" if conv == 3 else "≤3%"
    return [
        ticker,
        g.get("company", ticker),
        lifelong[:500],
        f"₹{bb:,.0f}",
        live,
        sell_disp,
        max_size,
        verdict,
        "pass",
        fm.get("filter_2_moat", "partial"),
        "partial" if conv >= 3 else "fail",
        "pass",
        "fail" if verdict in ("AVOID",) else "partial",
        "fail",
        rat[:400] if rat else g.get("why", "")[:400],
        "",
        "",
        "",
        "",
        "",
        "",
        "",
    ]

# companion order = dashboard + MAHSCOOTER
if __name__ == "__main__":
    comp_order = []
    for o in ORDER_DASH:
        comp_order.append({**o, "is_new": o["ticker"] in NEW})
    comp_order.append({
        "rank": len(comp_order) + 1,
        "ticker": "MAHSCOOTER",
        "verdict": "TOO_HARD",
        "conv": 1,
        "mos": -999,
        "is_new": False,
    })

    conv_new = {t: conv_row(t, GRADES[t]) for t in NEW if t in GRADES}
    deep_new = {t: deep_row(t, GRADES[t]) for t in NEW if t in GRADES}

    out = ROOT / "extracted/portfolio"
    json.dump(comp_order, open(out / "consolidation_comp_order_20260619.json", "w"), indent=2)
    json.dump(conv_new, open(out / "consolidation_conv_new_20260619.json", "w"), indent=2)
    json.dump(deep_new, open(out / "consolidation_deep_new_20260619.json", "w"), indent=2)
    print(f"comp_order={len(comp_order)} conv_new={len(conv_new)} deep_new={len(deep_new)}")

    import shutil
    shutil.copy(out / "consolidation_comp_order_20260619.json", "/tmp/order31_comp.json")
    shutil.copy(out / "consolidation_conv_new_20260619.json", "/tmp/conv31_rows.json")
    shutil.copy(out / "consolidation_deep_new_20260619.json", "/tmp/deep31_rows.json")
    print("copied to /tmp")
