#!/usr/bin/env python3
"""Build sell-sweep decisions with sell_pct, units_to_sell, and execution CSV."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import csv
import json
import re
import sys
from datetime import datetime, timezone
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
)

INV = REPO_ROOT / "extracted/portfolio/holdings_inventory_sell_sweep.json"
GRADES_FALLBACK = REPO_ROOT / "extracted/portfolio/v2_regrade_held34.json"
WC_OVERLAY = REPO_ROOT / "extracted/portfolio/wc_fv_overlay.json"
OUT_DEC = REPO_ROOT / "extracted/portfolio/sell_sweep_decisions.json"
OUT_CSV = REPO_ROOT / "extracted/portfolio/sell_sweep_execution.csv"
OUT_TODAY_CSV = REPO_ROOT / "extracted/portfolio/sell_sweep_execution_today.csv"
OUT_OPTIONAL_CSV = REPO_ROOT / "extracted/portfolio/sell_sweep_execution_optional.csv"
OUT_CORE_CSV = REPO_ROOT / "extracted/portfolio/sell_sweep_execution_core.csv"
OUT_SUMMARY = REPO_ROOT / "extracted/portfolio/sell_sweep_summary.json"
BOARD_DELIB = REPO_ROOT / "extracted/portfolio/sell_sweep_board_deliberations.json"

MICRO_MV = 5000
# CIO Core: Standard Tier A minus these quality micro deferrals (Step 2 board consensus)
CIO_CORE_DEFER = frozenset({
    "LALPATHLAB", "MARICO", "ZYDUSLIFE", "WELSPUNLIV", "ASTRAL", "BEL", "NORTHARC",
})
MOS_HOLD_FLOOR = -30.0
MOS_FULL_TRIM = -50.0
WC_DEFER_THRESHOLD = 15.0
MICRO_PROFIT_DEFER_PCT = 10.0
PROFIT_AVOID_DEFER_PCT = 15.0


def extract_thesis(text: str) -> str:
    m = re.search(
        r"## One-line thesis[^\n]*\n+([\s\S]+?)(?:\n## |\n\*\*My grade|\Z)",
        text,
        re.I,
    )
    if m:
        line = m.group(1).strip().split("\n")[0]
        line = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
        line = re.sub(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]", r"\1", line)
        return line[:140]
    return ""


def compute_live_mos(iv_base: float, live_price: float) -> float | None:
    if not iv_base or not live_price or live_price <= 0:
        return None
    return round((iv_base / live_price - 1) * 100, 1)


def sell_pct_for(verdict: str, mos: float, mv: float, conv: int, on_dash: bool) -> tuple[int, str, str]:
    """Return (sell_pct, bucket, action_label)."""
    if conv >= 4 and on_dash and verdict == "WATCH" and mos >= MOS_HOLD_FLOOR:
        return 0, "F", "HOLD"

    if verdict == "AVOID":
        return 100, "A" if mv >= MICRO_MV else "D", "SELL"

    if verdict == "WATCH":
        if mos < MOS_FULL_TRIM:
            return 100, "B", "SELL"
        if mos < MOS_HOLD_FLOOR:
            return 50, "C", "TRIM"
        return 0, "E", "HOLD"

    if verdict in ("TOO_HARD", "FOREVER", "COMPOUND"):
        if verdict == "AVOID":
            return 100, "A", "SELL"
        return 0, "E", "HOLD"

    if not on_dash:
        return 100, "D", "SELL"

    return 0, "E", "HOLD"


def load_wc_overlay() -> dict:
    if not WC_OVERLAY.exists():
        return {"tickers": {}, "target_hit_tickers": []}
    return json.loads(WC_OVERLAY.read_text())


def wc_upside_pct(ticker: str, live_price: float | None, wc: dict) -> float:
    entry = wc.get("tickers", {}).get(ticker, {})
    fv = entry.get("fair_value")
    if not fv or not live_price or live_price <= 0:
        return 0.0
    return round((fv / live_price - 1) * 100, 1)


def wc_target_hit(ticker: str, wc: dict) -> bool:
    return ticker in set(wc.get("target_hit_tickers") or [])


def pl_pct(avg: float | None, live: float | None) -> float:
    if not avg or not live or avg <= 0:
        return 0.0
    return round((live - avg) / avg * 100, 1)


def pnl_if_sold(avg: float | None, live: float | None, units: int) -> float | None:
    if avg and live and units:
        return round((live - avg) * units, 2)
    return None


def classify_regret_tier(d: dict, wc: dict) -> tuple[str, str]:
    """Return (regret_tier, regret_reason). Only meaningful when sell_pct > 0."""
    if d["sell_pct"] <= 0:
        return "hold", "No sell action"

    t = d["ticker"]
    micro = d["market_value"] < MICRO_MV
    mos = d.get("mos_pct") if d.get("mos_pct") != MOS_MISSING else 0
    conv = d.get("conv", 2)
    live = d.get("live_price")
    avg = d.get("avg_cost")
    pct = pl_pct(avg, live)
    wcu = wc_upside_pct(t, float(live) if live else None, wc)

    if wc_target_hit(t, wc):
        return "A_today", "WC target achieved — exit per process"

    if wcu > WC_DEFER_THRESHOLD:
        return "C_defer", f"WC +{wcu:.0f}% to FV (defer threshold {WC_DEFER_THRESHOLD:.0f}%)"

    if micro:
        if pct > PROFIT_AVOID_DEFER_PCT:
            return "C_defer", f"Micro winner +{pct:.0f}%"
        if pct > MICRO_PROFIT_DEFER_PCT and d["verdict"] == "WATCH":
            return "C_defer", f"Micro WATCH winner +{pct:.0f}%"
        return "A_today", "Micro noise — marginal units"

    if d["verdict"] == "WATCH" and conv >= 4:
        return "C_defer", f"Conv {conv} franchise — quality floor"

    if d["sell_pct"] == 50:
        return "C_defer", "Trim deferred — no liquidity urgency"

    if d["verdict"] == "AVOID" and (conv <= 1 or pct < -15):
        return "A_today", f"Structural AVOID (conv={conv}, pl={pct:+.0f}%)"

    if d["verdict"] == "AVOID" and pct > PROFIT_AVOID_DEFER_PCT:
        return "B_optional", f"Profit +{pct:.0f}% but AVOID — regret zone"

    if d["verdict"] == "AVOID" and mos < -55:
        return "A_today", f"Deep overvaluation MoS {mos}%"

    if d["verdict"] == "AVOID":
        return "B_optional", "AVOID — optional liquidity"

    return "C_defer", "Review"


def apply_cio_core_defer(d: dict) -> tuple[str, str]:
    """Move quality micro names from A_today to A_core_defer for CIO Core execution."""
    if d["regret_tier"] != "A_today":
        return d["regret_tier"], d.get("regret_reason", "")
    t = d["ticker"]
    if t in CIO_CORE_DEFER:
        return "A_core_defer", "CIO Core defer — quality micro winner (board Step 2)"
    conv = d.get("conv", 2)
    verdict = d.get("verdict", "")
    pct = d.get("pl_pct") or 0
    micro = d["market_value"] < MICRO_MV
    if micro and verdict == "WATCH" and conv >= 3 and pct > MICRO_PROFIT_DEFER_PCT:
        return "A_core_defer", f"CIO Core defer — WATCH conv≥3 micro +{pct:.0f}%"
    return "A_core", d.get("regret_reason", "")


def load_grades() -> dict[str, dict]:
    dossiers = load_all_dossiers()
    grades: dict[str, dict] = {}
    if GRADES_FALLBACK.exists():
        for g in json.loads(GRADES_FALLBACK.read_text()):
            grades[g["ticker"]] = dict(g)

    for ticker, (path, fm, text) in dossiers.items():
        v = get_verdict(fm)
        if not v:
            continue
        conv = get_conviction(fm)
        _, iv_base, iv_high = get_iv_triple(fm, text)
        mos_fm = get_mos(fm)
        grades[ticker] = {
            "ticker": ticker,
            "company": fm.get("company", ticker),
            "verdict": v,
            "conv": conv,
            "mos": mos_fm if mos_fm != MOS_MISSING else grades.get(ticker, {}).get("mos", MOS_MISSING),
            "iv_base": iv_base,
            "iv_high": iv_high,
            "buy_below": parse_float(fm.get("buy_below")) or compute_buy_below(iv_base, conv),
            "sell_target": parse_float(fm.get("sell_target") or fm.get("sell")),
            "dossier_path": str(path.relative_to(ROOT)),
            "thesis": extract_thesis(text),
        }
    return grades


def write_execution_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "ticker", "name", "action", "sell_pct", "units", "units_to_sell",
            "market_value_inr", "inr_freed", "avg_cost", "live_price",
            "pnl_if_sold", "pl_pct", "regret_tier", "verdict", "mos_pct", "conv",
            "broker", "regret_reason",
        ])
        for d in rows:
            w.writerow([
                d["ticker"], d["name"], d["action"], d["sell_pct"],
                d["units"], d["units_to_sell"], d["market_value"],
                d["inr_freed"], d.get("avg_cost"), d.get("live_price"),
                d.get("pnl_if_sold"), d.get("pl_pct"), d.get("regret_tier"),
                d["verdict"], d["mos_pct"], d["conv"],
                d.get("broker") or "", (d.get("regret_reason") or "")[:120],
            ])


def main() -> int:
    if not INV.exists():
        print(f"ERROR: run build_sell_sweep_inventory.py first ({INV})", file=sys.stderr)
        return 1

    inv = json.loads(INV.read_text())
    grades = load_grades()
    wc = load_wc_overlay()
    decisions = []
    freed_total = 0.0

    for p in inv["positions"]:
        t = p["ticker"]
        g = grades.get(t, {})
        verdict = g.get("verdict", "WATCH")
        conv = g.get("conv", 2)
        mos = g.get("mos", MOS_MISSING)
        live_price = p.get("live_price") or p.get("unit_price")
        iv_base = g.get("iv_base") or 0
        if live_price and iv_base:
            live_mos = compute_live_mos(iv_base, float(live_price))
            if live_mos is not None:
                mos = live_mos

        mv = p.get("live_market_value") or p["market_value"]
        units = p.get("units") or 0
        on_dash = p.get("on_dashboard", False)

        sell_pct, bucket, action = sell_pct_for(verdict, mos, mv, conv, on_dash)
        units_to_sell = int(round(units * sell_pct / 100)) if units else 0
        if sell_pct == 100 and units:
            units_to_sell = units
        elif sell_pct > 0 and units and units_to_sell == 0:
            units_to_sell = 1
        inr_freed = round(mv * sell_pct / 100, 2)
        freed_total += inr_freed

        thesis = g.get("thesis") or ""
        rationale = thesis or f"v2 {verdict} conv{conv} MoS {mos}%"
        avg_cost = p.get("avg_cost")
        pl = pl_pct(avg_cost, live_price)
        pnl = pnl_if_sold(avg_cost, live_price, units_to_sell)
        wcu = wc_upside_pct(t, float(live_price) if live_price else None, wc)

        row = {
            "ticker": t,
            "name": p["name"],
            "units": units,
            "units_to_sell": units_to_sell,
            "sell_pct": sell_pct,
            "bucket": bucket,
            "action": action,
            "market_value": mv,
            "inr_freed": inr_freed,
            "avg_cost": avg_cost,
            "live_price": live_price,
            "pl_pct": pl,
            "pnl_if_sold": pnl,
            "wc_upside_pct": wcu,
            "verdict": verdict,
            "conv": conv,
            "mos_pct": mos,
            "on_dashboard": on_dash,
            "broker": p.get("broker"),
            "rationale": rationale,
            "dossier_path": g.get("dossier_path"),
        }
        tier, tier_reason = classify_regret_tier(row, wc)
        row["regret_tier"] = tier
        row["regret_reason"] = tier_reason
        core_tier, core_reason = apply_cio_core_defer(row)
        row["regret_tier"] = core_tier
        row["regret_reason"] = core_reason
        decisions.append(row)

    decisions.sort(key=lambda x: (-x["inr_freed"], -x["market_value"]))

    sell_rows = [d for d in decisions if d["sell_pct"] > 0]
    tier_core = [d for d in sell_rows if d["regret_tier"] == "A_core"]
    tier_core_defer = [d for d in sell_rows if d["regret_tier"] == "A_core_defer"]
    tier_a_standard = tier_core + tier_core_defer
    tier_b = [d for d in sell_rows if d["regret_tier"] == "B_optional"]
    tier_c = [d for d in sell_rows if d["regret_tier"] == "C_defer"]

    def tier_stats(rows: list[dict]) -> dict:
        return {
            "count": len(rows),
            "inr_freed": round(sum(d["inr_freed"] for d in rows), 2),
            "pnl_if_sold": round(
                sum(d["pnl_if_sold"] or 0 for d in rows), 2
            ),
        }

    doc = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "policy": {
            "mos_hold_floor": MOS_HOLD_FLOOR,
            "mos_full_trim": MOS_FULL_TRIM,
            "micro_mv": MICRO_MV,
            "wc_defer_threshold": WC_DEFER_THRESHOLD,
            "execution": "regret_minimized",
        },
        "regret_summary": {
            "A_core": tier_stats(tier_core),
            "A_today": tier_stats(tier_a_standard),
            "A_core_defer": tier_stats(tier_core_defer),
            "B_optional": tier_stats(tier_b),
            "C_defer": tier_stats(tier_c),
        },
        "summary": {
            "positions": len(decisions),
            "sell_100": sum(1 for d in decisions if d["sell_pct"] == 100),
            "trim_50": sum(1 for d in decisions if d["sell_pct"] == 50),
            "hold": sum(1 for d in decisions if d["sell_pct"] == 0),
            "inr_freed_total": round(freed_total, 2),
            "inr_freed_core": tier_stats(tier_core)["inr_freed"],
            "inr_freed_today": tier_stats(tier_a_standard)["inr_freed"],
            "inr_remaining": round(
                sum(d["market_value"] for d in decisions) - freed_total, 2
            ),
        },
        "redeployment_priorities": [
            {"ticker": "INDIAMART", "priority": 1, "note": "Only COMPOUND; in buy zone"},
            {"ticker": "REPCOHOME", "priority": 2, "note": "Already held; size to 2-3% book"},
            {"ticker": "JYOTHYLAB", "priority": 3, "note": "At buy-below; hold/add small"},
        ],
        "decisions": decisions,
    }
    OUT_DEC.write_text(json.dumps(doc, indent=2))

    write_execution_csv(OUT_CSV, sell_rows)
    write_execution_csv(OUT_CORE_CSV, tier_core)
    write_execution_csv(OUT_TODAY_CSV, tier_a_standard)
    write_execution_csv(OUT_OPTIONAL_CSV, tier_b)

    OUT_SUMMARY.write_text(json.dumps({
        "as_of": doc["as_of"],
        "summary": doc["summary"],
        "regret_summary": doc["regret_summary"],
        "redeployment_priorities": doc["redeployment_priorities"],
        "top_holds": [
            {k: d[k] for k in ("ticker", "market_value", "verdict", "mos_pct", "conv", "rationale")}
            for d in sorted(
                [x for x in decisions if x["sell_pct"] == 0],
                key=lambda x: -x["market_value"],
            )[:10]
        ],
    }, indent=2))

    print(f"wrote {OUT_DEC} freed={doc['summary']['inr_freed_total']:,.0f}")
    print(f"wrote {OUT_CSV} rows={len(sell_rows)}")
    print(f"wrote {OUT_CORE_CSV} tier_core={len(tier_core)} freed={tier_stats(tier_core)['inr_freed']:,.0f}")
    print(f"wrote {OUT_TODAY_CSV} tier_A={len(tier_a_standard)} freed={tier_stats(tier_a_standard)['inr_freed']:,.0f}")
    print(f"wrote {OUT_OPTIONAL_CSV} tier_B={len(tier_b)}")
    print(f"wrote {OUT_SUMMARY}")

    # Regenerate canvas DATA embed
    try:
        import subprocess
        subprocess.run(
            [sys.executable, str(ROOT / "data/scripts/build_sell_sweep_canvas.py")],
            check=True,
            cwd=ROOT,
        )
    except (subprocess.CalledProcessError, OSError) as e:
        print(f"warn: canvas rebuild failed: {e}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
