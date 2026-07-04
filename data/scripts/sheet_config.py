#!/usr/bin/env python3
"""sheet_config.py — load data/config/sheet_config.json (PW-22)."""
from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import CONFIG_DIR  # noqa: E402

_SHEET_CONFIG_PATH = CONFIG_DIR / "sheet_config.json"


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(_SHEET_CONFIG_PATH.read_text(encoding="utf-8"))


def spreadsheet_id() -> str:
    return str(load()["spreadsheet_id"])


def locked_dashboard_gid() -> int:
    return int(load()["locked_dashboard_gid"])


def tab(key: str) -> dict:
    return dict(load()["tabs"][key])


def tab_gid(key: str) -> int | None:
    g = tab(key).get("gid")
    return int(g) if g is not None else None


def tab_title(key: str) -> str:
    return str(tab(key)["title"])


def tabs_dict() -> dict[str, tuple[str, int]]:
    """All tabs with a gid: {key: (title, gid)}."""
    out = {}
    for key, spec in load()["tabs"].items():
        gid = spec.get("gid")
        if gid is not None:
            out[key] = (str(spec["title"]), int(gid))
    return out


def rerank_tabs_dict() -> dict[str, tuple[str, int]]:
    """82_rerank_guard TABS shape — the three tabs a re-rank touches."""
    return {k: tabs_dict()[k] for k in ("dashboard", "conviction", "deep")}


def node_sheet_vars(*, bridge: str | Path, tab_key: str = "dashboard") -> str:
    """JS const lines (ROOT/SS/TAB) for node -e sheet readers."""
    return (
        f"const ROOT={str(bridge)!r};\n"
        f"const SS={spreadsheet_id()!r};\n"
        f"const TAB={tab_title(tab_key)!r};\n"
    )


def _self_test() -> int:
    ok = True

    def check(label: str, cond: bool) -> None:
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    sid = spreadsheet_id()
    check("spreadsheet_id length 44", len(sid) == 44)
    check("locked_dashboard_gid == 1722681272", locked_dashboard_gid() == 1722681272)
    check("dashboard tab gid matches locked", tab_gid("dashboard") == locked_dashboard_gid())
    check("conviction gid == 1264181600", tab_gid("conviction") == 1264181600)
    check("deep gid == 508986127", tab_gid("deep") == 508986127)
    check("global gid == 1626172876", tab_gid("global") == 1626172876)
    check("refresh_log resolve_by_title", tab("refresh_log").get("resolve_by_title") is True)
    t = tabs_dict()
    check("tabs_dict has dashboard+conviction+deep", all(k in t for k in ("dashboard", "conviction", "deep")))
    rt = rerank_tabs_dict()
    check("rerank_tabs_dict has exactly 3 tabs", len(rt) == 3)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(_self_test())
