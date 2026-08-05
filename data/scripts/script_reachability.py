#!/usr/bin/env python3
"""script_reachability.py — transitive reachability from the 4 launchd roots (PW-23)."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import SCRIPTS_DIR  # noqa: E402

ROOTS = (
    SCRIPTS_DIR / "73_refresh_cycle.sh",
    SCRIPTS_DIR / "heartbeat_check.py",
    SCRIPTS_DIR / "44_price_alerts.py",
    SCRIPTS_DIR / "brain_server_launch.sh",
)

ALWAYS_LIVE = frozenset({
    "repo.py", "nse_symbols.py", "sheet_config.py", "thresholds.py",
    "dossier_fm.py", "held_universe.py", "v2_grade_schema.py",
    "test_skill_commands.py", "script_reachability.py", "fetch_fundamentals.py",
    "test_no_archived_refs.py",
    "screener_polite.py", "apify_common.py", "azure_llm.py",
})

PIN_LIVE = frozenset({
    # Loaded dynamically by 32/33 as `_load("vault_chat", "29_vault_chat.py")`, so
    # the SCRIPT_DIR-literal regex below cannot see them (this blind spot is what
    # archived them in PW-23 and crash-looped the brain daemon).
    "29_vault_chat.py", "30_vault_reranker.py", "31_vault_scoped.py",
    "fetch_global_nav.py", "publish_global_nav.py",
    "sync_deep_value_cells.py",
    "fetch_fundamentals_sweep.py", "84_fetch_fundamentals_timeseries.py",
    "85_compute_dislocation.py", "87_build_digest.py", "80_estimate_iv.py",
    "build_value_digest.sh", "73_write_gate_test.sh", "76_autocommit_refresh.sh",
    "discover_candidates.py",
    "coln_board_align.py", "coln_director_panel.py", "coln_news_segment.py",
    "coln_verdict_word.py", "apply_head_window_grade.py",
    "build_consolidation_publish.py", "build_companion_publish.py",
    "build_consolidation_companion.py", "extract_dashboard_why.py",
})

STDLIB_AND_THIRD = frozenset({
    "sys", "os", "re", "json", "math", "time", "argparse", "subprocess", "importlib",
    "pathlib", "datetime", "collections", "functools", "typing", "warnings", "shlex",
    "hashlib", "sqlite3", "tempfile", "shutil", "glob", "traceback", "uuid", "csv",
    "itertools", "copy", "textwrap", "enum", "dataclasses", "contextlib", "logging",
    "urllib", "http", "socket", "threading", "multiprocessing", "signal", "struct",
    "base64", "hmac", "secrets", "random", "statistics", "decimal", "fractions",
    "yfinance", "pandas", "numpy", "lancedb", "openai", "requests", "yaml",
    "google", "googleapiclient", "lance", "pyarrow", "tiktoken", "httpx", "__future__",
})


def _mod_to_file(mod: str) -> str | None:
    mod = mod.strip()
    if not mod or mod in STDLIB_AND_THIRD:
        return None
    if mod.endswith(".py"):
        return mod
    for name in (f"{mod}.py", f"{mod.split('.')[0]}.py"):
        if (SCRIPTS_DIR / name).is_file():
            return name
    return None


def refs_in_sh(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    out: set[str] = set()
    for m in re.finditer(r'\$\{SCRIPTS\}/([^\s"\']+)', text):
        name = Path(m.group(1)).name
        if name.endswith((".py", ".sh")):
            out.add(name)
    for m in re.finditer(r'data/scripts/([a-zA-Z0-9_./-]+)', text):
        name = Path(m.group(1)).name
        if name.endswith((".py", ".sh")):
            out.add(name)
    for m in re.finditer(r'"(\d{2}_[^"]+\.py)"', text):
        out.add(m.group(1))
    return out


def refs_in_py(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    out: set[str] = set()
    for m in re.finditer(r'importlib\.import_module\(\s*["\']([^"\']+)["\']', text):
        f = _mod_to_file(m.group(1))
        if f:
            out.add(f)
    for m in re.finditer(r'^\s*from\s+([a-zA-Z0-9_]+)\s+import', text, re.M):
        f = _mod_to_file(m.group(1))
        if f:
            out.add(f)
    for m in re.finditer(r'^\s*import\s+([a-zA-Z0-9_]+)(?:\s+as|\s*,|\s*#|$)', text, re.M):
        f = _mod_to_file(m.group(1))
        if f:
            out.add(f)
    for m in re.finditer(r'data/scripts/([a-zA-Z0-9_./-]+\.py)', text):
        out.add(Path(m.group(1)).name)
    for m in re.finditer(r'SCRIPT_DIR\s*/\s*["\']([a-zA-Z0-9_./-]+\.py)["\']', text):
        out.add(Path(m.group(1)).name)
    return out


def reachable_from_roots() -> set[str]:
    seen: set[str] = set()
    queue: list[Path] = [p for p in ROOTS if p.is_file()]
    while queue:
        path = queue.pop(0)
        if path.name in seen:
            continue
        seen.add(path.name)
        refs = refs_in_sh(path) if path.suffix == ".sh" else refs_in_py(path)
        for name in refs:
            child = SCRIPTS_DIR / name
            if child.is_file() and name not in seen:
                queue.append(child)
    seen |= ALWAYS_LIVE | PIN_LIVE
    return seen


def all_script_files() -> set[str]:
    out = {p.name for p in SCRIPTS_DIR.iterdir() if p.is_file() and p.suffix == ".py"}
    out |= {p.name for p in SCRIPTS_DIR.glob("*.sh")}
    return out


def _self_test() -> int:
    live = reachable_from_roots()
    live_hash = __import__("hashlib").sha256("\n".join(sorted(live)).encode()).hexdigest()
    assert "71_refresh_orchestrator.py" in live
    assert "coln_iv_event_gate.py" in live
    assert "82_rerank_guard.py" in live
    assert "33_brain_server.py" in live
    assert "01_enumerate_playlists.py" not in live
    assert (SCRIPTS_DIR / "archive" / "01_enumerate_playlists.py").is_file()
    print(f"[PASS] reachable set size = {len(live)} (hash {live_hash[:12]}…)")
    print(f"[PASS] spine 71/82/33/coln present; corpus 01 absent")
    print(f"[INFO] orphan candidates: {len(all_script_files() - live)}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--list-orphans", action="store_true")
    ap.add_argument("--list-live", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    live = reachable_from_roots()
    if args.list_live:
        for n in sorted(live):
            print(n)
        return 0
    if args.list_orphans:
        for n in sorted(all_script_files() - live):
            print(n)
        return 0
    print(f"live={len(live)} orphans={len(all_script_files() - live)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
