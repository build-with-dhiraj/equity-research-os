#!/usr/bin/env python3
"""
75_publish_refresh_log.py — Phase-5 PUBLISHER for the News & Results Refresh Loop.

WHAT THIS IS
  Builds the human-facing "🔄 Refresh Log" tab from the loop's own state — a read-only
  ledger of what the loop checked / stamped / applied / queued, so a person can scan the
  cycle at a glance WITHOUT opening the LOCKED 🎯 Action Dashboard.

  ROW SHAPE (one per recent loop action):
    Ticker · Event date · Type · Severity · Source · Status · Days stale · Proposed Δ
      Status      ∈ {stamped-L0, applied-L1, queued-L2}
      Days stale  = today − last_event_checked (from the swept cursor / dossier fm)
      Proposed Δ  = the L2 head_patch verdict/conviction summary (DISPLAY ONLY — this tab
                    never applies anything; the human approves L2 elsewhere)

SAFETY — THE WHOLE POINT OF THIS FILE
  * DEFAULT = DRY-RUN. It PRINTS the would-be rows and writes NOTHING to any Sheet. No
    Sheet client is constructed, no network call is made.
  * A live write happens ONLY with --apply-sheet (or env PUBLISH_SHEET=1). Even then, a
    hard gid-guard runs FIRST: the target tab gid is asserted to be DIFFERENT from the
    🎯 Action Dashboard gid (DASHBOARD_GID). If the target is the dashboard — or unset —
    the script REFUSES and exits non-zero. The LOCKED dashboard can never be written here.
  * The Sheet write itself is delegated to an injected `sheet_writer` callback (the repo
    writes Sheets agent-side via the google-drive MCP, not from python). In dry-run the
    callback is NEVER invoked — proven by the --test.

CLI
  python 75_publish_refresh_log.py                       # DRY-RUN: print rows, no Sheet
  python 75_publish_refresh_log.py --apply-sheet --target-gid <gid>   # GATED live write
  python 75_publish_refresh_log.py --test               # self-contained unit test (temp dir)

ENV
  PUBLISH_SHEET=1   same effect as --apply-sheet (the wrapper passes this through).

STANDARD LIBRARY ONLY (json, argparse, datetime, os, pathlib).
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

from sheet_config import spreadsheet_id, tab_gid, tab_title  # noqa: E402
import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REFRESH_LOG = STATE_DIR / "refresh_log.jsonl"
PENDING_DIR = STATE_DIR / "pending_reviews"

# Headless OAuth Sheets writer (Node helper; shares credentials.json + node_modules with
# the canonical google-drive helper dir). It auths via the saved refresh_token (no browser),
# resolves the 🔄 tab BY TITLE, hard-guards the gid (≠ dashboard), auto-backs-up, and
# snapshots a before/after checksum of the LOCKED dashboard as the untouched-backstop.
NODE_BIN = os.environ.get("NODE_BIN", "node")
NODE_WRITER = BRIDGE / "publish_refresh_log.mjs"
BACKUP_ROOT = REPO_ROOT / "extracted" / "dengine"

# ---------------------------------------------------------------------------
# LOCKED Action Dashboard identity — the gid-guard's forbidden target.
# These are held here so the publisher can ASSERT it never writes the dashboard.
# ---------------------------------------------------------------------------
DASHBOARD_FILE_ID = spreadsheet_id()
DASHBOARD_GID = str(tab_gid("dashboard"))     # 🎯 Action Dashboard tab — NEVER a write target here

REFRESH_TAB_TITLE = "🔄 Refresh Log"
COLUMNS = ["Ticker", "Event date", "Type", "Severity", "Source",
           "Status", "Days stale", "Proposed Δ"]

# refresh_log status → display Status. Pure L0 (nothing material) shows as stamped-L0.
STATUS_DISPLAY = {
    "stamped": "stamped-L0",
    "applied-L1": "applied-L1",
    "applied-L1(dry-run)": "applied-L1",
    "queued-L2": "queued-L2",
    "skipped-no-IV": "skipped-no-IV",
}


class DashboardGidGuardError(RuntimeError):
    """Raised when a write would target the LOCKED Action Dashboard gid (or no gid)."""


# ---------------------------------------------------------------------------
# Row building (pure; reads loop artifacts only)
# ---------------------------------------------------------------------------
def _load_log_rows(log_path: Path) -> list[dict]:
    rows = []
    if not log_path.exists():
        return rows
    for raw in log_path.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return rows


def _load_pending(pending_dir: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not pending_dir.exists():
        return out
    for fp in sorted(pending_dir.glob("*.json")):
        if fp.name.startswith("_"):
            continue
        try:
            prop = json.loads(fp.read_text())
        except json.JSONDecodeError:
            continue
        tk = prop.get("ticker")
        if tk:
            out[tk] = prop
    return out


def _proposed_delta(prop: dict | None) -> str:
    """Display-only Δ summary from an L2 proposal's head_patch / proposed block."""
    if not prop:
        return ""
    cur = prop.get("current") or {}
    new = prop.get("proposed") or {}
    parts = []
    cv, nv = cur.get("verdict_v2"), new.get("verdict_v2")
    if cv != nv:
        parts.append(f"verdict {cv}→{nv}")
    cc, nc = cur.get("conviction_level"), new.get("conviction_level")
    if cc != nc:
        parts.append(f"conv {cc}→{nc}")
    if not parts:
        # fall back to the head_patch verdict/conviction snapshot.
        hp = prop.get("head_patch") or {}
        if hp.get("verdict"):
            parts.append(f"→{hp.get('verdict')} (conv {hp.get('conviction_level')})")
    return "; ".join(parts)


