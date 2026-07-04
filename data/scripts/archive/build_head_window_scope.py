#!/usr/bin/env python3
"""Build prioritized head-window upgrade work queue from metadata audit."""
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

AUDIT = REPO_ROOT / "extracted/portfolio/dossier_v2_metadata_audit_20260619.json"
OUT = REPO_ROOT / "extracted/portfolio/head_window_upgrade_scope.json"

PRIORITY_AVOID_DRIFT = ["EXICOM", "COALINDIA", "JAINRESL", "HINDCOPPER"]
PRIORITY_PARTIAL_MOS = [
    "3MINDIA",
    "NAUKRI",
    "GALAXYSURF",
    "DODLA",
    "SUPREMEIND",
    "GRINDWELL",
    "HONAUT",
    "HERITGFOOD",
    "STARHEALTH",
    "LINDEINDIA",
]
PRIORITY_MISSING_SHEET = ["IGI"]


def main():
    audit = json.loads(AUDIT.read_text())
    not_rankable = {x["ticker"]: x for x in audit.get("not_rankable", [])}
    all_items = {x["ticker"]: x for x in audit.get("all", [])}

    p1 = PRIORITY_AVOID_DRIFT + PRIORITY_PARTIAL_MOS + PRIORITY_MISSING_SHEET
    p1_set = set(p1)

    legacy_conv4 = []
    legacy_conv3 = []
    legacy_conv2 = []
    other = []

    for ticker, meta in not_rankable.items():
        if ticker in p1_set:
            continue
        conv = meta.get("present", {}).get("conviction") or meta.get("sheet_conv") or 2
        tier = meta.get("tier", "")
        if conv >= 4:
            legacy_conv4.append(ticker)
        elif conv == 3:
            legacy_conv3.append(ticker)
        else:
            legacy_conv2.append(ticker)

    # IGI may not be in not_rankable if not on sheet — add explicitly
    targets = sorted(set(not_rankable.keys()) | set(PRIORITY_MISSING_SHEET))

    scope = {
        "total_targets": len(targets),
        "batches": {
            "P1_priority": p1,
            "P2_legacy_conv4": sorted(legacy_conv4),
            "P3_legacy_conv3": sorted(legacy_conv3),
            "P4_legacy_conv2_avoid": sorted(legacy_conv2),
        },
        "all_targets": targets,
        "already_rankable": [
            x["ticker"] for x in all_items.values() if x.get("rankable")
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(scope, indent=2))
    print(json.dumps({k: len(v) if isinstance(v, list) else v for k, v in scope.items()}, indent=2))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
