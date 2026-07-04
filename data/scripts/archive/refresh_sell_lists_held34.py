#!/usr/bin/env python3
"""Refresh sell_list and sell_hold_decisions after held34 onboarding."""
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
from datetime import datetime, timezone
from pathlib import Path

INV = REPO_ROOT / "extracted/portfolio/holdings_inventory_held34.json"
GRADES = REPO_ROOT / "extracted/portfolio/v2_regrade_held34.json"
OUT_SELL = REPO_ROOT / "extracted/portfolio/sell_list_held34.json"
OUT_DEC = REPO_ROOT / "extracted/portfolio/sell_hold_decisions_held34.json"


def action_for(verdict: str, mos: float, mv: float, on_dash: bool) -> str:
    if verdict == "AVOID":
        return "sell" if mv >= 5000 else "trim_or_sell"
    if verdict == "WATCH" and mos < -30:
        return "sell_or_trim"
    if verdict == "WATCH":
        return "hold_dont_add"
    if not on_dash:
        return "sell_now"
    return "hold"


def main():
    inv = json.loads(INV.read_text())
    grades = {g["ticker"]: g for g in json.loads(GRADES.read_text())}
    positions = {p["ticker"]: p for p in inv["positions"]}

    sell_now, trim, sell_after, hold = [], [], [], []
    decisions = []

    for t, p in sorted(positions.items(), key=lambda x: -x[1]["market_value"]):
        g = grades.get(t, {})
        verdict = g.get("verdict", "WATCH")
        mos = g.get("mos", -99)
        mv = p["market_value"]
        on_dash = p["on_dashboard"]
        act = action_for(verdict, mos, mv, on_dash)
        rec = {
            "ticker": t,
            "name": p["name"],
            "market_value": mv,
            "avg_cost": p.get("avg_cost"),
            "verdict": verdict,
            "conv": g.get("conv"),
            "mos_pct": mos,
            "on_dashboard": on_dash,
            "action": act,
            "rationale": f"v2 {verdict} conv{g.get('conv')} MoS {mos}% — held34 graded",
        }
        decisions.append(rec)
        if act in ("sell", "sell_now", "trim_or_sell"):
            sell_now.append({**p, "reason": rec["rationale"], "action": act})
        elif act == "sell_or_trim":
            sell_after.append({**p, "reason": rec["rationale"]})
        elif act == "hold_dont_add":
            hold.append({**p, "reason": rec["rationale"]})
        elif mv < 5000 and on_dash:
            trim.append({**p, "reason": "on-dashboard micro trim candidate"})

    out = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "source": "held34 post-onboarding",
        "sell_now": sell_now,
        "sell_after_triage": sell_after,
        "hold_dont_add": hold,
        "trim_micro_on_dashboard": trim,
    }
    OUT_SELL.write_text(json.dumps(out, indent=2))
    OUT_DEC.write_text(json.dumps({"as_of": out["as_of"], "decisions": decisions}, indent=2))
    print(f"wrote {OUT_SELL} sell_now={len(sell_now)} hold={len(hold)} trim={len(trim)}")
    print(f"wrote {OUT_DEC} ({len(decisions)} decisions)")


if __name__ == "__main__":
    main()