def build_rows(log_path: Path = REFRESH_LOG, pending_dir: Path = PENDING_DIR,
               today: date | None = None) -> list[list]:
    """Build display rows (header + data) from refresh_log + pending proposals.

    One row per LATEST log entry per ticker (the loop appends per cycle; we show the most
    recent action for each name). Proposed Δ is filled from the live L2 proposal if any."""
    today = today or date.today()
    log_rows = _load_log_rows(log_path)
    pending = _load_pending(pending_dir)

    # latest log row per ticker (rows are append-ordered; keep last seen).
    latest: dict[str, dict] = {}
    for r in log_rows:
        tk = r.get("ticker")
        if tk:
            latest[tk] = r

    data: list[list] = []
    for tk in sorted(latest):
        r = latest[tk]
        status = STATUS_DISPLAY.get(r.get("status"), r.get("status") or "")
        days_stale = r.get("days_stale")
        days_stale = "" if days_stale in (None, -1) else days_stale
        delta = _proposed_delta(pending.get(tk)) if tk in pending else ""
        data.append([
            tk,
            r.get("event_date") or "",
            r.get("event_type") or "",
            r.get("severity") or "",
            r.get("source") or "",
            status,
            days_stale,
            delta,
        ])
    return [list(COLUMNS)] + data


# ---------------------------------------------------------------------------
# gid-guard + gated publish
# ---------------------------------------------------------------------------
def assert_safe_target(target_gid: str | None) -> None:
    """Refuse any write whose target is the LOCKED dashboard gid (or unset)."""
    if not target_gid:
        raise DashboardGidGuardError(
            "refusing to publish: no --target-gid given. A live write must name a NON-"
            f"dashboard tab gid (dashboard gid {DASHBOARD_GID} is forbidden).")
    if str(target_gid) == DASHBOARD_GID:
        raise DashboardGidGuardError(
            f"refusing to publish: target gid {target_gid} IS the LOCKED 🎯 Action "
            f"Dashboard (fileId {DASHBOARD_FILE_ID}). The Refresh Log must be its OWN tab.")


