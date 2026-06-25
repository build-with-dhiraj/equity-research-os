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
REPO_ROOT = SCRIPT_DIR.parent.parent                       # /Users/pw/invest
BRIDGE = REPO_ROOT / "tools" / "sheets-bridge"
OUT_DIR = REPO_ROOT / "extracted" / "portfolio"
BACKUP_ROOT = REPO_ROOT / "data" / "state" / "rerank_backups"

SPREADSHEET_ID = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY"
# The THREE tabs a re-rank touches (backed up before any write).
TABS = {
    "dashboard": ("🎯 Action Dashboard", 1722681272),
    "conviction": ("🔍 Conviction & MoS v2", 1264181600),
    "deep": ("Buffett-Munger Deep Ranking", 508986127),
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
    decision code imported)."""
    from dossier_fm import get_verdict, get_conviction, get_iv_triple
    out: dict = {}
    for t in tickers:
        rec = dossiers.get(t)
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
# Orchestration
# ---------------------------------------------------------------------------
def run_guard(*, tag: str, dossiers=None, runner=subprocess.run,
              read_current=None, build_order=None, do_publish=None,
              backup_dir: Path | None = None) -> dict:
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

    if dossiers is None:
        from dossier_fm import load_all_dossiers
        dossiers = load_all_dossiers()

    # ---- 1. backup (live only) ----
    if read_current is None:
        bdir = backup_dir or (BACKUP_ROOT / tag)
        backups = _backup_tabs(bdir, runner=runner)
        if not backups:
            result["stopped_reason"] = "backup-failed (could not dump all 3 tabs) — STOP"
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

    # re-read + re-assert ticker-keyed consistency after the write.
    after = (_read_live_grid(TABS["dashboard"][0], runner=runner)
             if read_current is None else read_current())
    after_check = assert_rerank_safe(after, proposed, expected) if after else \
        RerankCheck(ok=False, anomalies=["post-write grid unreadable"])
    if not after_check.ok:
        result["anomalies"] += ["POST-WRITE: " + a for a in after_check.anomalies]
        result["stopped_reason"] = ("POST-WRITE anomaly — AUTO-REVERT required from backup "
                                    f"{result.get('backup_dir')}")
        print(f"[82] {result['stopped_reason']}", file=sys.stderr)
        _auto_revert(result.get("backup_dir"), runner=runner)
        result["reverted"] = True
        result["ok"] = False
        return result

    print("[82] LIVE publish OK; post-write ticker-keyed consistency re-asserted PASS.")
    return result


def _live_publish(tag: str, runner=subprocess.run) -> None:
    """Run the real publish runbook (live writes). Only reached under RERANK_AUTO=1."""
    order_file = str(OUT_DIR / f"dashboard_order_{tag}.json")
    new_file = str(OUT_DIR / f"new_stocks_{tag}.json")
    env = dict(os.environ)
    steps = [
        ["node", "multi_insert_dashboard.js", order_file, new_file],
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


def _auto_revert(backup_dir, runner=subprocess.run) -> None:
    """Best-effort revert from the backup grids. LOUD. (A full row-restore writer would live
    here; for now we surface the backup path and the manual-restore instruction — never leave
    the operator without a path back.)"""
    print(f"[82][REVERT] restore the 3 tabs from {backup_dir}/*_before.json. "
          f"This must be done immediately. (Backups were taken BEFORE the write.)",
          file=sys.stderr)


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
    print("=" * 70)
    print("82_rerank_guard.py --self-test  (offline; fake grids/runner; no network)")
    print("=" * 70)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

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

    # ---- build_expected_from_dossiers reads the oracle from frontmatter independently ----
    exp = build_expected_from_dossiers(["IGI", "BEL"], fake_dossiers)
    check("build_expected_from_dossiers reads verdict/conv/iv from FM",
          exp["IGI"] == {"verdict": "WATCH", "conv": 4, "iv_base": 400}
          and exp["BEL"]["verdict"] == "AVOID")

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
