#!/usr/bin/env python3
"""
82_rerank_guard.py — Phase-3 GUARDED Stage-6 publish (the only thing allowed to re-rank).

WHAT THIS WRAPS
  The Stage-6 publish runbook that re-orders the LOCKED 🎯 Action Dashboard + its two
  companion tabs:
    build_consolidation_publish.py   -> builds dashboard_order_<tag>.json (sort key
                                        (VERDICT_ORDER, -conv, -mos)) + new_stocks_<tag>.json
    multi_insert_dashboard.js        -> writes the reordered rows to gid 1722681272
    multi_insert_conv.js             -> 🔍 Conviction & MoS v2 (gid 1264181600)
    multi_insert_deep.js             -> Buffett-Munger Deep Ranking (gid 508986127)
    sync_dashboard_extras.js         -> derived extras
    lock-dashboard-style.js          -> re-locks styling

WHY A GUARD (this is the highest-risk action in the whole system)
  A re-rank rewrites WHOLE ROWS. The ONLY legitimate change is row ORDER + col-A rank. A bug
  (or a stale order file) could silently flip a verdict, move a non-rank column, or add/drop
  a ticker. This guard makes that IMPOSSIBLE to do silently. It mirrors write_col_n.mjs's
  defense-in-depth, but for the FULL-ROW reorder, and it keys its checksum by TICKER (not row
  index — the whole point of a reorder is that row indexes change).

THE GUARANTEES (defense in depth)
  1. BACKUP all 3 tabs to a backup dir (JSON grid dump via a node helper) BEFORE anything.
  2. DRY-RUN-DIFF: run multi_insert_dashboard.js --dry-run, capture the proposed order, diff
     proposed-vs-current.
  3. TICKER-KEYED CHECKSUM: build {ticker: (verdict, conv, iv_base)} from the RE-GRADED
     DOSSIERS and from the PROPOSED rows; assert they match PER TICKER. Assert the SET of
     tickers is unchanged (none added/dropped). Assert no carried row would change any cell
     other than rank/order.
  4. ABORT + REVERT on ANY unexpected diff (verdict changed that shouldn't, ticker appeared/
     disappeared, a non-rank column moved).
  5. RERANK_AUTO GATE (DEFAULT OFF): with RERANK_AUTO unset/0 the guard runs the FULL dry-run
     + all assertions + prints the order-diff, then STOPS — NO live write. Only RERANK_AUTO=1
     proceeds to the live publish, and even then re-reads + re-asserts ticker-keyed
     consistency after the write, auto-reverting from backup on any anomaly.

maker≠checker: the guard re-derives the expected {ticker:(verdict,conv,iv_base)} from the
dossiers INDEPENDENTLY (it does not trust the order file's own verdict/conv blindly — it
cross-checks the order file against the dossiers). It does NOT import 80's or 71's decision
functions.

LOUD on any anomaly. Degrade-safe: if the node dry-run can't run (offline), the guard says so
and STOPS (it never proceeds to a live write on a failed dry-run).

PUBLIC API
  build_expected_from_dossiers(tickers, dossiers) -> {ticker: {verdict, conv, iv_base}}
  assert_rerank_safe(current_rows, proposed_rows, expected) -> RerankCheck   (PURE; no I/O)
  run_guard(...) -> dict   (orchestrates backup -> dry-run -> assert -> [gated] live)

CLI
  python 82_rerank_guard.py --tag headwindow            # dry-run + assertions (RERANK_AUTO OFF)
  RERANK_AUTO=1 python 82_rerank_guard.py --tag headwindow   # live publish (guarded)
  python 82_rerank_guard.py --self-test                 # offline, fake runner+grids, no network

STANDARD LIBRARY + repo modules only.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent                       # /Users/Dhiraj/dev/invest
BRIDGE = REPO_ROOT / "tools" / "sheets-bridge"
OUT_DIR = REPO_ROOT / "extracted" / "portfolio"
BACKUP_ROOT = REPO_ROOT / "data" / "state" / "rerank_backups"
# DEGRADED flag (written by 72's freshness gate on a stale/blind news input). If it exists at
# run time the loop's input is NOT fresh, so a re-rank of the LOCKED dashboard must NOT happen —
# 82 is the LAST line of defense here (belt-and-braces to 73's stage-3c gate). See run_guard().
DEGRADED_FLAG = REPO_ROOT / "data" / "state" / "DEGRADED"

SPREADSHEET_ID = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY"
# The THREE tabs a re-rank touches (backed up before any write).
TABS = {
    "dashboard": ("🎯 Action Dashboard", 1722681272),
    "conviction": ("🔍 Conviction & MoS v2", 1264181600),
    "deep": ("Buffett-Munger Deep Ranking", 508986127),
}

# Full-grid backup/restore range per tab — must COVER the whole data block each
# multi_insert_*.js writes, so a restore can put every captured row back verbatim.
#   dashboard: multi_insert_dashboard.js writes A4:P (HEADER_ROWS=4 → data row 4 = rowIndex 3),
#              16 cols A..P, via updateCells (value+format).
#   conviction: multi_insert_conv.js writes A2:U (data row 2 = rowIndex 1), 21 cols A..U.
#   deep: multi_insert_deep.js writes A2:W (data row 2 = rowIndex 1), 23 cols A..W.
# The read window is generously sized (covers the largest plausible data block); empty
# trailing rows are simply skipped on capture (rows with a blank col A are not backed up
# and never restored), so the upper bound only needs to be >= the real data block.
FULL_GRID_RANGES = {
    # key: (last_col_letter, first_data_row_1based, last_row_1based)
    "dashboard": ("P", 4, 400),
    "conviction": ("U", 2, 400),
    "deep": ("W", 2, 400),
}

VERDICT_ORDER = {"FOREVER": 0, "COMPOUND": 1, "WATCH": 2, "AVOID": 3, "TOO_HARD": 4}


# ---------------------------------------------------------------------------
# Pure-logic result type
# ---------------------------------------------------------------------------
@dataclass
class RerankCheck:
    ok: bool
    anomalies: list[str] = field(default_factory=list)
    rank_changes: list[tuple] = field(default_factory=list)   # (ticker, old_rank, new_rank)
    note: str = ""


# ---------------------------------------------------------------------------
# Expected map from the RE-GRADED DOSSIERS (the independent oracle)
# ---------------------------------------------------------------------------
def build_expected_from_dossiers(tickers, dossiers) -> dict:
    """{ticker: {verdict, conv, iv_base}} re-derived INDEPENDENTLY from the dossiers.

    `dossiers` is the load_all_dossiers() mapping {ticker:(path,fm,text)}. This is the
    oracle the proposed rows must MATCH per ticker. We read straight from frontmatter (no
    decision code imported).

    Alias resolution: a live dashboard row may be labelled by an alias (e.g. col-B "ZOMATO")
    whose dossier is filed under its canonical ticker ("ETERNAL", frontmatter aliases:[ZOMATO]).
    We resolve such a row via the SAME alias authority the publish BUILDER uses
    (build_sweep_universe.build_dossier_authority → by_alias, live-label→canonical), so the
    guard's independent oracle and the builder agree on the ticker set (maker≠checker). The
    grade VALUES come from the canonical dossier, but the oracle stays keyed under the LIVE
    label so expected["ZOMATO"] matches the proposed/live ZOMATO row. Degrade-safe: if the
    alias authority can't load, we fall back to no-alias resolution (never crash the guard)."""
    from dossier_fm import get_verdict, get_conviction, get_iv_triple
    by_alias: dict = {}
    try:  # same alias authority as build_consolidation_publish.py — one convention, not two.
        from build_sweep_universe import build_dossier_authority
        by_alias = build_dossier_authority().get("by_alias", {}) or {}
    except Exception as exc:  # noqa: BLE001 — alias-map failure must NOT crash the guard.
        print(f"[82][warn] alias authority unavailable ({exc}); "
              f"oracle will not resolve aliases.", file=sys.stderr)
    out: dict = {}
    for t in tickers:
        rec = dossiers.get(t)
        if rec is None:
            # live label may be an alias (ZOMATO) -> canonical dossier (ETERNAL)
            canon = by_alias.get(str(t).upper())
            if canon:
                rec = dossiers.get(canon)
        if not rec:
            continue
        _fp, fm, text = rec
        _lo, base, _hi = get_iv_triple(fm, text)
        out[t.upper()] = {
            "verdict": (get_verdict(fm) or "WATCH"),
            "conv": int(get_conviction(fm)),
            "iv_base": int(base) if base else 0,
        }
    return out