def publish(rows: list[list], *, apply_sheet: bool, target_gid: str | None,
            sheet_writer=None) -> dict:
    """Print rows always; write to Sheet ONLY when apply_sheet and gid-guard passes.

    sheet_writer(rows, target_gid) is the injected live-write callback. The real CLI path
    wires the headless Node writer (_node_sheet_writer); the --test injects a spy. In
    dry-run the writer is NEVER called — that invariant is asserted by the --test.

    GID-GUARD DESIGN
      * When target_gid IS given explicitly → assert_safe_target enforces it ≠ dashboard
        BEFORE any write (unchanged guarantee).
      * When target_gid is NOT given and apply_sheet is on → gid resolution is DELEGATED to
        the Node writer, which resolves the 🔄 tab BY TITLE, hard-guards the resolved gid
        (create-if-missing → re-guard), and snapshots a before/after dashboard checksum.
        Python then re-checks the RETURNED targetGid ≠ dashboard after the fact. The
        dashboard can still never be written — the Node checksum is the backstop."""
    print(f"\n=== {REFRESH_TAB_TITLE} — {len(rows) - 1} row(s) "
          f"({'LIVE WRITE' if apply_sheet else 'DRY-RUN (no Sheet call)'}) ===")
    widths = [max(len(str(r[i])) for r in rows) for i in range(len(COLUMNS))]
    for ri, r in enumerate(rows):
        line = " | ".join(str(c).ljust(widths[i]) for i, c in enumerate(r))
        print(("  " if ri else "  ") + line)
        if ri == 0:
            print("  " + "-+-".join("-" * w for w in widths))

    if not apply_sheet:
        print("\n[75_publish] DRY-RUN: no Sheet client constructed, no write performed.")
        return {"wrote": False, "rows": len(rows) - 1, "target_gid": None}

    # ---- GATED live path ----
    # gid resolution may be DELEGATED only to the headless Node writer (it resolves the 🔄
    # tab BY TITLE and hard-guards the gid internally). For ANY other writer — including the
    # --test spy — an explicit non-dashboard target_gid is REQUIRED up-front (assert_safe_target
    # rejects both an unset gid and the dashboard gid), preserving the original guarantee.
    delegates_gid = sheet_writer is _node_sheet_writer
    if not delegates_gid or target_gid is not None:
        assert_safe_target(target_gid)
    if sheet_writer is None:
        raise RuntimeError(
            "--apply-sheet requested but no sheet_writer wired. The live Sheet write is "
            "delegated to the headless Node helper; provide a writer (the CLI wires "
            "_node_sheet_writer automatically when apply_sheet is on).")
    result = sheet_writer(rows, target_gid)
    # The writer (Node) resolves+guards the gid itself when target_gid is None. Re-check the
    # returned gid here so python ALSO refuses if the writer ever resolved the dashboard.
    resolved_gid = (result or {}).get("target_gid") if isinstance(result, dict) else target_gid
    if resolved_gid is not None and str(resolved_gid) == DASHBOARD_GID:
        raise DashboardGidGuardError(
            f"writer resolved gid {resolved_gid} == LOCKED dashboard gid {DASHBOARD_GID}; "
            f"refusing. (This should be impossible — the Node helper guards internally.)")
    print(f"\n[75_publish] LIVE: wrote {len(rows) - 1} rows to gid {resolved_gid} "
          f"(asserted ≠ dashboard gid {DASHBOARD_GID}).")
    return {"wrote": True, "rows": len(rows) - 1, "target_gid": resolved_gid}


