#!/usr/bin/env python3
"""
build_sweep_universe.py — refresh the tracked DASHBOARD sweep-universe snapshot.

WHY THIS EXISTS
  The News & Results Refresh Loop should sweep the FULL Action Dashboard (~241 names),
  not just the ~90 INDmoney holdings. The dashboard is the canonical "what am I tracking"
  surface; every name on it deserves decay-prevention, and a NEWLY-ONBOARDED dashboard row
  must auto-join the sweep next cycle with NO manual step.

  The 73_refresh_held_universe.py snapshot answers "what do I OWN" (held semantics, used for
  the AVOID-owned→SELL col-N word). THIS builder answers the broader "what is on the
  dashboard" (sweep semantics). Both are tracked manifests the resolver reads cheaply; the
  loop's sweep set is their union (held_universe.py::sweep_tickers).

  Mirror of 73_refresh_held_universe.py, but the source is the LIVE dashboard col B instead
  of a saved INDmoney dump — re-derived from the live sheet EVERY cycle so onboards auto-join.

SOURCE  the LIVE Action Dashboard, col B (ticker), DATA ROWS ONLY.
  fileId 1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY, tab "🎯 Action Dashboard".
  Data rows are B4 .. last-data-row; a legend sits at rows >= ~246 (a blank separator row,
  then label/author cells). We EXCLUDE the legend (see legend-boundary detection below).
  Read uses the tools/sheets-bridge OAuth refresh-token (same auth pattern as
  fetch_dashboard_multiples.py / introspect-dashboard.js). READ-ONLY — never writes a cell.

RESOLUTION (deterministic, auditable — mirrors 73's dossier-authority + alias path)
  1. Read col B data rows -> raw ticker cells (legend excluded).
  2. Resolve each ticker -> dossier file:
       a. exact ticker match (vault/research/dossiers/<TICKER>.md, by frontmatter `ticker:`),
       b. else the dossier whose frontmatter `aliases:` list contains the dashboard ticker
          (e.g. dashboard ZOMATO -> ETERNAL.md via `aliases: [ZOMATO]`),
       c. else a small explicit ALIAS_MAP for dashboard cells whose ticker differs from the
          dossier stem AND is not yet carried as a dossier alias (IGIL->IGI verified).
  3. For each resolved ticker: pull `brain_model` + `company` from the dossier frontmatter,
     and flag held = (ticker in held_universe.json.resolved).
  4. Any data-row cell with NO dossier is recorded under "no_dossier" (NEVER silently
     dropped) — expect ~0, every dashboard name should have a dossier.

DEGRADE-SAFE
  If the LIVE dashboard read fails (network / auth / node missing / empty), this builder
  KEEPS the existing data/manifests/dashboard_universe.json untouched and warns LOUDLY to
  stderr (exit 1). It NEVER overwrites a good manifest with a shrunk/empty one — the sweep
  universe can never silently shrink because the sheet was briefly unreachable.

OUTPUT  data/manifests/dashboard_universe.json  (TRACKED, like held_universe.json)
  {
    "generated_at": "<iso>",
    "source": "dashboard:colB(live)",
    "resolved": ["3MINDIA", "AWL", ...],        # all sweepable dashboard tickers w/ dossier
    "held": ["AWL", "BEL", ...],                 # resolved ∩ held_universe.resolved
    "tickers": { "AWL": {"dossier": "AWL.md", "brain_model": "...",
                          "company": "...", "held": true}, ... },
    "alias_resolved": { "ZOMATO": "ETERNAL", "IGIL": "IGI", ... },
    "no_dossier": [],                            # data-row cells lacking a dossier (~0)
    "stats": {...}
  }

CLI
  python build_sweep_universe.py                 # read live dashboard -> write manifest
  python build_sweep_universe.py --dry-run       # print resolution, do NOT write
  python build_sweep_universe.py --test          # self-contained unit test (fixture rows)

STANDARD LIBRARY ONLY (json, re, subprocess, argparse, datetime, pathlib).
"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

from nse_symbols import dashboard_ticker_aliases  # noqa: E402
from sheet_config import spreadsheet_id, tab_title  # noqa: E402
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SNAPSHOT = MANIFESTS_DIR / "dashboard_universe.json"
HELD_SNAPSHOT = MANIFESTS_DIR / "held_universe.json"

SPREADSHEET_ID = spreadsheet_id()
SHEET_TAB = tab_title("dashboard")
# Data rows start at B4 (rows 1-2 banner/spacer, row 3 header "Stock"). We read a generous
# window and detect the legend boundary in python, so a few extra/changed rows never break us.
FIRST_DATA_ROW = 4
READ_RANGE = "B1:B400"

# Dashboard ticker cells whose value differs from the resolved dossier stem AND which the
# dossier does NOT (yet) carry under its `aliases:` list. Verified mappings only — never
# guess. (ZOMATO is resolved via ETERNAL.md's `aliases:[ZOMATO]`, so it is NOT needed here;
# IGIL is kept as a belt-and-braces fallback in case the dossier alias is ever dropped.)
ALIAS_MAP = dashboard_ticker_aliases()

# Legend label/author cells that may appear in col B below the data block. Used ONLY as a
# secondary guard; the PRIMARY legend cut is the first blank cell at/after FIRST_DATA_ROW.
_LEGEND_MARKERS = (
    "stock name underlined",
    "substack pick",
    "click → article",
    "plain black = newly added",
)


def _warn(msg: str) -> None:
    print(f"[build_sweep_universe][WARN] {msg}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Frontmatter parse (LOCAL — dossier_fm.parse_frontmatter SKIPS list fields like
# `aliases: [ZOMATO]`, which we specifically need. So we parse here, capturing the
# aliases list too.)
# ---------------------------------------------------------------------------
def _frontmatter(text: str) -> dict[str, object]:
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    out: dict[str, object] = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip().strip('"')
        if v.startswith("[") and v.endswith("]"):
            inner = v[1:-1].strip()
            out[k] = [a.strip().strip('"').strip("'") for a in inner.split(",") if a.strip()]
        else:
            out[k] = v
    return out


def build_dossier_authority(dossier_dir: Path = DOSSIER_DIR) -> dict:
    """Build the ticker→dossier resolution authority from dossier frontmatter.

    Returns {
      "by_ticker": {TICKER: {"file": "<name>.md", "brain_model": ..., "company": ...}},
      "by_alias":  {ALIAS:  TICKER},          # from each dossier's `aliases:` list
    }
    """
    by_ticker: dict[str, dict] = {}
    by_alias: dict[str, str] = {}
    for fp in sorted(dossier_dir.glob("*.md")):
        fm = _frontmatter(fp.read_text(encoding="utf-8", errors="ignore"))
        tk = str(fm.get("ticker") or fp.stem).upper()
        by_ticker[tk] = {
            "file": fp.name,
            "brain_model": str(fm.get("brain_model") or fm.get("model") or "") or None,
            "company": str(fm.get("company") or "") or None,
        }
        aliases = fm.get("aliases") or []
        if isinstance(aliases, str):
            aliases = [aliases]
        for a in aliases:
            au = str(a).upper().strip()
            if au:
                by_alias.setdefault(au, tk)
    return {"by_ticker": by_ticker, "by_alias": by_alias}


# ---------------------------------------------------------------------------
# Live dashboard read (READ-ONLY) + legend exclusion
# ---------------------------------------------------------------------------
_NODE_READ_SCRIPT = r"""
import { google } from 'googleapis';
import { promises as fs } from 'node:fs';
import path from 'node:path';
// With `node -e`, user args start at argv[1] (there is no script-filename slot).
const ROOT = process.argv[1];
const SS = process.argv[2];
const TAB = process.argv[3];
const RANGE = process.argv[4];
const c = JSON.parse(await fs.readFile(path.join(ROOT, 'credentials.json'), 'utf8'));
const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
auth.setCredentials({ refresh_token: c.refresh_token });
const sheets = google.sheets({ version: 'v4', auth });
const r = await sheets.spreadsheets.values.get({
  spreadsheetId: SS,
  range: `'${TAB}'!${RANGE}`,
  valueRenderOption: 'UNFORMATTED_VALUE',
});
// Emit [rowNumber, cellValue] so python can detect the legend boundary by row.
const rows = (r.data.values || []).map((x, i) => [i + 1, x && x[0] != null ? x[0] : '']);
process.stdout.write(JSON.stringify(rows));
"""


# Homebrew / /usr/local node locations to probe when the resolved binary isn't on PATH.
# Under launchd the plist PATH (.venv/bin:/usr/local/bin:/usr/bin:/bin) lacks /opt/homebrew/bin,
# so a bare `node` raises FileNotFoundError and this builder froze the manifest for days. Mirror
# 75_publish_refresh_log.py's NODE_BIN override, PLUS these fallbacks so the read still resolves.
_NODE_FALLBACKS = ("/opt/homebrew/bin/node", "/usr/local/bin/node")


def resolve_node_bin() -> str:
    """Resolve an executable `node`. Honour NODE_BIN (like 75), else probe PATH, else fallbacks.

    Order: (1) NODE_BIN env if it resolves (absolute path exists, or a name found on PATH),
    (2) a bare `node` on PATH, (3) the Homebrew / /usr/local fallbacks. Raises FileNotFoundError
    with a clear message if none resolve — the caller turns that into keep-old-manifest."""
    env_bin = os.environ.get("NODE_BIN", "node")
    # NODE_BIN may be an absolute path or a bare name; shutil.which resolves both (returns the
    # path unchanged if it is already an executable absolute path).
    resolved = shutil.which(env_bin)
    if resolved:
        return resolved
    for cand in _NODE_FALLBACKS:
        if os.access(cand, os.X_OK):
            return cand
    raise FileNotFoundError(
        f"node not found: NODE_BIN={env_bin!r} did not resolve on PATH and none of "
        f"{_NODE_FALLBACKS} are executable. Install node or set NODE_BIN to its path.")


def read_dashboard_colb_raw(bridge_dir: Path = BRIDGE,
                            spreadsheet_id: str = SPREADSHEET_ID,
                            tab: str = SHEET_TAB,
                            read_range: str = READ_RANGE) -> list[tuple[int, object]]:
    """Read col B from the LIVE dashboard as [(row_number, value), ...]. READ-ONLY.

    Raises on any failure (caller turns that into a degrade-safe keep-old-manifest path)."""
    node_bin = resolve_node_bin()
    out = subprocess.check_output(
        [node_bin, "--input-type=module", "-e", _NODE_READ_SCRIPT,
         "--", str(bridge_dir), spreadsheet_id, tab, read_range],
        cwd=str(bridge_dir),
        text=True,
        stderr=subprocess.PIPE,
    )
    rows = json.loads(out)
    return [(int(r[0]), r[1]) for r in rows]


def extract_data_tickers(rows: list[tuple[int, object]],
                         first_data_row: int = FIRST_DATA_ROW) -> list[str]:
    """Return ticker strings from col-B DATA rows only (legend excluded).

    Legend cut = the FIRST blank cell at/after `first_data_row`. The dashboard's data block is
    contiguous (B4..B<last>), then a blank separator row, then the legend. We stop at that
    first blank, so legend label/author cells (which sit below it) are never included. A
    secondary marker guard drops any obvious legend prose that somehow precedes the blank."""
    tickers: list[str] = []
    for row_no, val in rows:
        if row_no < first_data_row:
            continue
        s = ("" if val is None else str(val)).strip()
        if s == "":
            break  # first blank at/after data start = end of the contiguous data block
        if any(mark in s.lower() for mark in _LEGEND_MARKERS):
            break  # defensive: legend prose -> stop (should already be past the blank)
        tickers.append(s)
    return tickers


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------
def resolve(data_tickers: list[str], authority: dict, held: set[str]) -> dict:
    by_ticker = authority["by_ticker"]
    by_alias = authority["by_alias"]

    resolved: dict[str, dict] = {}     # TICKER -> {dossier, brain_model, company, held}
    alias_resolved: dict[str, str] = {}
    no_dossier: list[str] = []
    seen_raw: set[str] = set()

    for raw in data_tickers:
        tk = raw.upper().strip()
        if not tk or tk in seen_raw:
            continue
        seen_raw.add(tk)

        # (a) exact ticker match
        if tk in by_ticker:
            canon = tk
        # (b) dossier alias list (e.g. ZOMATO -> ETERNAL)
        elif tk in by_alias:
            canon = by_alias[tk]
            alias_resolved[tk] = canon
        # (c) explicit verified alias map (e.g. IGIL -> IGI)
        elif tk in ALIAS_MAP and ALIAS_MAP[tk] in by_ticker:
            canon = ALIAS_MAP[tk]
            alias_resolved[tk] = canon
        else:
            no_dossier.append(tk)
            continue

        info = by_ticker[canon]
        resolved[canon] = {
            "dossier": info["file"],
            "brain_model": info["brain_model"],
            "company": info["company"],
            "held": canon in held,
        }

    resolved_tickers = sorted(resolved.keys())
    held_in_universe = sorted(t for t in resolved_tickers if resolved[t]["held"])

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": "dashboard:colB(live)",
        "dashboard_rows": len(data_tickers),
        "resolved": resolved_tickers,
        "held": held_in_universe,
        "tickers": {t: resolved[t] for t in resolved_tickers},
        "alias_resolved": dict(sorted(alias_resolved.items())),
        "no_dossier": sorted(no_dossier),
        "stats": {
            "dashboard_rows": len(data_tickers),
            "resolved": len(resolved_tickers),
            "held": len(held_in_universe),
            "alias_resolved": len(alias_resolved),
            "no_dossier": len(no_dossier),
        },
    }


def _load_held_resolved(held_snapshot: Path = HELD_SNAPSHOT) -> set[str]:
    """held_universe.json.resolved as an upper-cased set (empty + warn if unreadable)."""
    if not held_snapshot.exists():
        _warn(f"held snapshot {held_snapshot} MISSING — 'held' flags will all be false. "
              f"Run 73_refresh_held_universe.py to restore held semantics.")
        return set()
    try:
        d = json.loads(held_snapshot.read_text())
    except (json.JSONDecodeError, OSError) as exc:
        _warn(f"held snapshot {held_snapshot} UNREADABLE ({exc}) — 'held' flags all false.")
        return set()
    return {str(t).upper() for t in (d.get("resolved") or [])}


# ---------------------------------------------------------------------------
# Self-test (fixture rows -> expected resolved set; no network, no real manifest)
# ---------------------------------------------------------------------------
def test_mode() -> None:
    import tempfile

    print("\n" + "=" * 64)
    print("build_sweep_universe.py  --test mode  (fixture rows, no network)")
    print("=" * 64)

    # ---- frontmatter parser captures the aliases LIST (dossier_fm skips it) ----
    fm = _frontmatter('---\nticker: ETERNAL\ncompany: "Eternal Ltd"\n'
                      'brain_model: platform\naliases: [ZOMATO, ZOMATOOLD]\n---\nbody')
    assert fm["ticker"] == "ETERNAL", fm
    assert fm["aliases"] == ["ZOMATO", "ZOMATOOLD"], fm
    assert fm["brain_model"] == "platform", fm
    print("[PASS] frontmatter parses ticker + aliases list + brain_model")

    # ---- legend exclusion: first blank at/after data start ends the data block ----
    rows = [
        (1, ""), (2, ""), (3, "Stock"),
        (4, "IGI"), (5, "INDIAMART"), (6, "3MINDIA"), (7, "ZOMATO"),
        (8, ""),                       # blank separator -> legend below is excluded
        (9, "Stock name underlined + colored = Substack pick (click → article)"),
        (10, "Sajal Kapoor"), (11, "91capital"),
    ]
    data = extract_data_tickers(rows)
    assert data == ["IGI", "INDIAMART", "3MINDIA", "ZOMATO"], data
    print(f"[PASS] legend exclusion (data rows only: {data})")

    # ---- legend exclusion when prose appears WITHOUT a preceding blank (defensive) ----
    rows2 = [(3, "Stock"), (4, "IGI"), (5, "AWL"),
             (6, "Stock name underlined + colored = Substack pick")]
    assert extract_data_tickers(rows2) == ["IGI", "AWL"], extract_data_tickers(rows2)
    print("[PASS] legend marker guard (prose row stops the block)")

    # ---- resolution: exact, dossier-alias, alias-map, no-dossier ----
    tmp = Path(tempfile.mkdtemp(prefix="sweep_test_"))
    dd = tmp / "dossiers"
    dd.mkdir()
    (dd / "IGI.md").write_text(
        '---\nticker: IGI\ncompany: "International Gemological Institute (India) Ltd"\n'
        'brain_model: commodity-cyclical\n---\nbody', encoding="utf-8")
    (dd / "INDIAMART.md").write_text(
        '---\nticker: INDIAMART\ncompany: "IndiaMART InterMESH Ltd"\n'
        'brain_model: platform\n---\nbody', encoding="utf-8")
    (dd / "ETERNAL.md").write_text(
        '---\nticker: ETERNAL\ncompany: "Eternal Ltd (formerly Zomato)"\n'
        'brain_model: platform\naliases: [ZOMATO]\n---\nbody', encoding="utf-8")
    (dd / "3MINDIA.md").write_text(
        '---\nticker: 3MINDIA\ncompany: "3M India Ltd"\nbrain_model: general\n---\nbody',
        encoding="utf-8")

    authority = build_dossier_authority(dd)
    assert "ZOMATO" in authority["by_alias"], authority["by_alias"]
    assert authority["by_alias"]["ZOMATO"] == "ETERNAL"

    # IGIL (alias-map) -> IGI ; ZOMATO (dossier alias) -> ETERNAL ; FOO has no dossier.
    data_tickers = ["IGI", "IGIL", "INDIAMART", "3MINDIA", "ZOMATO", "FOO"]
    held = {"INDIAMART", "AWL"}        # pretend INDIAMART is held; AWL not on dashboard
    snap = resolve(data_tickers, authority, held)

    assert snap["resolved"] == ["3MINDIA", "ETERNAL", "IGI", "INDIAMART"], snap["resolved"]
    assert snap["no_dossier"] == ["FOO"], snap["no_dossier"]
    assert snap["alias_resolved"] == {"IGIL": "IGI", "ZOMATO": "ETERNAL"}, snap["alias_resolved"]
    assert snap["held"] == ["INDIAMART"], snap["held"]
    assert snap["tickers"]["ETERNAL"]["dossier"] == "ETERNAL.md"
    assert snap["tickers"]["ETERNAL"]["brain_model"] == "platform"
    assert snap["tickers"]["INDIAMART"]["held"] is True
    assert snap["tickers"]["IGI"]["held"] is False
    # IGI matched exactly even though IGIL is also present -> IGI appears ONCE, not duplicated.
    assert snap["resolved"].count("IGI") == 1
    print("[PASS] resolution (exact + dossier-alias + alias-map + no_dossier + held flags)")

    # ---- node-binary resolution (env override / fallback probe / clear error) --------------
    # NEVER invokes real node — resolve_node_bin() only resolves a PATH. We use a FAKE executable
    # file + a scrubbed PATH so the test is deterministic regardless of any system node.
    node_dir = tmp / "nodebin"
    node_dir.mkdir()
    fake_node = node_dir / "node"
    fake_node.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_node.chmod(0o755)

    _saved_env = os.environ.get("NODE_BIN")
    _saved_path = os.environ.get("PATH", "")
    _saved_fallbacks = _NODE_FALLBACKS
    try:
        # (a) NODE_BIN override honoured (absolute path to the fake node) — like 75's NODE_BIN.
        os.environ["NODE_BIN"] = str(fake_node)
        os.environ["PATH"] = "/nonexistent-dir-xyz"       # scrub PATH so only NODE_BIN can win
        assert resolve_node_bin() == str(fake_node), resolve_node_bin()
        print("[PASS] resolve_node_bin honours NODE_BIN override (absolute path)")

        # (b) fallback probe: NODE_BIN bogus + no `node` on PATH -> a probed fallback wins.
        os.environ["NODE_BIN"] = "definitely-not-a-real-binary-xyz"
        globals()["_NODE_FALLBACKS"] = (str(fake_node),)  # point the fallback at the fake node
        assert resolve_node_bin() == str(fake_node), resolve_node_bin()
        print("[PASS] resolve_node_bin falls back to a probed location when PATH lacks node")

        # (c) clear error when nothing resolves (bogus NODE_BIN, scrubbed PATH, no fallbacks).
        globals()["_NODE_FALLBACKS"] = ("/nonexistent/node-a", "/nonexistent/node-b")
        raised = False
        try:
            resolve_node_bin()
        except FileNotFoundError as exc:
            raised = True
            assert "node not found" in str(exc), exc
        assert raised, "expected FileNotFoundError when node cannot be resolved"
        print("[PASS] resolve_node_bin raises a clear FileNotFoundError when node is unresolvable")
    finally:
        globals()["_NODE_FALLBACKS"] = _saved_fallbacks
        if _saved_env is None:
            os.environ.pop("NODE_BIN", None)
        else:
            os.environ["NODE_BIN"] = _saved_env
        os.environ["PATH"] = _saved_path

    # ---- keep-last-good-manifest on a failed live read (degrade-safe) -----------------------
    # main() must return 1 and NOT overwrite the existing manifest when the live read raises.
    good_manifest = {"generated_at": "2020-01-01T00:00:00", "resolved": ["KEEP"], "stats": {}}
    out_path = tmp / "dashboard_universe.json"
    out_path.write_text(json.dumps(good_manifest), encoding="utf-8")
    _saved_reader = globals()["read_dashboard_colb_raw"]
    try:
        def _boom(*_a, **_k):
            raise FileNotFoundError("simulated: node unresolvable")
        globals()["read_dashboard_colb_raw"] = _boom
        rc = main(["--out", str(out_path)])
    finally:
        globals()["read_dashboard_colb_raw"] = _saved_reader
    assert rc == 1, f"expected exit 1 on failed live read, got {rc}"
    kept = json.loads(out_path.read_text())
    assert kept == good_manifest, "manifest was OVERWRITTEN on a failed read (must keep last good)"
    print("[PASS] failed live read keeps the last-good manifest (never shrinks the universe)")

    import shutil
    shutil.rmtree(tmp)
    print("\n" + "=" * 64)
    print("ALL TESTS PASSED")
    print("=" * 64 + "\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Refresh the tracked dashboard sweep-universe snapshot from the LIVE "
                    "Action Dashboard col B (read-only).")
    ap.add_argument("--out", default=str(SNAPSHOT),
                    help=f"Snapshot output path (default: {SNAPSHOT}).")
    ap.add_argument("--dry-run", action="store_true",
                    help="Print the resolution summary but do not write the snapshot.")
    ap.add_argument("--test", action="store_true",
                    help="Run the self-contained unit test (fixture rows, no network).")
    args = ap.parse_args(argv)

    if args.test:
        test_mode()
        return 0

    # --- LIVE read (degrade-safe: keep the old manifest on ANY failure) ---
    try:
        rows = read_dashboard_colb_raw()
    except subprocess.CalledProcessError as exc:
        err = (exc.stderr or "").strip()
        _warn(f"LIVE dashboard read FAILED (node exit {exc.returncode}): {err[:400]}")
        _warn(f"KEEPING existing manifest {Path(args.out)} (never shrinking the universe). "
              f"Sweep continues on the last good snapshot.")
        return 1
    except (OSError, json.JSONDecodeError, FileNotFoundError) as exc:
        _warn(f"LIVE dashboard read FAILED ({type(exc).__name__}: {exc}).")
        _warn(f"KEEPING existing manifest {Path(args.out)} (never shrinking the universe).")
        return 1

    data_tickers = extract_data_tickers(rows)
    if not data_tickers:
        _warn("LIVE dashboard read returned ZERO data-row tickers (legend-only / empty?). "
              f"KEEPING existing manifest {Path(args.out)} (never shrinking the universe).")
        return 1

    authority = build_dossier_authority()
    held = _load_held_resolved()
    snap = resolve(data_tickers, authority, held)

    print("=" * 70)
    print(f"build_sweep_universe — {snap['generated_at']}")
    print("=" * 70)
    st = snap["stats"]
    print(f"dashboard_rows={st['dashboard_rows']}  resolved(sweepable)={st['resolved']}  "
          f"held={st['held']}  alias_resolved={st['alias_resolved']}  "
          f"no_dossier={st['no_dossier']}")
    if snap["alias_resolved"]:
        print("\nalias-resolved dashboard tickers (dashboard -> dossier):")
        for dash, canon in snap["alias_resolved"].items():
            print(f"  {dash} -> {canon}")
    if snap["no_dossier"]:
        print("\nDATA-ROW cells with NO dossier (recorded, NOT swept — expect ~0):")
        for n in snap["no_dossier"]:
            print(f"  - {n}")

    if args.dry_run:
        print("\n[dry-run] snapshot NOT written.")
        return 0

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snap, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nsnapshot written → {out}  ({st['resolved']} sweepable tickers)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
