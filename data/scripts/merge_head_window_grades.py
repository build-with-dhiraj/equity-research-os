#!/usr/bin/env python3
"""Merge all head_window_grades/**/*.json into one array."""
import json
from pathlib import Path

ROOT = Path("/Users/Dhiraj/dev/invest")
GRADES = ROOT / "extracted/portfolio/head_window_grades"
OUT = ROOT / "extracted/portfolio/v2_head_window_grades_full.json"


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
