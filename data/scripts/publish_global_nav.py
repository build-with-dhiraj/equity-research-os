#!/usr/bin/env python3
"""publish_global_nav.py — sanctioned 🌍 Global tab NAV publisher (PW-15).

Reads data/state/global_tab_nav.json + data/config/global_tab.json, builds
write_col_global.mjs payloads (one column per invocation). Live writes follow
PUBLISH_SHEET=1 (same gate as 75_publish_refresh_log / stage 4); GLOBAL_TAB_WRITE=1
is a back-compat alias. Default = dry-run.
"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import REPO_ROOT, STATE_DIR, CONFIG_DIR, BRIDGE  # noqa: E402

import argparse
import json
import os
import subprocess
import tempfile

CONFIG_PATH = CONFIG_DIR / "global_tab.json"
DEFAULT_CACHE = STATE_DIR / "global_tab_nav.json"
BACKUP_ROOT = REPO_ROOT / "extracted" / "dengine"
NODE_BIN = os.environ.get("NODE_BIN", "node")
NODE_WRITER = BRIDGE / "write_col_global.mjs"
ENV_WRITE_FLAG = "GLOBAL_TAB_WRITE"
PUBLISH_SHEET_FLAG = "PUBLISH_SHEET"
LOCKED_DASHBOARD_GID = 1722681272


def _publish_live() -> bool:
    """True when the refresh loop has sheet publish armed (mirrors 75_publish_refresh_log)."""
    if os.environ.get(ENV_WRITE_FLAG, "") in ("1", "true", "True"):
        return True
    return os.environ.get(PUBLISH_SHEET_FLAG, "") not in ("", "0", "false", "False")


def _format_nav(nav: float) -> str:
    return f"₹{nav:,.2f}"


def build_payloads(config: dict, cache: dict) -> list[dict]:
    """Return single-column payloads: freshness stamp + optional live NAV column."""
    ss = config["spreadsheet_id"]
    gid = config["tab_gid"]
    title = config.get("tab_title", "🌍 Global & Passive Base")
    ts = __import__("datetime").datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    backup = str(BACKUP_ROOT / f"backup_global_{ts}")

    payloads: list[dict] = []

    fs = config.get("freshness_stamp") or config.get("as_of", {})
    fr, fc = fs.get("row_index"), fs.get("col_index", 0)
    if fr is not None and fc is not None:
        payloads.append({
            "spreadsheetId": ss,
            "targetGid": gid,
            "tabTitle": title,
            "colIndex": fc,
            "rows": [{"rowIndex": fr, "value": cache.get("as_of_stamp", "")}],
            "backupDir": backup + "_freshness",
        })

    nav_col = config.get("live_nav_col_index", 6)
    nav_rows = []
    for fund in cache.get("funds", []):
        ri, nav = fund.get("tab_row_index"), fund.get("nav")
        if ri is None or nav is None:
            continue
        nav_rows.append({"rowIndex": ri, "value": _format_nav(float(nav))})

    if nav_rows:
        payloads.append({
            "spreadsheetId": ss,
            "targetGid": gid,
            "tabTitle": title,
            "colIndex": nav_col,
            "rows": nav_rows,
            "backupDir": backup + "_live",
        })

    return payloads


def invoke_writer(payload: dict, live: bool) -> int:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(payload, tf)
        path = tf.name
    try:
        cmd = [NODE_BIN, str(NODE_WRITER), path]
        if not live:
            cmd.append("--dry-run")
        env = os.environ.copy()
        if live:
            env[ENV_WRITE_FLAG] = "1"
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
        if r.stdout:
            print(r.stdout, end="")
        if r.stderr:
            print(r.stderr, file=sys.stderr, end="")
        return r.returncode
    finally:
        Path(path).unlink(missing_ok=True)


def run(cache_path: Path, live: bool) -> int:
    if not cache_path.exists():
        print(f"[publish_global_nav] cache missing: {cache_path} — skip", file=sys.stderr)
        return 0
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    payloads = build_payloads(config, cache)
    if not payloads:
        print("[publish_global_nav] nothing to publish")
        return 0
    rc = 0
    for i, p in enumerate(payloads):
        if int(p["targetGid"]) == LOCKED_DASHBOARD_GID:
            raise RuntimeError("payload targets LOCKED dashboard gid — refused")
        print(f"[publish_global_nav] payload {i + 1}/{len(payloads)} col={p['colIndex']} "
              f"rows={len(p['rows'])} live={live}")
        rc |= invoke_writer(p, live)
    return rc


def _self_test() -> int:
    cfg = {
        "spreadsheet_id": "test-ss",
        "tab_gid": 1626172876,
        "tab_title": "🌍 Global & Passive Base",
        "freshness_stamp": {"row_index": 1, "col_index": 0},
        "live_nav_col_index": 6,
        "funds": [],
    }
    cache = {
        "as_of_stamp": "NAV fresh for 1/1 funds · test",
        "funds": [{"scheme": "X", "tab_row_index": 31, "nav": 42.5, "status": "fresh"}],
    }
    payloads = build_payloads(cfg, cache)
    assert len(payloads) == 2
    for p in payloads:
        assert int(p["targetGid"]) != LOCKED_DASHBOARD_GID
        assert p["targetGid"] == 1626172876
    assert payloads[0]["colIndex"] == 0
    assert payloads[1]["colIndex"] == 6 and payloads[1]["rows"][0]["value"] == "₹42.50"
    cache2 = {"as_of_stamp": "DEGRADED", "funds": [{"tab_row_index": 31, "nav": None}]}
    assert len(build_payloads(cfg, cache2)) == 1
    print("[publish_global_nav] SELF-TEST PASS — payloads never target dashboard gid")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Publish global sleeve NAV to the 🌍 tab (PW-15).")
    ap.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="force dry-run even if env flag set")
    args = ap.parse_args()
    if args.self_test:
        return _self_test()
    live = _publish_live() and not args.dry_run
    return run(args.cache, live)


if __name__ == "__main__":
    raise SystemExit(main())
