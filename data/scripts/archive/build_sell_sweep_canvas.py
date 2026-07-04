#!/usr/bin/env python3
"""Regenerate sell-sweep.canvas.tsx DATA from sell_sweep_decisions.json."""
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
from pathlib import Path

DEC = REPO_ROOT / "extracted/portfolio/sell_sweep_decisions.json"
BRAIN = REPO_ROOT / "extracted/portfolio/sell_sweep_brain_notes.json"
DEMO = REPO_ROOT / "extracted/portfolio/democratic_board/democratic_decisions.json"
DEMO_SUM = REPO_ROOT / "extracted/portfolio/democratic_sell_summary.json"
# NOTE: the original Cursor-canvas host (~/.cursor/projects/.../canvases/) is DEFUNCT —
# Cursor was uninstalled and that path no longer exists. This script now writes the
# regenerated canvas data to an in-repo location so it still produces an artifact;
# the live .tsx canvas viewer feature is no longer wired up.
CANVAS = EXTRACTED_DIR / "portfolio/sell-sweep.canvas.tsx"


def pnl(d: dict) -> float | None:
    a, l, u = d.get("avg_cost"), d.get("live_price"), d.get("units_to_sell")
    if a and l and u:
        return round((float(l) - float(a)) * u, 0)
    return None


def row(d: dict) -> dict:
    return {
        "ticker": d["ticker"],
        "name": d.get("name", d["ticker"]),
        "action": d["action"],
        "sellPct": d["sell_pct"],
        "units": d["units"],
        "unitsToSell": d["units_to_sell"],
        "mv": round(d["market_value"]),
        "freed": round(d["inr_freed"]),
        "avgCost": d.get("avg_cost"),
        "livePrice": d.get("live_price"),
        "pnl": pnl(d),
        "verdict": d["verdict"],
        "mos": d.get("mos_pct"),
        "conv": d.get("conv"),
        "tier": d.get("regret_tier", ""),
        "tierReason": d.get("regret_reason", ""),
        "rationale": (d.get("rationale") or "")[:100],
    }


def demo_row(d: dict) -> dict:
    return {
        "ticker": d["ticker"],
        "name": d.get("name", d["ticker"]),
        "action": d["action"],
        "sellPct": d["sell_pct"],
        "units": d["units"],
        "unitsToSell": d["units_to_sell"],
        "mv": round(d.get("market_value") or 0),
        "freed": round(d["inr_freed"]),
        "pnl": round(d["pnl_if_sold"]) if d.get("pnl_if_sold") is not None else None,
        "verdict": d.get("verdict"),
        "conv": d.get("conv"),
        "tier": d.get("tier", ""),
        "finalBallot": d.get("final_ballot"),
        "voteMargin": d.get("vote_margin"),
        "whyFor": (d.get("why_for") or "")[:120],
        "whyAgainst": (d.get("why_against") or "")[:120],
    }


def main() -> int:
    doc = json.loads(DEC.read_text())
    brain = json.loads(BRAIN.read_text()) if BRAIN.exists() else {}
    tiers = doc.get("regret_summary", {})
    decisions = doc["decisions"]

    by_tier = {"A_core": [], "A_today": [], "A_core_defer": [], "B_optional": [], "C_defer": []}
    for d in decisions:
        t = d.get("regret_tier", "C_defer")
        if d["sell_pct"] <= 0:
            continue
        by_tier.setdefault(t, []).append(row(d))

    # Standard Tier A = core + deferred-from-core (for comparison tab)
    standard = by_tier.get("A_core", []) + by_tier.get("A_core_defer", [])

    holds = [
        {
            "ticker": d["ticker"],
            "mv": round(d["market_value"]),
            "mos": d.get("mos_pct"),
            "conv": d.get("conv"),
            "verdict": d["verdict"],
            "rationale": (d.get("rationale") or "")[:80],
            "brain": (brain.get(d["ticker"], {}).get("top_principles") or [])[:2],
        }
        for d in sorted(
            [x for x in decisions if x["sell_pct"] == 0],
            key=lambda x: -x["market_value"],
        )[:12]
    ]

    data = {
        "asOf": doc["as_of"][:10],
        "summary": doc["summary"],
        "regretSummary": tiers,
        "redeploy": doc.get("redeployment_priorities")
        or json.loads((ROOT / "extracted/portfolio/sell_sweep_summary.json").read_text()).get(
            "redeployment_priorities", []
        ),
        "core": sorted(by_tier.get("A_core", []), key=lambda x: -x["freed"]),
        "today": sorted(standard, key=lambda x: -x["freed"]),
        "coreDefer": sorted(by_tier.get("A_core_defer", []), key=lambda x: -x["freed"]),
        "optional": sorted(by_tier.get("B_optional", []), key=lambda x: -x["freed"]),
        "defer": sorted(by_tier.get("C_defer", []), key=lambda x: -x["freed"]),
        "holds": holds,
        "brainTrim": {
            k: v.get("top_principles", [])[:2]
            for k, v in brain.items()
            if k in ("MSTC", "TATACOMM", "RELIANCE")
        },
    }

    if DEMO.exists():
        demo_doc = json.loads(DEMO.read_text())
        demo_sum = json.loads(DEMO_SUM.read_text()) if DEMO_SUM.exists() else {}
        demo_decisions = demo_doc.get("decisions", [])
        d_exec = [demo_row(d) for d in demo_decisions if d.get("tier") == "D_execute"]
        d_opt = [demo_row(d) for d in demo_decisions if d.get("tier") == "D_optional"]
        d_hold = [demo_row(d) for d in demo_decisions if d.get("tier") == "D_hold"]
        data["democratic"] = {
            "summary": demo_sum,
            "execute": sorted(d_exec, key=lambda x: -x["freed"]),
            "optional": sorted(d_opt, key=lambda x: -x["freed"]),
            "hold": sorted(d_hold, key=lambda x: -x["mv"]),
        }

    template = CANVAS.read_text() if CANVAS.exists() else ""
    marker = "const DATA = "
    start = template.find(marker)
    if start < 0:
        print("ERROR: canvas template missing DATA const", file=__import__("sys").stderr)
        return 1
    end = template.find(";\n\nfunction inr", start)
    if end < 0:
        end = template.find(";\n\nexport", start)
    new_data = f"const DATA = {json.dumps(data, separators=(',', ':'))}"
    CANVAS.write_text(template[:start] + new_data + template[end:])
    print(f"updated {CANVAS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
