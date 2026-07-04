#!/usr/bin/env python3
"""Compare CIO Core execution vs democratic board outcomes."""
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

CORE_CSV = REPO_ROOT / "extracted/portfolio/sell_sweep_execution_core.csv"
DEMO_JSON = REPO_ROOT / "extracted/portfolio/democratic_board/democratic_decisions.json"
OUT = REPO_ROOT / "extracted/portfolio/cio_vs_democratic_diff.csv"


def load_core() -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not CORE_CSV.exists():
        return out
    with CORE_CSV.open() as f:
        for row in csv.DictReader(f):
            action = row["action"]
            sell = int(row["sell_pct"])
            if action == "HOLD" or sell == 0:
                key = "HOLD"
            else:
                key = f"{action}_{sell}"
            out[row["ticker"]] = {
                "action": action,
                "sell_pct": sell,
                "key": key,
            }
    return out


def demo_key(d: dict) -> str:
    if d["sell_pct"] == 0:
        return "HOLD"
    return f"{d['action']}_{d['sell_pct']}"


def directors_flipped(ticker: str, cio_sell: bool, demo_sell: bool) -> int:
    """Count directors whose ballot aligns with democratic vs would oppose CIO action."""
    votes_dir = ROOT / "extracted/portfolio/democratic_board/votes" / ticker
    if not votes_dir.exists():
        return 0
    flipped = 0
    for p in votes_dir.glob("*.json"):
        if p.name.endswith("_runoff.json"):
            continue
        v = json.loads(p.read_text())
        b = v.get("ballot", "ABSTAIN")
        if b == "ABSTAIN":
            continue
        demo_execute = b in ("SELL_100", "TRIM_50")
        if demo_execute != demo_sell:
            continue
        cio_execute = cio_sell
        if demo_execute != cio_execute:
            flipped += 1
    return flipped


def main() -> int:
    demo_doc = json.loads(DEMO_JSON.read_text())
    core = load_core()

    rows = []
    for d in demo_doc["decisions"]:
        t = d["ticker"]
        c = core.get(t, {"action": "HOLD", "sell_pct": 0, "key": "HOLD"})
        dk = demo_key(d)
        cio_action = c["key"]
        demo_action = dk
        cio_sell = c["sell_pct"] > 0
        demo_sell = d["sell_pct"] > 0
        rows.append({
            "ticker": t,
            "name": d.get("name", t),
            "cio_core_action": cio_action,
            "democratic_action": demo_action,
            "democratic_tier": d.get("tier"),
            "vote_margin": d.get("vote_margin"),
            "final_ballot": d.get("final_ballot"),
            "directors_flipped": directors_flipped(t, cio_sell, demo_sell),
            "delta": "same" if cio_action == demo_action else "diverge",
        })

    rows.sort(key=lambda r: (-r["directors_flipped"], r["ticker"]))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else [])
        w.writeheader()
        w.writerows(rows)

    diverge = sum(1 for r in rows if r["delta"] == "diverge")
    print(json.dumps({
        "as_of": datetime.now(timezone.utc).isoformat(),
        "total": len(rows),
        "diverge": diverge,
        "out": str(OUT.relative_to(ROOT)),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