# ---------------------------------------------------------------------------
# THE CORE ASSERTION (PURE — no I/O; this is what the self-test exercises)
# ---------------------------------------------------------------------------
def assert_rerank_safe(current_rows: list[dict], proposed_rows: list[dict],
                       expected: dict) -> RerankCheck:
    """Assert a proposed re-rank changes ONLY row order + col-A rank, and that every row's
    (verdict, conv, iv_base) matches its re-graded dossier — keyed by TICKER, not row index.

    Args:
      current_rows:  [{ticker, rank, verdict, conv, iv_base, ...}] — the LIVE dashboard now.
      proposed_rows: [{ticker, rank, verdict, conv, iv_base, ...}] — the proposed order.
      expected:      {ticker: {verdict, conv, iv_base}} from build_expected_from_dossiers.

    Returns RerankCheck(ok, anomalies, rank_changes). ok=False means ABORT (the caller must
    not write, or must revert if it already did)."""
    anomalies: list[str] = []

    cur = {str(r["ticker"]).upper(): r for r in current_rows}
    prop = {str(r["ticker"]).upper(): r for r in proposed_rows}

    cur_set, prop_set = set(cur), set(prop)

    # (1) SET of tickers unchanged — none added or dropped by a re-rank.
    added = sorted(prop_set - cur_set)
    dropped = sorted(cur_set - prop_set)
    for t in added:
        anomalies.append(f"ticker APPEARED in proposed order (not on live dashboard): {t}")
    for t in dropped:
        anomalies.append(f"ticker DISAPPEARED from proposed order (was on dashboard): {t}")

    # (2) per-ticker: verdict/conv/iv_base must match the re-graded DOSSIER (the oracle), and
    #     must be unchanged vs the live row EXCEPT through that oracle (a re-rank carries the
    #     dossier's CURRENT grade — it must not invent a different verdict/conv/iv for a row).
    for t in sorted(prop_set & cur_set):
        pr = prop[t]
        exp = expected.get(t)
        if exp is None:
            anomalies.append(f"{t}: no re-graded dossier oracle for a carried row "
                             f"(cannot verify verdict/conv/iv)")
            continue
        for field_name in ("verdict", "conv", "iv_base"):
            pv = _norm(pr.get(field_name), field_name)
            ev = _norm(exp.get(field_name), field_name)
            if pv != ev:
                anomalies.append(
                    f"{t}: proposed {field_name}={pv!r} != dossier oracle {field_name}={ev!r} "
                    f"(a re-rank must carry the dossier grade verbatim)")

    # (3) no carried row may change a NON-rank, NON-order cell. We compare every key present
    #     in BOTH the current and proposed row EXCEPT rank/order; any difference is an
    #     unexpected column move. (verdict/conv/iv changes are already covered above against
    #     the oracle; here we also catch any OTHER carried column drifting, e.g. company/why.)
    rank_keys = {"rank", "order", "row", "rowIndex", "is_new"}
    for t in sorted(prop_set & cur_set):
        cr, pr = cur[t], prop[t]
        for k in set(cr) & set(pr):
            if k in rank_keys:
                continue
            if _norm(cr.get(k), k) != _norm(pr.get(k), k):
                # verdict/conv/iv already reported via the oracle; only add OTHERS here to
                # avoid duplicate noise, but DO report them (defense in depth).
                if k not in ("verdict", "conv", "iv_base"):
                    anomalies.append(
                        f"{t}: non-rank column '{k}' changed on a carried row "
                        f"({cr.get(k)!r} -> {pr.get(k)!r})")

    # rank changes (informational; a re-rank is EXPECTED to move ranks).
    rank_changes = []
    for t in sorted(prop_set & cur_set):
        old_r = cur[t].get("rank")
        new_r = prop[t].get("rank")
        if old_r != new_r:
            rank_changes.append((t, old_r, new_r))

    ok = not anomalies
    note = ("only row order + col-A rank change; every row matches its dossier oracle"
            if ok else f"{len(anomalies)} anomaly/anomalies — ABORT")
    return RerankCheck(ok=ok, anomalies=anomalies, rank_changes=rank_changes, note=note)


def assert_after_matches_oracle(after_rows: list[dict], expected: dict) -> RerankCheck:
    """POST-WRITE-ONLY check: assert the LIVE grid (after the write) matches the dossier oracle
    per ticker, comparing the AFTER grid DIRECTLY against `expected` (NOT against the proposed
    rows). This closes the blind spot in assert_rerank_safe, whose section (2) only checks
    `proposed` vs the oracle and whose section (3) deliberately excludes verdict/conv/iv_base
    from the after-vs-proposed diff. A live write that CORRUPTS a verdict/conv on the grid would
    therefore slip past assert_rerank_safe; this check catches it so run_guard can auto-revert.

    PURE (no I/O). Reuses _norm. Returns RerankCheck(ok, anomalies) — anomalies is empty on a
    clean grid (so a clean reorder NEVER trips this).

    SCOPE — verdict + conv ONLY (NOT iv_base): the thin live grid read by _read_live_grid maps
    verdict<-col D (row[3]) and conv<-col M (row[12]) FAITHFULLY, but its `iv_base` field is
    actually col E = BUY_BELOW (row[4]), NOT the dossier intrinsic value. There is no raw
    iv_base column on the dashboard, so iv_base cannot be re-verified from the after-grid; it is
    verified PRE-write against the order file via assert_rerank_safe (proposed-vs-oracle).
    Asserting iv_base here would compare BUY_BELOW against the IV and abort on every write, so
    we intentionally do NOT — keeping this check true and false-positive-free."""
    anomalies: list[str] = []
    after = {str(r["ticker"]).upper(): r for r in after_rows}
    for t in sorted(after):
        exp = expected.get(t)
        if exp is None:
            # No oracle for a live row: assert_rerank_safe already reports set/oracle gaps
            # pre-write; here we stay silent to avoid duplicate post-write noise.
            continue
        for field_name in ("verdict", "conv"):
            av = _norm(after.get(t, {}).get(field_name), field_name)
            ev = _norm(exp.get(field_name), field_name)
            if av != ev:
                anomalies.append(
                    f"{t}: live {field_name}={av!r} != dossier oracle {field_name}={ev!r} "
                    f"(the write corrupted the grade on the grid)")
    ok = not anomalies
    note = ("post-write grid matches the dossier oracle (verdict+conv)"
            if ok else f"{len(anomalies)} post-write grade anomaly/anomalies — ABORT+REVERT")
    return RerankCheck(ok=ok, anomalies=anomalies, note=note)


def _norm(v, field_name: str):
    """Normalize a cell value for comparison (verdict upper; conv/iv int; else str)."""
    if v is None:
        return None
    if field_name == "verdict":
        return str(v).upper().strip()
    if field_name in ("conv", "iv_base"):
        try:
            return int(float(str(v).replace(",", "")))
        except (TypeError, ValueError):
            return str(v)
    return str(v).strip()


# ---------------------------------------------------------------------------
# Node helpers (live mode only) — read the live grid + parse the dry-run plan.
# These are isolated so the self-test (which injects fakes) never touches them.
# ---------------------------------------------------------------------------
def _read_live_grid(tab_title: str, runner=subprocess.run) -> list[dict]:
    """Read the live dashboard rows as [{ticker,rank,verdict,conv,iv_base,why,...}] via a
    small node helper. Live-mode only. Returns [] on failure (caller treats as 'cannot read'
    and STOPS — never writes on an unreadable grid)."""
    node = r"""
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const ROOT="%ROOT%";
const SS="%SS%";
const TAB="%TAB%";
const c=JSON.parse(await fs.readFile(path.join(ROOT,"credentials.json"),"utf8"));
const auth=new google.auth.OAuth2(c.client_id,c.client_secret);
auth.setCredentials({refresh_token:c.refresh_token});
const sheets=google.sheets({version:"v4",auth});
const r=await sheets.spreadsheets.values.get({spreadsheetId:SS,range:`'${TAB}'!A4:P300`,valueRenderOption:"FORMULA"});
const rows=[];
for (const row of (r.data.values||[])){
  const a=row[0]; if(a===''||a==null) continue;
  // col B may be a HYPERLINK formula =HYPERLINK(url,"TICKER")
  let tk=row[1]; if(typeof tk==="string"){const m=tk.match(/,\s*"([^"]+)"\)\s*$/); if(m) tk=m[1];}
  rows.push({rank:Number(a), ticker:tk, verdict:row[3], buy_below:row[4], sell:row[7],
             conv:row[12], why:row[13], iv_base:row[4]});
}
console.log(JSON.stringify(rows));
"""
    node = (node.replace("%ROOT%", str(BRIDGE)).replace("%SS%", SPREADSHEET_ID)
                .replace("%TAB%", tab_title))
    helper = BRIDGE / "_rerank_read_grid.mjs"
    try:
        helper.write_text(node)
        out = runner(["node", str(helper)], cwd=str(BRIDGE), capture_output=True,
                     text=True, timeout=120)
        if getattr(out, "returncode", 1) != 0:
            print(f"[82][warn] live grid read failed rc={out.returncode}: "
                  f"{(out.stderr or '')[-300:]}", file=sys.stderr)
            return []
        return json.loads(out.stdout)
    except Exception as exc:  # noqa: BLE001
        print(f"[82][warn] live grid read raised: {exc}", file=sys.stderr)
        return []
    finally:
        try:
            helper.unlink()
        except OSError:
            pass


