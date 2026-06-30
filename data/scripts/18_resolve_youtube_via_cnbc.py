#!/usr/bin/env python3
"""Mark deleted/private Berkshire meeting YouTube failures resolved_via_cnbc when CNBC note exists."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/Users/Dhiraj/dev/invest")
FAILURES = ROOT / "data/manifests/ingestion-failures.json"
RAW = ROOT / "vault/mentors/warren-buffett/raw"
MIN_CHARS = 5000


def meeting_years_in_vault() -> dict[int, str]:
    years: dict[int, str] = {}
    for p in RAW.glob("berkshire-cnbc-meeting-*.md"):
        m = re.search(r"berkshire-cnbc-meeting-(\d{4})", p.name)
        if m and len(p.read_text()) >= MIN_CHARS:
            years[int(m.group(1))] = str(p)
    return years


def year_from_title(title: str) -> int | None:
    m = re.search(r"\b(19\d{2}|20\d{2})\b", title)
    return int(m.group(1)) if m else None


def main() -> None:
    cnbc = meeting_years_in_vault()
    data = json.loads(FAILURES.read_text())
    items = data.get("items") or data.get("failures") or []
    resolved = 0
    for f in items:
        if f.get("resolved") is True or f.get("status") == "resolved":
            continue
        reason = f.get("failure_reason", "")
        if reason not in {"deleted", "private", "unavailable", "no_caption"}:
            continue
        title = f.get("title", "")
        low = title.lower()
        if not any(k in low for k in ("berkshire", "annual meeting", "shareholder meeting", "timesaver")):
            continue
        year = year_from_title(title)
        if not year or year not in cnbc:
            continue
        f["resolved"] = True
        f["resolved_via"] = "cnbc"
        f["resolved_at"] = datetime.now(timezone.utc).isoformat()
        f["canonical_note"] = cnbc[year]
        resolved += 1
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    FAILURES.write_text(json.dumps(data, indent=2))
    print(json.dumps({"resolved_via_cnbc": resolved, "cnbc_years": sorted(cnbc)}, indent=2))


if __name__ == "__main__":
    main()
