#!/usr/bin/env python3
"""Merge all head_window_grades/**/*.json into one array."""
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

GRADES = REPO_ROOT / "extracted/portfolio/head_window_grades"
OUT = REPO_ROOT / "extracted/portfolio/v2_head_window_grades_full.json"


def main():
    rows = []
    seen = set()
    for fp in sorted(GRADES.rglob("*.json")):
        g = json.loads(fp.read_text())
        t = g.get("ticker")
        if not t or t in seen:
            continue
        seen.add(t)
        rows.append(g)
    OUT.write_text(json.dumps(rows, indent=2))
    print(f"merged {len(rows)} grades -> {OUT}")


if __name__ == "__main__":
    main()
