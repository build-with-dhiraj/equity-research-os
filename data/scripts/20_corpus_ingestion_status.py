#!/usr/bin/env python3
"""Report corpus ingestion completion status (JSON for loop watcher)."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path("/Users/Dhiraj/dev/invest")
FAILURES = ROOT / "data/manifests/ingestion-failures.json"
RAW = ROOT / "vault/mentors/warren-buffett/raw"


def main() -> None:
    cnbc = list(RAW.glob("berkshire-cnbc-meeting-*.md"))
    cnbc_ok = sum(1 for p in cnbc if len(p.read_text()) >= 5000)
    partnership = list(RAW.glob("buffett-partnership-letter-*.md"))
    items = json.loads(FAILURES.read_text()).get("items", [])
    unresolved = [f for f in items if not f.get("resolved")]
    actionable = [
        f for f in unresolved
        if f.get("failure_reason") not in {"fetch_fail"}
        or not str(f.get("id", "")).startswith("cnbc-")
    ]

    ingestion_complete = (
        cnbc_ok >= 31
        and len(partnership) >= 13
        and all((RAW / f"berkshire-letter-{y}.md").exists() for y in (1998, 2000, 2001))
        and len(actionable) == 0
    )

    raw_count = len(list(Path(ROOT / "vault/mentors").rglob("raw/*.md")))
    atomic_count = len(list(Path(ROOT / "vault/mentors").rglob("atomic/*.md")))

    out = {
        "ingestion_complete": ingestion_complete,
        "cnbc_meetings": cnbc_ok,
        "partnership_letters": len(partnership),
        "raw_notes": raw_count,
        "atomic_principles": atomic_count,
        "failures_unresolved": len(unresolved),
        "failures_actionable": len(actionable),
    }
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
