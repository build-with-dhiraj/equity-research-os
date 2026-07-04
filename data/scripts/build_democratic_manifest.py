#!/usr/bin/env python3
"""Build democratic board execution manifest for grill-me approval gate."""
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
from datetime import datetime, timezone
from pathlib import Path

SUMMARY = REPO_ROOT / "extracted/portfolio/democratic_sell_summary.json"
DECISIONS = REPO_ROOT / "extracted/portfolio/democratic_board/democratic_decisions.json"
CSV_EXECUTE = REPO_ROOT / "extracted/portfolio/sell_sweep_execution_democratic.csv"
OUT = REPO_ROOT / "extracted/portfolio/democratic_board_manifest.json"


def main() -> int:
    summary = json.loads(SUMMARY.read_text()) if SUMMARY.exists() else {}
    decisions = json.loads(DECISIONS.read_text()) if DECISIONS.exists() else {"decisions": []}

    execute = [d for d in decisions["decisions"] if d.get("tier") == "D_execute"]
    optional = [d for d in decisions["decisions"] if d.get("tier") == "D_optional"]

    tickers_execute = [d["ticker"] for d in execute]
    tickers_optional = [d["ticker"] for d in optional]

    manifest = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "execution_level": "Democratic D_execute",
        "approval_status": "pending",
        "grill_gate": {
            "step": 4,
            "question": (
                "Execute sell_sweep_execution_democratic.csv (D_execute only, "
                f"{len(execute)} names / ₹{summary.get('inr_freed_execute', 0):,.0f}) "
                "or also include D_optional split names?"
            ),
            "recommendation": (
                "Chairman recommends D_execute only unless you want thin-margin "
                "SELL_100 names where vote margin over HOLD is under 5."
            ),
            "options": [
                {"id": "execute_only", "label": f"D_execute only ({len(execute)} names)"},
                {"id": "execute_plus_optional", "label": f"D_execute + D_optional ({len(execute) + len(optional)} names)"},
                {"id": "hold_all", "label": "Hold all — no democratic execution"},
            ],
        },
        "orders": len(execute),
        "orders_with_optional": len(execute) + len(optional),
        "proceeds_inr": summary.get("inr_freed_execute", 0),
        "pnl_if_sold": summary.get("pnl_if_sold_execute", 0),
        "csv": "extracted/portfolio/sell_sweep_execution_democratic.csv",
        "summary": "extracted/portfolio/democratic_sell_summary.json",
        "decisions": "extracted/portfolio/democratic_board/democratic_decisions.json",
        "cio_diff": "extracted/portfolio/cio_vs_democratic_diff.csv",
        "directors": "data/config/board_directors.json",
        "instructions": [
            "Grill-me approval required before INDmoney orders",
            f"Place {len(execute)} sell/trim orders per sell_sweep_execution_democratic.csv",
            f"Optional: add {len(optional)} D_optional names if vote margins concern you",
            "Run INDmoney preflight: lookup_ind_keys → get_indian_stocks_details → networth_holdings",
        ],
        "tickers_execute": tickers_execute,
        "tickers_optional": tickers_optional,
        "tier_counts": {
            "D_execute": summary.get("D_execute", len(execute)),
            "D_optional": summary.get("D_optional", len(optional)),
            "D_hold": summary.get("D_hold", 0),
            "D_defer": summary.get("D_defer", 0),
            "D_split": summary.get("D_split", 0),
        },
    }

    OUT.write_text(json.dumps(manifest, indent=2))
    print(json.dumps({"wrote": str(OUT.relative_to(ROOT)), "orders": manifest["orders"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
