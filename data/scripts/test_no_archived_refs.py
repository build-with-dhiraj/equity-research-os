#!/usr/bin/env python3
"""test_no_archived_refs.py — live scripts must never load an archived script.

Regression guard for b03ab0d4 (PW-23), which archived ~90 scripts and moved 5 that
were still loaded at runtime -> the brain daemon crash-looped on
`FileNotFoundError: data/scripts/29_vault_chat.py`.

The loads are dynamic (`_load("vault_chat", "29_vault_chat.py")` ->
spec_from_file_location), so they are invisible to import-graph tools. We instead
look for the only thing such a load can be: a string that IS a script filename.

  * .py — ast-parsed, so comments are gone and docstrings are skipped. Only a
    Constant whose whole value is "<name>.py" counts; prose that merely mentions a
    filename ("run sync_col_dm.py --only X") is not a load and does not trip.
  * .sh — reuse script_reachability.refs_in_sh (already extracts ${SCRIPTS}/x.py).

Run: python3 data/scripts/test_no_archived_refs.py
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import SCRIPTS_DIR  # noqa: E402
from script_reachability import refs_in_sh  # noqa: E402

ARCHIVE = SCRIPTS_DIR / "archive"
# script_reachability names an archived script as a FIXTURE (its self-test asserts
# 01_enumerate_playlists.py stayed archived) — a deliberate mention, never a load.
SKIP = {Path(__file__).name, "script_reachability.py"}


def archived_names() -> set[str]:
    return {p.name for p in ARCHIVE.iterdir() if p.suffix in (".py", ".sh")}


def _docstring_nodes(tree: ast.AST) -> set[int]:
    """id() of every Constant node that is a module/class/function docstring."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
                    and isinstance(first.value.value, str):
                out.add(id(first.value))
    return out


def refs_in_py(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    skip = _docstring_nodes(tree)
    return {
        n.value.strip()
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
        and id(n) not in skip and n.value.strip().endswith((".py", ".sh"))
    }


def violations() -> list[tuple[str, str]]:
    archived = archived_names()
    out = []
    for p in sorted(SCRIPTS_DIR.iterdir()):
        if not p.is_file() or p.name in SKIP or p.suffix not in (".py", ".sh"):
            continue
        refs = refs_in_sh(p) if p.suffix == ".sh" else refs_in_py(p)
        for name in sorted(refs & archived):
            if not (SCRIPTS_DIR / name).is_file():   # live twin would win anyway
                out.append((p.name, name))
    return out


def main() -> int:
    bad = violations()
    for caller, target in bad:
        print(f"[FAIL] {caller} loads archived script archive/{target}", file=sys.stderr)
    assert not bad, (f"{len(bad)} live script(s) reference archived files — "
                     f"git mv them back to data/scripts/")
    print(f"[PASS] no live script references any of {len(archived_names())} "
          f"archived scripts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
