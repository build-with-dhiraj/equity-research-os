#!/usr/bin/env python3
"""Refresh democratic sell-sweep outputs: aggregate, diff, manifest, canvas."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent


def run(script: str) -> None:
    subprocess.run([sys.executable, str(SCRIPT_DIR / script)], check=True, cwd=REPO_ROOT)


def main() -> int:
    run("aggregate_democratic_votes.py")
    run("build_cio_vs_democratic_diff.py")
    run("build_democratic_manifest.py")
    run("build_sell_sweep_canvas.py")
    print("democratic sell-sweep refresh complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
