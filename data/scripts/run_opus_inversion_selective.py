#!/usr/bin/env python3
"""Stage 4 selective Opus inversion for COMPOUND/FOREVER candidates (default demote)."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dossier_fm import get_conviction, get_verdict, load_all_dossiers

GRILL_DIR = REPO_ROOT / "extracted/grilling"
PYTHON = REPO_ROOT / ".venv/bin/python"
BRAIN = REPO_ROOT / "data/scripts/32_consult_brain.py"
OUT = REPO_ROOT / "extracted/portfolio/opus_inversion_results.json"


def run_inversion(company: str, model: str, ticker: str) -> dict:
    out = GRILL_DIR / f"{ticker}_inversion.json"
    cmd = [
        str(PYTHON),
        str(BRAIN),
        "--company",
        company,
        "--model",
        model,
        "--step",
        "inversion",
        "--json-out",
        str(out),
    ]
    subprocess.run(cmd, cwd=str(ROOT), check=False)
    if out.exists():
        return json.loads(out.read_text())
    return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="Demote COMPOUND/FOREVER -> WATCH in grade files")
    args = ap.parse_args()

    all_d = load_all_dossiers()
    candidates = []
    for ticker, (_, fm, _) in all_d.items():
        v = get_verdict(fm)
        conv = get_conviction(fm)
        if v in ("COMPOUND", "FOREVER") or (v == "COMPOUND" and conv >= 4):
            candidates.append(ticker)

    results = []
    for ticker in sorted(candidates):
        _, fm, _ = all_d[ticker]
        company = fm.get("company") or ticker
        model = fm.get("brain_model") or "general"
        inv = run_inversion(company, model, ticker)
        # Default demote unless inversion JSON explicitly supports tier
        demote = True
        for p in inv.get("principles") or []:
            claim = (p.get("claim") or "").lower()
            if "forever" in claim and "hold" in claim and "wonderful" in claim:
                demote = False
                break
        action = "demote_to_WATCH" if demote else "keep"
        results.append({"ticker": ticker, "verdict": get_verdict(fm), "action": action})
        print(f"{ticker}: {get_verdict(fm)} -> {action}")

    OUT.write_text(json.dumps(results, indent=2))
    forever = [r for r in results if r["verdict"] == "FOREVER"]
    print(f"candidates={len(candidates)} forever={len(forever)} demoted={sum(1 for r in results if r['action']=='demote_to_WATCH')}")

    if args.apply:
        from apply_head_window_grade import apply_grade
        from run_head_window_batch import build_grade
        import json as _json

        model_map = _json.loads((ROOT / "extracted/portfolio/head_window_model_map.json").read_text())
        for r in results:
            if r["action"] != "demote_to_WATCH":
                continue
            grade = build_grade(r["ticker"], model_map, run_brain_consult=False)
            grade["verdict"] = "WATCH"
            apply_grade(grade, strict_slugs=False)
            print("applied demote", r["ticker"])


if __name__ == "__main__":
    main()