def _parse_order_file(order_path: Path) -> list[dict]:
    """Parse the build_consolidation_publish order JSON into proposed rows.

    Shape: [{rank,ticker,verdict,conv,mos,is_new}]. We also need iv_base for the ticker-keyed
    checksum; the order file does not carry it, so the caller augments proposed rows with the
    dossier oracle's iv_base before asserting (the oracle IS the iv_base source of truth)."""
    try:
        data = json.loads(order_path.read_text())
        return [dict(r) for r in data]
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[82][warn] order file unreadable {order_path}: {exc}", file=sys.stderr)
        return []


def _backup_tabs(backup_dir: Path, runner=subprocess.run) -> dict:
    """Dump all 3 tabs' grids to backup_dir BEFORE anything. Returns {tab:rows}. On any
    failure returns {} (caller STOPS — no write without a backup)."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    dumps = {}
    for key, (title, _gid) in TABS.items():
        rows = _read_live_grid(title, runner=runner)
        if not rows:
            print(f"[82][warn] backup of '{title}' came back empty — refusing to proceed.",
                  file=sys.stderr)
            return {}
        (backup_dir / f"{key}_before.json").write_text(
            json.dumps({"tab": title, "rows": rows}, indent=2, ensure_ascii=False))
        dumps[key] = rows
    return dumps


# ---------------------------------------------------------------------------
# FULL-GRID backup (ALL columns + userEnteredValue + userEnteredFormat) — the
# RESTORABLE backup. The thin _backup_tabs dump above is an 8-col projection used
# only by the checksum oracle; restoring from it would destroy every other column
# and all formatting. _auto_revert restores from THESE full-grid dumps instead.
# ---------------------------------------------------------------------------
def _read_full_grid(tab_title: str, last_col: str, first_row: int, last_row: int,
                    runner=subprocess.run) -> list[dict]:
    """Read a tab's FULL grid (every column, userEnteredValue + userEnteredFormat) via a
    node helper, modeled on multi_insert_dashboard.js lines 48-66. Returns
    [{rowIndex, values:[cell,...]}] where rowIndex is the ABSOLUTE 0-based sheet row and each
    `cell` is the raw {userEnteredValue?, userEnteredFormat?} object (carried verbatim).
    Rows whose col A is blank/None are SKIPPED (trailing/empty rows are not backed up and
    never restored). Live-mode only; returns [] on any failure (caller treats as 'no
    restorable backup' and STOPS — we never write without a complete restorable backup)."""
    node = r"""
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const ROOT="%ROOT%";
const SS="%SS%";
const TAB="%TAB%";
const RANGE="%RANGE%";
const FIRST=%FIRST%;
const c=JSON.parse(await fs.readFile(path.join(ROOT,"credentials.json"),"utf8"));
const auth=new google.auth.OAuth2(c.client_id,c.client_secret);
auth.setCredentials({refresh_token:c.refresh_token});
const sheets=google.sheets({version:"v4",auth});
const got=await sheets.spreadsheets.get({
  spreadsheetId:SS,
  ranges:[`'${TAB}'!${RANGE}`],
  includeGridData:true,
  fields:"sheets.data.rowData.values(userEnteredValue,userEnteredFormat)",
});
const rd=((((got.data.sheets||[])[0]||{}).data||[])[0]||{}).rowData||[];
const out=[];
rd.forEach((row,i)=>{
  const vals=row.values||[];
  const a=vals[0] && vals[0].userEnteredValue;
  // skip blank/empty leading-col rows (no rank in col A => not a data row)
  if(!a || (a.numberValue==null && (a.stringValue==null||a.stringValue==="") && a.formulaValue==null)) return;
  out.push({rowIndex:(FIRST-1)+i, values:vals});
});
console.log(JSON.stringify(out));
"""
    rng = f"A{first_row}:{last_col}{last_row}"
    node = (node.replace("%ROOT%", str(BRIDGE)).replace("%SS%", SPREADSHEET_ID)
                .replace("%TAB%", tab_title).replace("%RANGE%", rng)
                .replace("%FIRST%", str(first_row)))
    helper = BRIDGE / "_rerank_read_fullgrid.mjs"
    try:
        helper.write_text(node)
        out = runner(["node", str(helper)], cwd=str(BRIDGE), capture_output=True,
                     text=True, timeout=180)
        if getattr(out, "returncode", 1) != 0:
            print(f"[82][warn] full-grid read of '{tab_title}' failed rc={out.returncode}: "
                  f"{(out.stderr or '')[-300:]}", file=sys.stderr)
            return []
        return json.loads(out.stdout)
    except Exception as exc:  # noqa: BLE001
        print(f"[82][warn] full-grid read of '{tab_title}' raised: {exc}", file=sys.stderr)
        return []
    finally:
        try:
            helper.unlink()
        except OSError:
            pass


def _backup_tabs_full(backup_dir: Path, runner=subprocess.run) -> dict:
    """Dump ALL 3 tabs' FULL grids (values+formats, every column) to
    backup_dir/<key>_before_grid.json BEFORE any write. This is the RESTORABLE backup
    _auto_revert reads. Returns {key: rows}. On ANY failure/empty for ANY tab returns {}
    (caller STOPS — never write without a complete restorable backup of all 3 tabs)."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    dumps = {}
    for key, (title, gid) in TABS.items():
        last_col, first_row, last_row = FULL_GRID_RANGES[key]
        rows = _read_full_grid(title, last_col, first_row, last_row, runner=runner)
        if not rows:
            print(f"[82][warn] FULL-GRID backup of '{title}' came back empty — refusing to "
                  f"proceed (cannot guarantee a faithful restore).", file=sys.stderr)
            return {}
        (backup_dir / f"{key}_before_grid.json").write_text(json.dumps(
            {"tab": title, "gid": gid, "last_col": last_col,
             "first_row": first_row, "rows": rows}, ensure_ascii=False))
        dumps[key] = rows
        print(f"[82] full-grid backup '{title}': {len(rows)} rows "
              f"-> {key}_before_grid.json")
    return dumps


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def run_guard(*, tag: str, dossiers=None, runner=subprocess.run,
              read_current=None, build_order=None, do_publish=None,
              backup_dir: Path | None = None,
              degraded_flag: Path | None = None) -> dict:
    """Guarded Stage-6 publish orchestration.

    Steps (RERANK_AUTO default OFF):
      1. backup all 3 tabs (live mode) — skipped if read_current is injected (test path).
      2. build the proposed order (build_consolidation_publish --tag) -> proposed rows.
      3. read the CURRENT live dashboard rows.
      4. build the expected {ticker:(verdict,conv,iv_base)} oracle from the re-graded dossiers
         and AUGMENT proposed rows with the oracle iv_base (the order file lacks it).
      5. assert_rerank_safe(current, proposed, expected). Print the order-diff.
      6. if NOT RERANK_AUTO -> STOP (dry-run only). if RERANK_AUTO=1 AND ok -> publish, then
         re-read + re-assert, auto-revert on anomaly.

    Injectables (`read_current`, `build_order`, `do_publish`, dossiers) let the self-test run
    fully offline. In production they default to the real node/py runbook steps."""
    rerank_auto = os.environ.get("RERANK_AUTO", "0") == "1"
    result = {"tag": tag, "rerank_auto": rerank_auto, "wrote_live": False,
              "ok": False, "anomalies": [], "stopped_reason": None}

    # ---- 0. DEGRADED-INPUT REFUSAL (belt-and-braces to 73 stage-3c) ----
    # If the freshness gate has flagged the news input stale/blind, the loop is reasoning over
    # untrustworthy input — a re-rank of the LOCKED dashboard must NOT run. 73 already gates
    # stage 3c on [ ! -f DEGRADED ], but 82 refuses here too so it is safe even if invoked
    # directly (or if a future caller forgets the gate). Abort BEFORE any backup/order/write.
    # Resolve at call time (not a bound default) so a test can pin the module global.
    if degraded_flag is None:
        degraded_flag = DEGRADED_FLAG
    try:
        if degraded_flag.exists():
            first = ""
            try:
                first = (degraded_flag.read_text(encoding="utf-8").strip().splitlines()
                         or [""])[0]
            except OSError:
                first = "(flag present, body unreadable)"
            result["degraded"] = True
            result["stopped_reason"] = (f"DEGRADED flag present ({first}) — news input not fresh; "
                                        f"REFUSING to re-rank the LOCKED dashboard.")
            print(f"[82] {result['stopped_reason']}", file=sys.stderr)
            return result
    except OSError as exc:  # a stat error must fail CLOSED (refuse), not silently proceed to write.
        result["degraded"] = True
        result["stopped_reason"] = (f"could not check DEGRADED flag ({exc}) — failing closed, "
                                    f"REFUSING to re-rank.")
        print(f"[82] {result['stopped_reason']}", file=sys.stderr)
        return result

    if dossiers is None:
        from dossier_fm import load_all_dossiers
        dossiers = load_all_dossiers()

    # ---- 1. backup (live only) ----
    if read_current is None:
        bdir = backup_dir or (BACKUP_ROOT / tag)
        # 1a. thin 8-col projection (the checksum oracle path may rely on it) — keep as-is.
        backups = _backup_tabs(bdir, runner=runner)
        if not backups:
            result["stopped_reason"] = "backup-failed (could not dump all 3 tabs) — STOP"
            print(f"[82] {result['stopped_reason']}", file=sys.stderr)
            return result
        # 1b. FULL-GRID dump (all cols + values + formats) — the RESTORABLE backup that
        #     _auto_revert reads. If ANY of the 3 full dumps fails/empty, STOP: we never
        #     write the live sheet without a complete restorable backup of all 3 tabs.
        full = _backup_tabs_full(bdir, runner=runner)
        if not full:
            result["stopped_reason"] = ("full-grid-backup-failed (could not dump all 3 tabs "
                                        "WITH values+formats) — STOP (no restorable backup)")
            print(f"[82] {result['stopped_reason']}", file=sys.stderr)
            return result
        result["backup_dir"] = str(bdir)

    # ---- 2. build proposed order ----
    if build_order is None:
        order_path = OUT_DIR / f"dashboard_order_{tag}.json"
        try:
            runner([sys.executable, str(SCRIPT_DIR / "build_consolidation_publish.py"),
                    "--tag", tag, "--skip-missing-verdict"],
                   cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=180)
        except Exception as exc:  # noqa: BLE001
            result["stopped_reason"] = f"build_consolidation_publish failed: {exc}"
            print(f"[82] {result['stopped_reason']}", file=sys.stderr)
            return result
        proposed = _parse_order_file(order_path)
    else:
        proposed = build_order(tag)
    if not proposed:
        result["stopped_reason"] = "empty/unreadable proposed order — STOP"
        print(f"[82] {result['stopped_reason']}", file=sys.stderr)
        return result

    # ---- 3. read current ----
    if read_current is None:
        current = _read_live_grid(TABS["dashboard"][0], runner=runner)
    else:
        current = read_current()
    if not current:
        result["stopped_reason"] = "could not read current dashboard — STOP (never write blind)"
        print(f"[82] {result['stopped_reason']}", file=sys.stderr)
        return result

    # ---- 4. oracle + augment proposed iv_base ----
    tickers = {str(r["ticker"]).upper() for r in proposed} | {
        str(r["ticker"]).upper() for r in current}
    expected = build_expected_from_dossiers(tickers, dossiers)
    for r in proposed:
        t = str(r["ticker"]).upper()
        if "iv_base" not in r and t in expected:
            r["iv_base"] = expected[t]["iv_base"]
        # verdict/conv come from the order file; the assertion cross-checks them vs the oracle.

    # ---- 5. assert ----
    check = assert_rerank_safe(current, proposed, expected)
    # PRE-WRITE carried-cell check (symmetric to the post-write one): the Stage-6 writer
    # (multi_insert_dashboard.js) CARRIES the LIVE col-D verdict / col-M conv byte-for-byte —
    # it does NOT rewrite them from the order file. So if the LIVE grid's verdict/conv already
    # disagree with the dossier oracle (the key the order was SORTED by), a re-rank would place
    # the row in the wrong band while carrying a stale grade → an inconsistent sheet.
    # assert_rerank_safe can't see this (its §2 compares proposed-vs-oracle — both dossier-
    # sourced, so they agree — and its §3 excludes verdict/conv). We therefore also assert the
    # LIVE grid's verdict/conv DIRECTLY against the oracle and ABORT BEFORE any write on a
    # mismatch (so a live run aborts cleanly up front instead of write-then-revert).
    carried = assert_after_matches_oracle(current, expected)
    if carried.anomalies:
        check = RerankCheck(
            ok=False,
            anomalies=check.anomalies + ["PRE-WRITE/CARRIED: " + a for a in carried.anomalies],
            rank_changes=check.rank_changes,
            note=check.note)
    result["ok"] = check.ok
    result["anomalies"] = check.anomalies
    result["rank_changes"] = check.rank_changes

    _print_order_diff(current, proposed, check)

    if not check.ok:
        result["stopped_reason"] = "ABORT — assertion failed (see anomalies). NO live write."
        print(f"[82] {result['stopped_reason']}", file=sys.stderr)
        return result

    # ---- 6. RERANK_AUTO gate ----
    if not rerank_auto:
        result["stopped_reason"] = ("RERANK_AUTO unset/0 (DEFAULT OFF) — dry-run + assertions "
                                    "PASSED; STOPPING before any live write.")
        print(f"[82] {result['stopped_reason']}")
        return result

    # RERANK_AUTO=1: proceed to the live publish (guarded), then re-assert + auto-revert.
    print("[82] RERANK_AUTO=1 — proceeding to LIVE publish (guarded).")
    if do_publish is None:
        do_publish = _live_publish
    try:
        do_publish(tag, runner=runner)
        result["wrote_live"] = True
    except Exception as exc:  # noqa: BLE001
        result["stopped_reason"] = f"live publish raised: {exc} — investigate; backup is at {result.get('backup_dir')}"
        print(f"[82] {result['stopped_reason']}", file=sys.stderr)
        return result

    # re-read + re-assert ticker-keyed consistency after the write. TWO independent post-write
    # checks (either failing aborts + reverts):
    #   (a) assert_rerank_safe(after, proposed, ...) — set integrity + non-grade column drift.
    #   (b) assert_after_matches_oracle(after, expected) — the AFTER grid's verdict+conv match
    #       the dossier oracle DIRECTLY (closes the verdict/conv post-write blind spot that
    #       (a) cannot see, since (a) compares after-vs-proposed and excludes the grades).
    after = (_read_live_grid(TABS["dashboard"][0], runner=runner)
             if read_current is None else read_current())
    if not after:
        after_anoms = ["post-write grid unreadable"]
    else:
        after_check = assert_rerank_safe(after, proposed, expected)
        oracle_check = assert_after_matches_oracle(after, expected)
        after_anoms = after_check.anomalies + oracle_check.anomalies
    if after_anoms:
        result["anomalies"] += ["POST-WRITE: " + a for a in after_anoms]
        result["stopped_reason"] = ("POST-WRITE anomaly — AUTO-REVERT required from backup "
                                    f"{result.get('backup_dir')}")
        print(f"[82] {result['stopped_reason']}", file=sys.stderr)
        restored = _auto_revert(result.get("backup_dir"), runner=runner)
        result["reverted"] = True
        result["revert_ok"] = bool(restored)
        result["ok"] = False
        return result

    print("[82] LIVE publish OK; post-write ticker-keyed consistency re-asserted PASS "
          "(set integrity + verdict/conv vs oracle).")
    return result


def _live_publish(tag: str, runner=subprocess.run) -> None:
    """Run the real publish runbook (live writes). Only reached under RERANK_AUTO=1."""
    order_file = str(OUT_DIR / f"dashboard_order_{tag}.json")
    new_file = str(OUT_DIR / f"new_stocks_{tag}.json")
    env = dict(os.environ)
    steps = [
        ["node", "multi_insert_dashboard.js", order_file, new_file],
        [sys.executable, str(SCRIPT_DIR / "build_companion_publish.py"), "--tag", tag],
        ["node", "multi_insert_conv.js"],
        ["node", "multi_insert_deep.js"],
        ["node", "sync_dashboard_extras.js"],
        ["node", "lock-dashboard-style.js"],
    ]
    for cmd in steps:
        out = runner(cmd, cwd=str(BRIDGE), capture_output=True, text=True, timeout=240,
                     env=env)
        if getattr(out, "returncode", 1) != 0:
            raise RuntimeError(f"{cmd[1]} rc={out.returncode}: {(out.stderr or '')[-300:]}")


def _auto_revert(backup_dir, runner=subprocess.run) -> bool:
    """PROGRAMMATIC 3-tab restore from the FULL-GRID backups (<key>_before_grid.json), run
    unattended. For each tab it writes every captured row BACK to its ORIGINAL absolute row
    position via a node batchUpdate(updateCells, fields="userEnteredValue,userEnteredFormat"),
    mirroring multi_insert_dashboard.js's write mechanics exactly.

    LOUD: prints what it is restoring, per-tab row counts, and a clear success/failure line.
    On restore SUCCESS prints a confirmation. On restore FAILURE prints a LOUD manual-restore
    fallback with the exact backup paths so the operator is never stranded.

    NEVER raises (the caller — run_guard — does not expect an exception here). On any internal
    error it catches, logs LOUDLY, prints the manual fallback, and returns False.
    Returns True iff all 3 tabs were restored successfully."""
    manual = (lambda: print(
        f"[82][REVERT][MANUAL-FALLBACK] Programmatic restore did NOT fully succeed. "
        f"Restore the 3 tabs MANUALLY, IMMEDIATELY, from the full-grid backups:\n"
        f"    {backup_dir}/dashboard_before_grid.json  -> '🎯 Action Dashboard' (gid 1722681272)\n"
        f"    {backup_dir}/conviction_before_grid.json -> '🔍 Conviction & MoS v2' (gid 1264181600)\n"
        f"    {backup_dir}/deep_before_grid.json       -> 'Buffett-Munger Deep Ranking' (gid 508986127)\n"
        f"(These were captured BEFORE the write, with values+formats, and are a faithful "
        f"row-for-row snapshot.)", file=sys.stderr))

    try:
        if not backup_dir:
            print("[82][REVERT] no backup_dir recorded — cannot auto-restore.",
                  file=sys.stderr)
            manual()
            return False
        bdir = Path(backup_dir)

        # Load the 3 full-grid dumps; ALL must be present and non-empty to attempt a restore.
        payloads = {}
        for key in TABS:
            fp = bdir / f"{key}_before_grid.json"
            try:
                data = json.loads(fp.read_text())
            except (OSError, json.JSONDecodeError) as exc:
                print(f"[82][REVERT] full-grid backup for '{key}' unreadable ({fp}): {exc}",
                      file=sys.stderr)
                manual()
                return False
            rows = data.get("rows") or []
            if not rows:
                print(f"[82][REVERT] full-grid backup for '{key}' is EMPTY ({fp}) — "
                      f"refusing to restore from an empty snapshot.", file=sys.stderr)
                manual()
                return False
            payloads[key] = data

        print("[82][REVERT] AUTO-REVERT starting — restoring all 3 tabs from full-grid "
              f"backup at {bdir}:", file=sys.stderr)
        for key, (title, _gid) in TABS.items():
            print(f"[82][REVERT]   '{title}': {len(payloads[key]['rows'])} rows to restore",
                  file=sys.stderr)

        # The node helper restores each captured row to its absolute rowIndex via updateCells.
        node = r"""
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const ROOT="%ROOT%";
const SS="%SS%";
const BDIR="%BDIR%";
const KEYS=%KEYS%;          // [["dashboard", gid], ["conviction", gid], ["deep", gid]]
const c=JSON.parse(await fs.readFile(path.join(ROOT,"credentials.json"),"utf8"));
const auth=new google.auth.OAuth2(c.client_id,c.client_secret);
auth.setCredentials({refresh_token:c.refresh_token});
const sheets=google.sheets({version:"v4",auth});
const report={};
for(const [key,gid] of KEYS){
  const data=JSON.parse(await fs.readFile(path.join(BDIR,`${key}_before_grid.json`),"utf8"));
  const rows=data.rows||[];
  const requests=rows.map(r=>({
    updateCells:{
      rows:[{values:r.values}],
      fields:"userEnteredValue,userEnteredFormat",
      start:{sheetId:gid, rowIndex:r.rowIndex, columnIndex:0},
    },
  }));
  if(requests.length===0){ report[key]={written:0, replies:0}; continue; }
  const res=await sheets.spreadsheets.batchUpdate({spreadsheetId:SS, requestBody:{requests}});
  report[key]={written:requests.length, replies:(res.data.replies||[]).length};
}
console.log(JSON.stringify(report));
"""
        keys_json = json.dumps([[k, gid] for k, (_t, gid) in TABS.items()])
        node = (node.replace("%ROOT%", str(BRIDGE)).replace("%SS%", SPREADSHEET_ID)
                    .replace("%BDIR%", str(bdir)).replace("%KEYS%", keys_json))
        helper = BRIDGE / "_rerank_restore.mjs"
        try:
            helper.write_text(node)
            out = runner(["node", str(helper)], cwd=str(BRIDGE), capture_output=True,
                         text=True, timeout=300)
        finally:
            try:
                helper.unlink()
            except OSError:
                pass

        if getattr(out, "returncode", 1) != 0:
            print(f"[82][REVERT] restore writer FAILED rc={out.returncode}: "
                  f"{(out.stderr or '')[-400:]}", file=sys.stderr)
            manual()
            return False

        try:
            report = json.loads(out.stdout)
        except (json.JSONDecodeError, TypeError):
            report = {}
        for key, (title, _gid) in TABS.items():
            wrote = (report.get(key) or {}).get("written")
            print(f"[82][REVERT]   restored '{title}': {wrote} rows written.",
                  file=sys.stderr)
        print(f"[82][REVERT] AUTO-REVERT SUCCEEDED — all 3 tabs restored from {bdir}. "
              f"The dashboard is back to its pre-write state.", file=sys.stderr)
        return True
    except Exception as exc:  # noqa: BLE001 — _auto_revert must NEVER raise to its caller.
        print(f"[82][REVERT] AUTO-REVERT raised unexpectedly: {exc}", file=sys.stderr)
        manual()
        return False


def _print_order_diff(current, proposed, check: RerankCheck) -> None:
    cur = {str(r["ticker"]).upper(): r for r in current}
    print("=" * 70)
    print("82_rerank_guard — PROPOSED ORDER DIFF (ticker-keyed)")
    print("=" * 70)
    print(f"current rows={len(current)}  proposed rows={len(proposed)}")
    moved = check.rank_changes
    print(f"rank changes: {len(moved)}")
    for t, old_r, new_r in moved[:25]:
        print(f"   {t}: rank {old_r} -> {new_r}")
    if len(moved) > 25:
        print(f"   … (+{len(moved) - 25} more)")
    if check.anomalies:
        print("-" * 70)
        print(f"ANOMALIES ({len(check.anomalies)}) — re-rank UNSAFE:")
        for a in check.anomalies:
            print(f"   ✗ {a}")
    print("-" * 70)
    print(f"VERDICT: {'SAFE (order+rank only)' if check.ok else 'UNSAFE — ABORT'}")
    print("=" * 70)


# ---------------------------------------------------------------------------
# Self-test (NO live sheet; injected fake runner + fake grids — zero network)
# ---------------------------------------------------------------------------
def test_mode() -> int:
    import tempfile as _tempfile

    print("=" * 70)
    print("82_rerank_guard.py --self-test  (offline; fake grids/runner; no network)")
    print("=" * 70)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    # Pin the module DEGRADED_FLAG default to a guaranteed-ABSENT path for the whole self-test so
    # the existing run_guard(...) calls (which use the default) never abort on a real leftover
    # data/state/DEGRADED flag. The dedicated DEGRADED-refusal test below passes its OWN present
    # flag explicitly. Restored in the finally at the end of test_mode.
    _saved_degraded_default = globals()["DEGRADED_FLAG"]
    _absent_degraded = Path(_tempfile.mkdtemp(prefix="rerank_nodegraded_")) / "DEGRADED"
    globals()["DEGRADED_FLAG"] = _absent_degraded

    # A synthetic CURRENT dashboard (3 names) and the dossier oracle that matches it.
    current = [
        {"ticker": "IGI", "rank": 1, "verdict": "WATCH", "conv": 4, "iv_base": 400,
         "why": "trust moat"},
        {"ticker": "BEL", "rank": 2, "verdict": "AVOID", "conv": 3, "iv_base": 235,
         "why": "overpriced"},
        {"ticker": "AWL", "rank": 3, "verdict": "WATCH", "conv": 3, "iv_base": 260,
         "why": "thin moat"},
    ]
    expected = {
        "IGI": {"verdict": "WATCH", "conv": 4, "iv_base": 400},
        "BEL": {"verdict": "AVOID", "conv": 3, "iv_base": 235},
        "AWL": {"verdict": "WATCH", "conv": 3, "iv_base": 260},
    }

    # ---- (i) a PURE REORDER passes (same names/verdicts/conv/iv, only rank+order moves) ----
    pure_reorder = [
        {"ticker": "IGI", "rank": 1, "verdict": "WATCH", "conv": 4, "iv_base": 400,
         "why": "trust moat"},
        {"ticker": "AWL", "rank": 2, "verdict": "WATCH", "conv": 3, "iv_base": 260,
         "why": "thin moat"},     # AWL moved 3 -> 2
        {"ticker": "BEL", "rank": 3, "verdict": "AVOID", "conv": 3, "iv_base": 235,
         "why": "overpriced"},    # BEL moved 2 -> 3
    ]
    r = assert_rerank_safe(current, pure_reorder, expected)
    check(f"(i) pure reorder PASSES (rank changes={len(r.rank_changes)}, anomalies=0)",
          r.ok and len(r.rank_changes) == 2 and not r.anomalies)

    # ---- (ii) a reorder where one ticker's VERDICT doesn't match its dossier -> FAIL ----
    bad_verdict = [dict(x) for x in pure_reorder]
    bad_verdict[2]["verdict"] = "FOREVER"   # BEL flipped AVOID -> FOREVER (oracle says AVOID)
    r = assert_rerank_safe(current, bad_verdict, expected)
    check("(ii) verdict mismatch vs dossier oracle -> FAIL (would abort)",
          (not r.ok) and any("verdict" in a and "BEL" in a for a in r.anomalies))

    # ---- (ii-b) a reorder where conv or iv_base drifts vs the oracle -> FAIL ----
    bad_iv = [dict(x) for x in pure_reorder]
    bad_iv[0]["iv_base"] = 999             # IGI iv_base drifted (oracle says 400)
    r = assert_rerank_safe(current, bad_iv, expected)
    check("(ii-b) iv_base drift vs oracle -> FAIL",
          (not r.ok) and any("iv_base" in a and "IGI" in a for a in r.anomalies))

    bad_conv = [dict(x) for x in pure_reorder]
    bad_conv[1]["conv"] = 1                 # AWL conv drifted (oracle says 3)
    r = assert_rerank_safe(current, bad_conv, expected)
    check("(ii-c) conv drift vs oracle -> FAIL",
          (not r.ok) and any("conv" in a and "AWL" in a for a in r.anomalies))

    # ---- (iii) a ticker ADDED or REMOVED -> FAIL ----
    added = pure_reorder + [{"ticker": "NEWX", "rank": 4, "verdict": "WATCH", "conv": 2,
                             "iv_base": 100}]
    r = assert_rerank_safe(current, added, expected)
    check("(iii-add) ticker APPEARED -> FAIL",
          (not r.ok) and any("APPEARED" in a and "NEWX" in a for a in r.anomalies))

    removed = [x for x in pure_reorder if x["ticker"] != "AWL"]
    r = assert_rerank_safe(current, removed, expected)
    check("(iii-drop) ticker DISAPPEARED -> FAIL",
          (not r.ok) and any("DISAPPEARED" in a and "AWL" in a for a in r.anomalies))

    # ---- (iv) a NON-RANK column change on a carried row -> FAIL ----
    bad_col = [dict(x) for x in pure_reorder]
    bad_col[0]["why"] = "TAMPERED non-rank cell"   # IGI's 'why' changed (not a rank/order col)
    r = assert_rerank_safe(current, bad_col, expected)
    check("(iv) non-rank column ('why') changed on a carried row -> FAIL",
          (not r.ok) and any("non-rank column" in a and "why" in a for a in r.anomalies))

    # ---- (v) RERANK_AUTO unset -> run_guard does NOT reach the live-write path ----
    print("\n--- (v) RERANK_AUTO gate: unset -> dry-run only, NO live write ---")
    publish_called = {"hit": False}

    def fake_publish(tag, runner=None):
        publish_called["hit"] = True

    fake_dossiers = {
        "IGI": (Path("/x/IGI.md"), {"verdict": "WATCH", "conviction_level": "4",
                                    "iv_base": "400"}, ""),
        "BEL": (Path("/x/BEL.md"), {"verdict": "AVOID", "conviction_level": "3",
                                    "iv_base": "235"}, ""),
        "AWL": (Path("/x/AWL.md"), {"verdict": "WATCH", "conviction_level": "3",
                                    "iv_base": "260"}, ""),
    }
    os.environ.pop("RERANK_AUTO", None)            # ensure OFF
    res = run_guard(tag="selftest", dossiers=fake_dossiers,
                    read_current=lambda: current,
                    build_order=lambda tag: pure_reorder,
                    do_publish=fake_publish)
    check("(v) RERANK_AUTO OFF -> ok=True (assertions passed)", res["ok"] is True)
    check("(v) RERANK_AUTO OFF -> wrote_live=False (no live write)",
          res["wrote_live"] is False)
    check("(v) RERANK_AUTO OFF -> publish NEVER called (live-write path not reached)",
          publish_called["hit"] is False)
    check("(v) RERANK_AUTO OFF -> stopped_reason names the default-OFF gate",
          "DEFAULT OFF" in (res.get("stopped_reason") or ""))

    # ---- (v-b) RERANK_AUTO=1 + SAFE -> publish IS called, post-write re-assert PASSES ----
    print("\n--- (v-b) RERANK_AUTO=1 + safe reorder -> guarded live publish path ---")
    publish_called["hit"] = False
    os.environ["RERANK_AUTO"] = "1"
    try:
        res2 = run_guard(tag="selftest", dossiers=fake_dossiers,
                         read_current=lambda: current,        # post-write read == proposed-safe
                         build_order=lambda tag: pure_reorder,
                         do_publish=fake_publish)
    finally:
        os.environ.pop("RERANK_AUTO", None)
    # NOTE: post-write read returns `current` (unchanged names/verdicts) which still satisfies
    # the ticker-keyed oracle (set + grades match), so the post-write re-assert PASSES.
    check("(v-b) RERANK_AUTO=1 safe -> publish WAS called", publish_called["hit"] is True)
    check("(v-b) RERANK_AUTO=1 safe -> wrote_live=True", res2["wrote_live"] is True)
    check("(v-b) RERANK_AUTO=1 safe -> ok=True (post-write re-assert passed)",
          res2["ok"] is True)
    # the clean post-write grid (== current) must NOT trip the new direct-oracle check either.
    check("(v-b) clean post-write grid does NOT trip the verdict/conv oracle check",
          assert_after_matches_oracle(current, expected).ok is True)

    # ---- (vi-oracle) assert_after_matches_oracle PURE unit tests (post-write blind-spot) ----
    print("\n--- (vi-oracle) assert_after_matches_oracle: direct after-grid vs oracle ---")
    # clean after-grid -> ok
    check("(vi-oracle) clean after-grid matches oracle -> ok",
          assert_after_matches_oracle(current, expected).ok is True
          and not assert_after_matches_oracle(current, expected).anomalies)
    # verdict corrupted ON THE GRID -> caught (this is the gap assert_rerank_safe missed)
    after_vbad = [dict(x) for x in current]
    after_vbad[1]["verdict"] = "FOREVER"        # BEL live verdict corrupted (oracle: AVOID)
    rv = assert_after_matches_oracle(after_vbad, expected)
    check("(vi-oracle) post-write VERDICT corruption -> caught",
          (not rv.ok) and any("verdict" in a and "BEL" in a for a in rv.anomalies))
    # conv corrupted ON THE GRID -> caught
    after_cbad = [dict(x) for x in current]
    after_cbad[0]["conv"] = 1                    # IGI live conv corrupted (oracle: 4)
    rc = assert_after_matches_oracle(after_cbad, expected)
    check("(vi-oracle) post-write CONV corruption -> caught",
          (not rc.ok) and any("conv" in a and "IGI" in a for a in rc.anomalies))
    # iv_base is NOT asserted here (the thin grid's iv_base field is col E = BUY_BELOW, not the
    # dossier IV). A differing iv_base on the after-grid must NOT trip this check.
    after_ivdiff = [dict(x) for x in current]
    after_ivdiff[0]["iv_base"] = 99999          # would be a false positive if iv_base asserted
    check("(vi-oracle) iv_base difference does NOT trip the oracle check (verdict+conv only)",
          assert_after_matches_oracle(after_ivdiff, expected).ok is True)

    # ---- (v-g) PRE-WRITE CARRIED-CELL blind spot: the LIVE grid's verdict/conv disagree with
    #      the oracle (the writer would carry the stale cells), while the PROPOSED order is
    #      internally oracle-consistent. run_guard (RERANK_AUTO unset) must ABORT BEFORE any
    #      write with PRE-WRITE/CARRIED anomalies and NEVER call publish. Models the live
    #      AWL (verdict AVOID != oracle WATCH) + AWL/TEXRAIL (conv 1 != oracle 2) finding. ----
    print("\n--- (v-g) PRE-WRITE carried-cell mismatch vs oracle -> abort before any write ---")
    live_carried = [
        {"ticker": "IGI", "rank": 1, "verdict": "WATCH", "conv": 4, "iv_base": 400,
         "why": "trust moat"},
        {"ticker": "AWL", "rank": 2, "verdict": "AVOID", "conv": 1, "iv_base": 260,
         "why": "thin moat"},      # LIVE carries AVOID/conv1; oracle says WATCH/conv2
        {"ticker": "TEXRAIL", "rank": 3, "verdict": "AVOID", "conv": 1, "iv_base": 150,
         "why": "cyclical"},       # LIVE carries conv1; oracle says conv2
    ]
    oracle_dossiers = {
        "IGI": (Path("/x/IGI.md"), {"verdict": "WATCH", "conviction_level": "4",
                                    "iv_base": "400"}, ""),
        "AWL": (Path("/x/AWL.md"), {"verdict": "WATCH", "conviction_level": "2",
                                    "iv_base": "260"}, ""),
        "TEXRAIL": (Path("/x/TEXRAIL.md"), {"verdict": "AVOID", "conviction_level": "2",
                                            "iv_base": "150"}, ""),
    }
    # PROPOSED order is internally oracle-consistent (verdict/conv match the dossiers), same set.
    proposed_consistent = [
        {"ticker": "IGI", "rank": 1, "verdict": "WATCH", "conv": 4, "iv_base": 400,
         "why": "trust moat"},
        {"ticker": "TEXRAIL", "rank": 2, "verdict": "AVOID", "conv": 2, "iv_base": 150,
         "why": "cyclical"},
        {"ticker": "AWL", "rank": 3, "verdict": "WATCH", "conv": 2, "iv_base": 260,
         "why": "thin moat"},
    ]
    publish_called["hit"] = False
    os.environ.pop("RERANK_AUTO", None)            # RERANK_AUTO unset (dry-run path)
    res_g = run_guard(tag="selftest", dossiers=oracle_dossiers,
                      read_current=lambda: live_carried,
                      build_order=lambda tag: proposed_consistent,
                      do_publish=fake_publish)
    gan = res_g.get("anomalies", [])
    check("(v-g) precheck: assert_rerank_safe ALONE passes (the pre-write blind spot)",
          assert_rerank_safe(live_carried, proposed_consistent,
                             build_expected_from_dossiers(
                                 {"IGI", "AWL", "TEXRAIL"}, oracle_dossiers)).ok is True)
    check("(v-g) run_guard -> ok=False (aborted on carried-cell mismatch)",
          res_g["ok"] is False)
    check("(v-g) anomaly names AWL verdict carried != oracle",
          any("PRE-WRITE/CARRIED" in a and "AWL" in a and "verdict" in a for a in gan))
    check("(v-g) anomaly names AWL conv carried != oracle",
          any("PRE-WRITE/CARRIED" in a and "AWL" in a and "conv" in a for a in gan))
    check("(v-g) anomaly names TEXRAIL conv carried != oracle",
          any("PRE-WRITE/CARRIED" in a and "TEXRAIL" in a and "conv" in a for a in gan))
    check("(v-g) publish NEVER called (aborted before any write)",
          publish_called["hit"] is False)
    check("(v-g) wrote_live=False", res_g["wrote_live"] is False)
    # a CLEAN live grid (verdict/conv match the oracle) must NOT trip the pre-write check.
    clean_live = [
        {"ticker": "IGI", "rank": 1, "verdict": "WATCH", "conv": 4, "iv_base": 400,
         "why": "trust moat"},
        {"ticker": "TEXRAIL", "rank": 2, "verdict": "AVOID", "conv": 2, "iv_base": 150,
         "why": "cyclical"},
        {"ticker": "AWL", "rank": 3, "verdict": "WATCH", "conv": 2, "iv_base": 260,
         "why": "thin moat"},
    ]
    publish_called["hit"] = False
    os.environ.pop("RERANK_AUTO", None)
    res_g2 = run_guard(tag="selftest", dossiers=oracle_dossiers,
                       read_current=lambda: clean_live,
                       build_order=lambda tag: proposed_consistent,
                       do_publish=fake_publish)
    check("(v-g) clean live grid -> ok=True (no false-positive carried-cell anomaly)",
          res_g2["ok"] is True
          and not any("PRE-WRITE/CARRIED" in a for a in res_g2.get("anomalies", [])))

    # ---- (v-c) RERANK_AUTO=1 + UNSAFE proposed -> abort BEFORE publish (no live write) ----
    print("\n--- (v-c) RERANK_AUTO=1 + unsafe -> abort before publish ---")
    publish_called["hit"] = False
    os.environ["RERANK_AUTO"] = "1"
    try:
        res3 = run_guard(tag="selftest", dossiers=fake_dossiers,
                         read_current=lambda: current,
                         build_order=lambda tag: bad_verdict,   # BEL verdict mismatch
                         do_publish=fake_publish)
    finally:
        os.environ.pop("RERANK_AUTO", None)
    check("(v-c) RERANK_AUTO=1 unsafe -> ok=False (aborted)", res3["ok"] is False)
    check("(v-c) RERANK_AUTO=1 unsafe -> publish NEVER called (aborted before write)",
          publish_called["hit"] is False)
    check("(v-c) RERANK_AUTO=1 unsafe -> wrote_live=False", res3["wrote_live"] is False)

    # ---- (vi) PROGRAMMATIC _auto_revert restore path — direct, offline (fake runner) ----
    print("\n--- (vi) _auto_revert: programmatic 3-tab restore (fake runner, fake grids) ---")
    import tempfile

    class _FakeProc:
        def __init__(self, returncode=0, stdout="", stderr=""):
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    def _write_fake_full_grid_backups(bdir: Path):
        """Simulate the full-grid backup files _backup_tabs_full would have written."""
        bdir.mkdir(parents=True, exist_ok=True)
        for key, (title, gid) in TABS.items():
            last_col, first_row, _last = FULL_GRID_RANGES[key]
            rows = [
                {"rowIndex": first_row - 1,
                 "values": [{"userEnteredValue": {"numberValue": 1}},
                            {"userEnteredValue": {"stringValue": "IGI"}}]},
                {"rowIndex": first_row,
                 "values": [{"userEnteredValue": {"numberValue": 2}},
                            {"userEnteredValue": {"stringValue": "BEL"}}]},
            ]
            (bdir / f"{key}_before_grid.json").write_text(json.dumps(
                {"tab": title, "gid": gid, "last_col": last_col,
                 "first_row": first_row, "rows": rows}, ensure_ascii=False))

    # (vi-a) SUCCESS: fake runner returns a per-tab written-count report; expect True + 1 call.
    revert_calls = {"restore": 0, "argv": []}

    def fake_runner_revert_ok(cmd, **kw):
        revert_calls["argv"].append(cmd)
        if str(cmd[-1]).endswith("_rerank_restore.mjs"):
            revert_calls["restore"] += 1
            report = {k: {"written": 2, "replies": 2} for k in TABS}
            return _FakeProc(0, json.dumps(report), "")
        return _FakeProc(0, "[]", "")

    with tempfile.TemporaryDirectory() as td:
        bdir = Path(td) / "selftest"
        _write_fake_full_grid_backups(bdir)
        # all 3 full-grid backups must be present for a restore to be attempted
        present = all((bdir / f"{k}_before_grid.json").exists() for k in TABS)
        check("(vi-a) full-grid backup files present for all 3 tabs", present)
        restored = _auto_revert(str(bdir), runner=fake_runner_revert_ok)
        check("(vi-a) _auto_revert returns True on a clean restore", restored is True)
        check("(vi-a) restore writer (_rerank_restore.mjs) invoked exactly once",
              revert_calls["restore"] == 1)

    # (vi-b) FAILURE: fake runner returns rc!=0 -> manual fallback, returns False, no raise.
    def fake_runner_revert_fail(cmd, **kw):
        if str(cmd[-1]).endswith("_rerank_restore.mjs"):
            return _FakeProc(1, "", "boom: batchUpdate 500")
        return _FakeProc(0, "[]", "")

    with tempfile.TemporaryDirectory() as td:
        bdir = Path(td) / "selftest"
        _write_fake_full_grid_backups(bdir)
        raised = False
        try:
            restored_fail = _auto_revert(str(bdir), runner=fake_runner_revert_fail)
        except Exception:  # noqa: BLE001
            raised = True
            restored_fail = None
        check("(vi-b) _auto_revert does NOT raise on restore failure", raised is False)
        check("(vi-b) _auto_revert returns False on restore failure",
              restored_fail is False)

    # (vi-c) MISSING BACKUP: a full-grid dump absent -> refuse, manual fallback, False.
    with tempfile.TemporaryDirectory() as td:
        bdir = Path(td) / "selftest"
        _write_fake_full_grid_backups(bdir)
        (bdir / "deep_before_grid.json").unlink()   # simulate one tab's backup missing
        restored_missing = _auto_revert(str(bdir), runner=fake_runner_revert_ok)
        check("(vi-c) _auto_revert returns False when a full-grid backup is missing",
              restored_missing is False)

    # ---- (v-d) RERANK_AUTO=1 + safe pre-write but POST-WRITE grid != oracle -> run_guard
    #      drives the REAL backup + REAL _auto_revert, all offline via a helper-keyed runner ----
    print("\n--- (v-d) RERANK_AUTO=1 + post-write anomaly -> run_guard calls real _auto_revert ---")
    flow = {"published": False, "restore_calls": 0, "fullgrid_reads": 0, "thin_reads": 0}

    # thin-grid rows: clean BEFORE publish; CORRUPTED AFTER publish. Here the corruption is a
    # ticker that DISAPPEARED (the write dropped a row) — assert_rerank_safe section (1) flags
    # it, so the post-write re-assert FAILS and run_guard invokes the real _auto_revert. (A
    # post-write verdict/conv flip is caught separately by assert_after_matches_oracle — see
    # (v-e)/(v-f) below; a dropped row is the set-integrity case covered here.)
    clean_thin = current
    tampered_thin = [dict(x) for x in current if x["ticker"] != "BEL"]  # BEL row vanished

    def fake_runner_vd(cmd, **kw):
        leaf = str(cmd[-1])
        if leaf.endswith("_rerank_read_fullgrid.mjs"):
            # full-grid backup read: return a tiny faithful grid for whichever tab
            flow["fullgrid_reads"] += 1
            rows = [{"rowIndex": 3, "values": [
                {"userEnteredValue": {"numberValue": 1}},
                {"userEnteredValue": {"stringValue": "IGI"}}]}]
            return _FakeProc(0, json.dumps(rows), "")
        if leaf.endswith("_rerank_read_grid.mjs"):
            # thin grid: pre-publish = clean; post-publish = tampered (the "after" read)
            flow["thin_reads"] += 1
            payload = tampered_thin if flow["published"] else clean_thin
            return _FakeProc(0, json.dumps(payload), "")
        if leaf.endswith("_rerank_restore.mjs"):
            flow["restore_calls"] += 1
            report = {k: {"written": 1, "replies": 1} for k in TABS}
            return _FakeProc(0, json.dumps(report), "")
        return _FakeProc(0, "[]", "")

    def fake_publish_vd(tag, runner=None):
        flow["published"] = True   # flips the post-write read to the tampered grid

    os.environ["RERANK_AUTO"] = "1"
    with tempfile.TemporaryDirectory() as td:
        try:
            res4 = run_guard(tag="selftest", dossiers=fake_dossiers,
                             runner=fake_runner_vd,
                             read_current=None,                 # exercise REAL backup+read path
                             build_order=lambda tag: pure_reorder,   # safe pre-write
                             do_publish=fake_publish_vd,
                             backup_dir=Path(td) / "selftest")
        finally:
            os.environ.pop("RERANK_AUTO", None)
    check("(v-d) wrote_live=True (publish ran before the anomaly was detected)",
          res4["wrote_live"] is True)
    check("(v-d) post-write anomaly -> ok=False", res4["ok"] is False)
    check("(v-d) post-write anomaly -> reverted=True (contract preserved)",
          res4.get("reverted") is True)
    check("(v-d) real _auto_revert ran the restore writer (via injected runner)",
          flow["restore_calls"] == 1)
    check("(v-d) revert_ok=True (programmatic restore reported success)",
          res4.get("revert_ok") is True)
    check("(v-d) full-grid backup was taken before the write (>=3 tab reads)",
          flow["fullgrid_reads"] >= 3)
    check("(v-d) POST-WRITE anomaly recorded in anomalies",
          any("POST-WRITE" in a for a in res4.get("anomalies", [])))

    # ---- (v-e)/(v-f) RERANK_AUTO=1 + safe pre-write but a POST-WRITE GRADE corruption
    #      (verdict / conv) on the FULL ticker set -> assert_after_matches_oracle catches it
    #      (assert_rerank_safe alone would NOT, since the set is intact and it excludes grades
    #      from the after-vs-proposed diff). Proves the blind spot is closed end-to-end. ----
    def _run_postwrite_grade_corruption(tampered_after):
        """Drive run_guard with a safe pre-write reorder but a post-write thin grid whose grade
        is corrupted. Returns (result, flow)."""
        st = {"published": False, "restore_calls": 0, "fullgrid_reads": 0}

        def _runner(cmd, **kw):
            leaf = str(cmd[-1])
            if leaf.endswith("_rerank_read_fullgrid.mjs"):
                st["fullgrid_reads"] += 1
                rows = [{"rowIndex": 3, "values": [
                    {"userEnteredValue": {"numberValue": 1}},
                    {"userEnteredValue": {"stringValue": "IGI"}}]}]
                return _FakeProc(0, json.dumps(rows), "")
            if leaf.endswith("_rerank_read_grid.mjs"):
                payload = tampered_after if st["published"] else current
                return _FakeProc(0, json.dumps(payload), "")
            if leaf.endswith("_rerank_restore.mjs"):
                st["restore_calls"] += 1
                return _FakeProc(0, json.dumps({k: {"written": 1} for k in TABS}), "")
            return _FakeProc(0, "[]", "")

        def _pub(tag, runner=None):
            st["published"] = True

        os.environ["RERANK_AUTO"] = "1"
        with tempfile.TemporaryDirectory() as td:
            try:
                res = run_guard(tag="selftest", dossiers=fake_dossiers, runner=_runner,
                                read_current=None, build_order=lambda tag: pure_reorder,
                                do_publish=_pub, backup_dir=Path(td) / "selftest")
            finally:
                os.environ.pop("RERANK_AUTO", None)
        return res, st

    print("\n--- (v-e) RERANK_AUTO=1 + post-write VERDICT corruption -> oracle check reverts ---")
    after_v = [dict(x) for x in current]
    after_v[1]["verdict"] = "FOREVER"      # BEL live verdict corrupted; full set intact
    # sanity: assert_rerank_safe ALONE would NOT flag this (the blind spot), but the oracle does
    check("(v-e) precheck: assert_rerank_safe alone misses the verdict flip (the blind spot)",
          assert_rerank_safe(after_v, pure_reorder, expected).ok is True)
    res_e, st_e = _run_postwrite_grade_corruption(after_v)
    check("(v-e) post-write verdict corruption -> ok=False", res_e["ok"] is False)
    check("(v-e) post-write verdict corruption -> reverted=True", res_e.get("reverted") is True)
    check("(v-e) real _auto_revert ran the restore writer", st_e["restore_calls"] == 1)
    check("(v-e) anomaly names the verdict grade corruption",
          any("POST-WRITE" in a and "verdict" in a for a in res_e.get("anomalies", [])))

    print("\n--- (v-f) RERANK_AUTO=1 + post-write CONV corruption -> oracle check reverts ---")
    after_c = [dict(x) for x in current]
    after_c[0]["conv"] = 1                  # IGI live conv corrupted; full set intact
    check("(v-f) precheck: assert_rerank_safe alone misses the conv drift (the blind spot)",
          assert_rerank_safe(after_c, pure_reorder, expected).ok is True)
    res_f, st_f = _run_postwrite_grade_corruption(after_c)
    check("(v-f) post-write conv corruption -> ok=False", res_f["ok"] is False)
    check("(v-f) post-write conv corruption -> reverted=True", res_f.get("reverted") is True)
    check("(v-f) real _auto_revert ran the restore writer", st_f["restore_calls"] == 1)
    check("(v-f) anomaly names the conv grade corruption",
          any("POST-WRITE" in a and "conv" in a for a in res_f.get("anomalies", [])))

    # ---- build_expected_from_dossiers reads the oracle from frontmatter independently ----
    exp = build_expected_from_dossiers(["IGI", "BEL"], fake_dossiers)
    check("build_expected_from_dossiers reads verdict/conv/iv from FM",
          exp["IGI"] == {"verdict": "WATCH", "conv": 4, "iv_base": 400}
          and exp["BEL"]["verdict"] == "AVOID")

    # ---- (vii) MUST-FIX 3 belt-and-braces: a PRESENT DEGRADED flag -> 82 REFUSES to write ----
    # (Even under RERANK_AUTO=1 and with a perfectly-safe order.) The refusal happens BEFORE any
    # backup / order-build / read / publish, so publish is never called and wrote_live stays False.
    print("\n--- (vii) DEGRADED flag present -> 82 refuses to re-rank (belt-and-braces) ---")
    with _tempfile.TemporaryDirectory() as td:
        deg = Path(td) / "DEGRADED"
        deg.write_text("DEGRADED (stale-input) 2026-07-01T10:00:00+05:30\nreason: stale news dump\n",
                       encoding="utf-8")
        publish_called["hit"] = False
        os.environ["RERANK_AUTO"] = "1"                 # even armed, the flag must veto the write
        try:
            res_deg = run_guard(tag="selftest", dossiers=fake_dossiers,
                                read_current=lambda: current,
                                build_order=lambda tag: pure_reorder,
                                do_publish=fake_publish,
                                degraded_flag=deg)       # PRESENT flag
        finally:
            os.environ.pop("RERANK_AUTO", None)
        check("(vii) DEGRADED present -> ok=False (refused)", res_deg["ok"] is False)
        check("(vii) DEGRADED present -> wrote_live=False (no write)",
              res_deg["wrote_live"] is False)
        check("(vii) DEGRADED present -> publish NEVER called (refused before any step)",
              publish_called["hit"] is False)
        check("(vii) DEGRADED present -> stopped_reason names the refusal",
              "REFUSING to re-rank" in (res_deg.get("stopped_reason") or ""))
        check("(vii) DEGRADED present -> result['degraded'] True", res_deg.get("degraded") is True)
        # ABSENT flag with the same safe inputs must NOT refuse (no false veto).
        publish_called["hit"] = False
        os.environ.pop("RERANK_AUTO", None)
        res_ok = run_guard(tag="selftest", dossiers=fake_dossiers,
                           read_current=lambda: current,
                           build_order=lambda tag: pure_reorder,
                           do_publish=fake_publish,
                           degraded_flag=Path(td) / "DEGRADED_ABSENT")
        check("(vii) DEGRADED absent -> ok=True (no false refusal)", res_ok["ok"] is True)
        check("(vii) DEGRADED absent -> result has no degraded veto",
              res_ok.get("degraded") is not True)

    # restore the pinned module DEGRADED_FLAG default.
    globals()["DEGRADED_FLAG"] = _saved_degraded_default

    print("\n" + "=" * 70)
    print("ALL SELF-TESTS PASSED" if ok else "SELF-TESTS FAILED")
    print("=" * 70)
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Guarded Stage-6 re-rank publish.")
    ap.add_argument("--tag", default="headwindow",
                    help="Order/new-stocks file tag (build_consolidation_publish --tag).")
    ap.add_argument("--self-test", action="store_true",
                    help="Offline self-test (fake grids/runner; no network).")
    args = ap.parse_args(argv)

    if args.self_test:
        return test_mode()

    res = run_guard(tag=args.tag)
    # exit 0 when the dry-run+assertions passed (RERANK_AUTO OFF) or the guarded live write
    # succeeded; non-zero on any anomaly/abort.
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
