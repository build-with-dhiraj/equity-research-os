#!/usr/bin/env python3
"""repo.py — single path authority for the invest OS repo layout (PW-22).

All runtime path constants derive from this file's location:
  data/scripts/repo.py  ->  REPO_ROOT = parent.parent

Import REPO_ROOT (and derived dirs) everywhere; never hardcode /Users/... in code.
"""
from __future__ import annotations

from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = _SCRIPTS_DIR.parent.parent
SCRIPTS_DIR = REPO_ROOT / "data" / "scripts"
STATE_DIR = REPO_ROOT / "data" / "state"
CONFIG_DIR = REPO_ROOT / "data" / "config"
MANIFESTS_DIR = REPO_ROOT / "data" / "manifests"
BRIDGE = REPO_ROOT / "tools" / "sheets-bridge"
VAULT_DIR = REPO_ROOT / "vault"
DOSSIER_DIR = VAULT_DIR / "research" / "dossiers"
EXTRACTED_DIR = REPO_ROOT / "extracted"
PORTFOLIO_DIR = EXTRACTED_DIR / "portfolio"
LEDGER_DIR = REPO_ROOT / "data" / "ledger"


def _self_test() -> int:
    ok = True

    def check(label: str, cond: bool) -> None:
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    check("REPO_ROOT exists", REPO_ROOT.is_dir())
    check("SCRIPTS_DIR == this package dir", SCRIPTS_DIR == _SCRIPTS_DIR)
    check("STATE_DIR under REPO_ROOT", STATE_DIR == REPO_ROOT / "data" / "state")
    check("CONFIG_DIR under REPO_ROOT", CONFIG_DIR == REPO_ROOT / "data" / "config")
    check("MANIFESTS_DIR under REPO_ROOT", MANIFESTS_DIR == REPO_ROOT / "data" / "manifests")
    check("BRIDGE is tools/sheets-bridge", BRIDGE.name == "sheets-bridge")
    check("DOSSIER_DIR is vault/research/dossiers", DOSSIER_DIR.name == "dossiers")
    check("EXTRACTED_DIR under REPO_ROOT", EXTRACTED_DIR.parent == REPO_ROOT)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    import sys
    sys.exit(_self_test())