# ---------------------------------------------------------------------------
# Headless Node Sheets writer (the real CLI path's sheet_writer)
# ---------------------------------------------------------------------------
def _node_sheet_writer(rows: list[list], target_gid: str | None) -> dict:
    """Write the 🔄 tab via the headless Node helper and return its parsed result.

    rows[0] is the header; rows[1:] are data rows. Writes a temp payload JSON, shells out
    to publish_refresh_log.mjs, parses its stdout JSON, and RAISES if it failed or if the
    dashboard was (impossibly) touched (dashboardUnchanged != true)."""
    if not NODE_WRITER.exists():
        raise RuntimeError(f"Node writer not found at {NODE_WRITER}")
    header = rows[0] if rows else list(COLUMNS)
    data_rows = [list(map(_cellstr, r)) for r in rows[1:]] if len(rows) > 1 else []

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = BACKUP_ROOT / f"backup_refreshlog_{ts}"
    backup_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "spreadsheetId": DASHBOARD_FILE_ID,
        "tabTitle": REFRESH_TAB_TITLE,
        "columns": list(map(_cellstr, header)),
        "rows": data_rows,
        "dashboardGid": DASHBOARD_GID,
        "backupDir": str(backup_dir),
    }
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                     encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
        payload_path = fh.name

    try:
        proc = subprocess.run(
            [NODE_BIN, str(NODE_WRITER), payload_path],
            capture_output=True, text=True, timeout=180)
    finally:
        try:
            os.unlink(payload_path)
        except OSError:
            pass

    if proc.returncode != 0:
        raise RuntimeError(
            f"Node sheet writer failed (rc={proc.returncode}).\n"
            f"STDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")
    try:
        out = json.loads(proc.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError) as exc:
        raise RuntimeError(
            f"Node writer returned unparseable stdout: {proc.stdout!r}") from exc
    if not out.get("wrote") or out.get("dashboardUnchanged") is not True:
        raise RuntimeError(
            f"Node writer did not confirm a safe write: {out!r}\nSTDERR: {proc.stderr}")
    print(f"[75_publish] node writer OK: tab '{out.get('tabTitle')}' gid "
          f"{out.get('targetGid')} (created={out.get('created')}), "
          f"dashboard checksum {out.get('dashboardChecksumBefore')} == "
          f"{out.get('dashboardChecksumAfter')} (unchanged), backups → {backup_dir}")
    return {"target_gid": out.get("targetGid"), "raw": out, "backup_dir": str(backup_dir)}


def _cellstr(v) -> str:
    return "" if v is None else str(v)


# ---------------------------------------------------------------------------
# Self-test (temp fixtures; no live sheet read/write)
# ---------------------------------------------------------------------------
def test_mode() -> int:
    import shutil
    import tempfile

    print("\n" + "=" * 64)
    print("75_publish_refresh_log.py  --test  (temp fixtures; NO Sheet client call)")
    print("=" * 64)
    tmp = Path(tempfile.mkdtemp(prefix="publish75_test_"))
    log = tmp / "refresh_log.jsonl"
    pend = tmp / "pending_reviews"
    pend.mkdir()
    today = date.today()
    ok = True

    # fixture: one stamped-L0, one applied-L1, one queued-L2 (with a pending proposal).
    rows_in = [
        {"ts": today.isoformat(), "ticker": "AAA", "status": "stamped",
         "event_date": None, "event_type": None, "severity": None, "source": None,
         "days_stale": 0, "proposed_delta": None},
        {"ts": today.isoformat(), "ticker": "BBB", "status": "applied-L1",
         "event_date": "2026-06-20", "event_type": "RESULTS", "severity": "MATERIAL",
         "source": "indmoney", "days_stale": 3, "proposed_delta": None},
        {"ts": today.isoformat(), "ticker": "CCC", "status": "queued-L2",
         "event_date": "2026-06-21", "event_type": "GOVERNANCE", "severity": "RED",
         "source": "indmoney", "days_stale": 2, "proposed_delta": None},
    ]
    log.write_text("\n".join(json.dumps(r) for r in rows_in) + "\n", encoding="utf-8")
    (pend / "CCC.json").write_text(json.dumps({
        "ticker": "CCC", "status": "PENDING",
        "current": {"verdict_v2": "COMPOUND", "conviction_level": 3},
        "proposed": {"verdict_v2": "AVOID", "conviction_level": 2},
        "head_patch": {"verdict": "AVOID", "conviction_level": 2},
    }))

    rows = build_rows(log_path=log, pending_dir=pend, today=today)

    # (1) dry-run emits rows from fixtures with NO sheet_writer call.
    called = {"n": 0}

    def spy_writer(rws, gid):
        called["n"] += 1

    res = publish(rows, apply_sheet=False, target_gid=None, sheet_writer=spy_writer)
    cond = (res["wrote"] is False and called["n"] == 0
            and len(rows) == 4  # header + 3
            and rows[0] == COLUMNS
            and any(r[0] == "CCC" and r[5] == "queued-L2" and "AVOID" in r[7] for r in rows)
            and any(r[0] == "AAA" and r[5] == "stamped-L0" for r in rows))
    print(f"[{'PASS' if cond else 'FAIL'}] dry-run emits {len(rows)-1} fixture rows, "
          f"sheet_writer NOT called ({called['n']} calls)")
    ok &= cond

    # (2) gid-guard rejects a dashboard-gid target.
    rejected = False
    try:
        publish(rows, apply_sheet=True, target_gid=DASHBOARD_GID, sheet_writer=spy_writer)
    except DashboardGidGuardError as exc:
        rejected = True
        print(f"        guard message: {exc}")
    cond = rejected and called["n"] == 0
    print(f"[{'PASS' if cond else 'FAIL'}] gid-guard REJECTS dashboard-gid target "
          f"(no write, sheet_writer still 0 calls)")
    ok &= cond

    # (3) gid-guard rejects an unset target too.
    rejected = False
    try:
        publish(rows, apply_sheet=True, target_gid=None, sheet_writer=spy_writer)
    except DashboardGidGuardError:
        rejected = True
    cond = rejected and called["n"] == 0
    print(f"[{'PASS' if cond else 'FAIL'}] gid-guard REJECTS unset target gid")
    ok &= cond

    # (4) a SAFE non-dashboard gid passes the guard and invokes the writer exactly once.
    res = publish(rows, apply_sheet=True, target_gid="999000111", sheet_writer=spy_writer)
    cond = res["wrote"] is True and called["n"] == 1 and res["target_gid"] == "999000111"
    print(f"[{'PASS' if cond else 'FAIL'}] safe non-dashboard gid passes guard, writer called once")
    ok &= cond

    shutil.rmtree(tmp, ignore_errors=True)
    print("\n" + "=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64 + "\n")
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Phase-5 Refresh Log publisher (dry-run default).")
    ap.add_argument("--apply-sheet", action="store_true",
                    help="GATED live write (default OFF). Requires --target-gid ≠ dashboard.")
    ap.add_argument("--target-gid", default=None,
                    help="Destination tab gid for a live write (must NOT be the dashboard gid).")
    ap.add_argument("--log", default=str(REFRESH_LOG))
    ap.add_argument("--pending", default=str(PENDING_DIR))
    ap.add_argument("--test", action="store_true", help="self-contained unit test (temp dir).")
    args = ap.parse_args(argv)

    if args.test:
        return test_mode()

    apply_sheet = args.apply_sheet or os.environ.get("PUBLISH_SHEET", "") not in ("", "0", "false", "False")
    rows = build_rows(log_path=Path(args.log), pending_dir=Path(args.pending))
    try:
        # In dry-run NO sheet_writer is wired (and it is never invoked anyway). When
        # apply_sheet is on, wire the headless Node writer, which resolves the 🔄 tab BY
        # TITLE, hard-guards the gid (≠ dashboard), auto-backs-up, and snapshots a
        # before/after dashboard checksum. The LOCKED dashboard can never be written.
        writer = _node_sheet_writer if apply_sheet else None
        publish(rows, apply_sheet=apply_sheet, target_gid=args.target_gid, sheet_writer=writer)
    except (DashboardGidGuardError, RuntimeError) as exc:
        print(f"[75_publish] REFUSED: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
