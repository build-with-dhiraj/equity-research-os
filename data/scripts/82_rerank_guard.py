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

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

from sheet_config import spreadsheet_id, rerank_tabs_dict  # noqa: E402
import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
OUT_DIR = PORTFOLIO_DIR
BACKUP_ROOT = REPO_ROOT / "data" / "state" / "rerank_backups"
# DEGRADED flag (written by 72's freshness gate on a stale/blind news input). If it exists at
# run time the loop's input is NOT fresh, so a re-rank of the LOCKED dashboard must NOT happen —
# 82 is the LAST line of defense here (belt-and-braces to 73's stage-3c gate). See run_guard().
DEGRADED_FLAG = REPO_ROOT / "data" / "state" / "DEGRADED"
# PW-37: written when _auto_revert returns False (LOCKED sheet may be mid-corruption).
# 73 stage-3c + run_guard refuse a subsequent re-rank while this marker is present; heartbeat
# probe (i) alarms on its presence (mirrors brain-reverted / dashboard-drift pattern).
RERANK_CORRUPT_FLAG = REPO_ROOT / "data" / "state" / "news_refresh.rerank_corrupt"
# Thin dashboard read window (A4:P{last_row}). Aligned with FULL_GRID_RANGES fallback (600).
THIN_GRID_FIRST_ROW = 4
THIN_GRID_LAST_ROW = 600
# When gridProperties.rowCount is unavailable, fail-closed if the thin backup is this close to
# the static cap (would mean a growing sheet could extend past an unprobed backup window).
THIN_NEAR_CAP_MARGIN = 20


def _default_ledger_emit():
    """Resolve the PW-21 decision-ledger writer for a REAL run: decision_ledger.emit
    (append-only data/ledger/decision_ledger.jsonl). A module-level indirection — NOT an
    inline import in run_guard — so test_mode() can pin it to a no-op for the WHOLE
    self-test (the same globals()-pinning pattern as DEGRADED_FLAG above): without the pin,
    every RERANK_AUTO=1 success-path test that doesn't inject ledger_emit would write its
    FIXTURE rank rows into the REAL tracked ledger. Returns None (loud) if the module is
    unavailable — the publish is already verified by then and must not be aborted."""
    try:
        import decision_ledger  # resolves via SCRIPT_DIR on sys.path (as dossier_fm does)
        return decision_ledger.emit
    except Exception as exc:  # noqa: BLE001
        print(f"[82][LEDGER][WARN] could not import decision_ledger ({exc}); "
              f"skipping ledger (re-rank already published + verified)", file=sys.stderr)
        return None

SPREADSHEET_ID = spreadsheet_id()
# The THREE tabs a re-rank touches (backed up before any write).
TABS = rerank_tabs_dict()

# Full-grid backup/restore range per tab — must COVER the whole data block each
# multi_insert_*.js writes AND every column the rest of the runbook touches, so a
# restore can put every captured row back verbatim.
#   dashboard: multi_insert_dashboard.js writes A4:P (HEADER_ROWS=3 → data row 4 = rowIndex 3),
#              16 cols A..P, via updateCells (value+format). BUT sync_dashboard_extras.js ALSO
#              rewrites col N (13) + cols P/Q/R (15..17) in the SAME runbook, and the LIVE
#              dashboard is 19 cols A..S — so the backup MUST span A..S (not A..P) or a mid-
#              runbook failure/revert would drop Q/R/S (C2). Col S is a GOOGLEFINANCE live cell
#              but is still captured/restored verbatim (a live formula round-trips fine).
#   conviction: multi_insert_conv.js writes A2:U (data row 2 = rowIndex 1), 21 cols A..U.
#   deep: multi_insert_deep.js writes A2:W (data row 2 = rowIndex 1), 23 cols A..W.
# The read window's LAST ROW is derived from the tab's live gridProperties.rowCount at backup
# time (see _sheet_row_count), NOT a static cap — a thin static cap (the old 400) would silently
# fail to back up / restore any data row past it if the sheet ever grows (C2). The value below is
# only a DEGRADE-SAFE FALLBACK used when the rowCount read fails. Empty trailing rows are skipped
# on capture (rows with a blank col A are not backed up and never restored), so reading MORE rows
# than the real data block is always safe.
FULL_GRID_RANGES = {
    # key: (last_col_letter, first_data_row_1based, fallback_last_row_1based)
    "dashboard": ("S", 4, 600),
    "conviction": ("U", 2, 600),
    "deep": ("W", 2, 600),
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


# ---------------------------------------------------------------------------
# COL-N ORACLE (B1) — an INDEPENDENT re-derivation of the col-N "Why" string from
# the dossiers, using the SAME canonical contract the writer targets
# (coln_verdict_word via extract_dashboard_why.extract_why_from_dossier). This is
# the maker≠checker sibling for col N: sync_dashboard_extras.js WRITES col N inside
# the sanctioned runbook with no single-column assert of its own, and the existing
# post-write oracle only checks verdict+conv — so a corrupted col N (wrong ticker's
# "why", a drifted render, a stale carry) would slip through. We re-render the
# expected col-N string from each dossier and assert the LIVE col N matches.
# ---------------------------------------------------------------------------
def build_coln_oracle(tickers, dossiers) -> dict:
    """{ticker: expected_col_n_string} re-derived INDEPENDENTLY from the dossiers via
    extract_dashboard_why.extract_why_from_dossier (the SAME renderer 77/78/sync target —
    a shared MECHANICAL contract, not shared judgment). Keyed by the LIVE label (aliases
    resolved to the canonical dossier the same way build_expected_from_dossiers does), so a
    col-B "ZOMATO" row is checked against the ETERNAL dossier's render. A ticker whose dossier
    yields an EMPTY col-N (un-migrated / no `## One-line thesis`) is OMITTED — the assert only
    fires where there is a canonical string to compare, so it never false-positives on a legacy
    row. Degrade-safe: if the extractor is unavailable the oracle is empty (assert becomes a
    no-op) rather than crashing the guard."""
    try:
        from extract_dashboard_why import extract_why_from_dossier
    except Exception as exc:  # noqa: BLE001 — never crash the guard on a missing extractor.
        print(f"[82][warn] col-N extractor unavailable ({exc}); col-N oracle disabled.",
              file=sys.stderr)
        return {}
    by_alias: dict = {}
    try:
        from build_sweep_universe import build_dossier_authority
        by_alias = build_dossier_authority().get("by_alias", {}) or {}
    except Exception:  # noqa: BLE001 — alias-map failure must NOT crash the guard.
        pass
    out: dict = {}
    for t in tickers:
        rec = dossiers.get(t)
        if rec is None:
            canon = by_alias.get(str(t).upper())
            if canon:
                rec = dossiers.get(canon)
        if not rec:
            continue
        _fp, _fm, text = rec
        rendered = extract_why_from_dossier(text or "")
        if rendered:                      # only assert where there IS a canonical string
            out[str(t).upper()] = rendered
    return out


def assert_after_matches_coln_oracle(after_rows: list[dict], coln_oracle: dict) -> RerankCheck:
    """POST-WRITE-ONLY col-N check (B1): assert each live row's col N ("why") equals the col-N
    string re-derived from its dossier. PURE (no I/O). Only tickers present in `coln_oracle`
    (non-empty canonical render) are checked, so a legacy/un-migrated row never trips it. A
    mismatch means the writer put the wrong/drifted col-N on the grid — run_guard auto-reverts.

    The comparison is on the rendered string verbatim (the writer and this oracle use the SAME
    renderer, so a clean write is byte-identical). Whitespace is stripped on both sides to absorb
    only trailing-space noise from the sheet read."""
    anomalies: list[str] = []
    after = {str(r["ticker"]).upper(): r for r in after_rows}
    for t in sorted(coln_oracle):
        exp = (coln_oracle.get(t) or "").strip()
        row = after.get(t)
        if row is None:
            # a ticker with an oracle but no live row is a set-integrity issue reported
            # elsewhere (assert_rerank_safe); stay silent here to avoid duplicate noise.
            continue
        live = str(row.get("why") or "").strip()
        if live != exp:
            anomalies.append(
                f"{t}: live col-N {live!r} != dossier col-N oracle {exp!r} "
                f"(the write corrupted / drifted the col-N 'why' on the grid)")
    ok = not anomalies
    note = ("post-write col N matches the dossier col-N oracle"
            if ok else f"{len(anomalies)} post-write col-N anomaly/anomalies — ABORT+REVERT")
    return RerankCheck(ok=ok, anomalies=anomalies, note=note)


# ---------------------------------------------------------------------------
# ALL-3-TABS ORDER EQUALITY (E1/E2) — the companion tabs (Conviction & MoS v2,
# Buffett-Munger Deep Ranking) are re-ordered by multi_insert_conv/deep.js from the
# SAME order the dashboard uses. Their per-rank ticker sequence MUST equal the
# dashboard's after a write, or a stale/mismatched order file (the /tmp poisoning
# risk this ticket also fixes) silently desynced the tabs. This pure assert compares
# the ticker ORDER of all three tabs against the PROPOSED order.
# ---------------------------------------------------------------------------
def assert_all_tabs_order(proposed_rows: list[dict], tab_rows: dict) -> RerankCheck:
    """Assert every companion tab's ticker ORDER equals the proposed order. PURE (no I/O).

    Args:
      proposed_rows: the proposed dashboard order [{rank,ticker,...}] (rank-sorted authority).
      tab_rows:      {tab_key: [{rank?,ticker,...}, ...]} for the companion tabs to check
                     (e.g. {"conviction": [...], "deep": [...]}). Each list is compared by its
                     ticker sequence (rank-sorted if a rank is present, else as given).
    A tab whose ticker sequence != the proposed ticker sequence is an anomaly (LOUD, names the
    first divergence). An empty/missing tab list is itself an anomaly (we cannot confirm it
    tracked the dashboard)."""
    def _seq(rows):
        rs = list(rows or [])
        if rs and all("rank" in r and r.get("rank") is not None for r in rs):
            rs = sorted(rs, key=lambda r: int(r["rank"]))
        return [str(r["ticker"]).upper() for r in rs]

    want = _seq(proposed_rows)
    anomalies: list[str] = []
    for key, rows in tab_rows.items():
        got = _seq(rows)
        if not got:
            anomalies.append(f"{key}: empty/unreadable tab — cannot confirm it tracks the dashboard order")
            continue
        if got != want:
            # find the first index that diverges for a precise message
            n = min(len(got), len(want))
            first = next((i for i in range(n) if got[i] != want[i]), n)
            g = got[first] if first < len(got) else "(end)"
            w = want[first] if first < len(want) else "(end)"
            anomalies.append(
                f"{key}: ticker order != dashboard at rank {first + 1} "
                f"(tab={g!r} vs dashboard={w!r}; tab_len={len(got)} dashboard_len={len(want)})")
    ok = not anomalies
    note = ("all companion tabs match the dashboard ticker order"
            if ok else f"{len(anomalies)} tab-order anomaly/anomalies — ABORT+REVERT")
    return RerankCheck(ok=ok, anomalies=anomalies, note=note)


def _orphan_row_indexes(first_row: int, last_row: int, backed_row_indexes) -> list[int]:
    """PURE (C3): the 0-based ABSOLUTE row indexes a revert must CLEAR — every data row from
    (max backed-up rowIndex + 1) through the sheet extent recorded at backup time (last_row,
    1-based), i.e. the rows a bad write appended past the backed-up block. Returns [] when the
    write did not extend past the backup (the common clean case).

    Args:
      first_row:          1-based first data row of the tab (from the backup).
      last_row:           1-based sheet extent captured at backup time.
      backed_row_indexes: the 0-based rowIndexes present in the backup (the rows being restored).
    Keeping this in Python (not the node string) makes the orphan math unit-testable offline;
    the node helper just clears whatever indexes this returns (maker owns the logic)."""
    idxs = [int(i) for i in (backed_row_indexes or [])]
    # 0-based max backed row; if the backup is somehow empty, anchor just above first_row.
    max_backed = max(idxs) if idxs else (int(first_row) - 2)
    last = int(last_row or 0)
    # clear (0-based) from max_backed+1 .. last-1 inclusive (last_row is a 1-based extent).
    return list(range(max_backed + 1, last))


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
def _read_live_grid(tab_title: str, runner=subprocess.run,
                    *, last_row: int = THIN_GRID_LAST_ROW) -> list[dict]:
    """Read the live dashboard rows as [{ticker,rank,verdict,conv,iv_base,why,...}] via a
    small node helper. Live-mode only. Returns [] on failure (caller treats as 'cannot read'
    and STOPS — never writes on an unreadable grid).

    `last_row` is the 1-based sheet row for the thin read's bottom edge (default 600, aligned
    with the full-grid backup fallback — NOT the old static 300 cap)."""
    node = r"""
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const ROOT="%ROOT%";
const SS="%SS%";
const TAB="%TAB%";
const LAST=%LAST%;
const c=JSON.parse(await fs.readFile(path.join(ROOT,"credentials.json"),"utf8"));
const auth=new google.auth.OAuth2(c.client_id,c.client_secret);
auth.setCredentials({refresh_token:c.refresh_token});
const sheets=google.sheets({version:"v4",auth});
const r=await sheets.spreadsheets.values.get({spreadsheetId:SS,range:`'${TAB}'!A4:P${LAST}`,valueRenderOption:"FORMULA"});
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
                .replace("%TAB%", tab_title).replace("%LAST%", str(last_row)))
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


def _read_tab_tickers(tab_title: str, first_row: int, runner=subprocess.run) -> list[dict]:
    """Read a companion tab's per-rank [{rank, ticker}] (col A rank + col B ticker) via a small
    node helper, for the E1/E2 all-3-tabs order check. Live-mode only. Rows with a blank/non-
    numeric col A are skipped. Returns [] on failure (the tab-order assert then reports the tab
    as unreadable — which itself trips the post-write check, so a read failure never passes
    silently)."""
    node = r"""
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const ROOT="%ROOT%";
const SS="%SS%";
const TAB="%TAB%";
const FIRST=%FIRST%;
const c=JSON.parse(await fs.readFile(path.join(ROOT,"credentials.json"),"utf8"));
const auth=new google.auth.OAuth2(c.client_id,c.client_secret);
auth.setCredentials({refresh_token:c.refresh_token});
const sheets=google.sheets({version:"v4",auth});
const r=await sheets.spreadsheets.values.get({spreadsheetId:SS,range:`'${TAB}'!A${FIRST}:B600`,valueRenderOption:"FORMULA"});
const rows=[];
for (const row of (r.data.values||[])){
  const a=row[0]; if(a===''||a==null||!/^\d+$/.test(String(a))) continue;
  let tk=row[1]; if(typeof tk==="string"){const m=tk.match(/,\s*"([^"]+)"\)\s*$/); if(m) tk=m[1];}
  if(tk===''||tk==null) continue;
  rows.push({rank:Number(a), ticker:tk});
}
console.log(JSON.stringify(rows));
"""
    node = (node.replace("%ROOT%", str(BRIDGE)).replace("%SS%", SPREADSHEET_ID)
                .replace("%TAB%", tab_title).replace("%FIRST%", str(first_row)))
    helper = BRIDGE / "_rerank_read_tabtk.mjs"
    try:
        helper.write_text(node)
        out = runner(["node", str(helper)], cwd=str(BRIDGE), capture_output=True,
                     text=True, timeout=120)
        if getattr(out, "returncode", 1) != 0:
            print(f"[82][warn] tab-ticker read of '{tab_title}' failed rc={out.returncode}: "
                  f"{(out.stderr or '')[-200:]}", file=sys.stderr)
            return []
        return json.loads(out.stdout)
    except Exception as exc:  # noqa: BLE001
        print(f"[82][warn] tab-ticker read of '{tab_title}' raised: {exc}", file=sys.stderr)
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


def _backup_tabs(backup_dir: Path, runner=subprocess.run, *,
                 thin_last_row: int = THIN_GRID_LAST_ROW) -> dict:
    """Dump all 3 tabs' grids to backup_dir BEFORE anything. Returns {tab:rows}. On any
    failure returns {} (caller STOPS — no write without a backup)."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    dumps = {}
    for key, (title, _gid) in TABS.items():
        rows = _read_live_grid(title, runner=runner, last_row=thin_last_row)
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


def _sheet_row_count(gid: int, runner=subprocess.run) -> int | None:
    """Read a tab's live gridProperties.rowCount via a node helper. Used to derive the
    full-grid backup's last row from the ACTUAL sheet extent instead of a static cap (C2:
    a thin static cap would silently miss any data row past it if the sheet grows). Returns
    the integer rowCount, or None on any failure (caller falls back to the static cap)."""
    node = r"""
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const ROOT="%ROOT%";
const SS="%SS%";
const GID=%GID%;
const c=JSON.parse(await fs.readFile(path.join(ROOT,"credentials.json"),"utf8"));
const auth=new google.auth.OAuth2(c.client_id,c.client_secret);
auth.setCredentials({refresh_token:c.refresh_token});
const sheets=google.sheets({version:"v4",auth});
const got=await sheets.spreadsheets.get({spreadsheetId:SS,
  fields:"sheets.properties(sheetId,gridProperties.rowCount)"});
const s=(got.data.sheets||[]).map(x=>x.properties).find(p=>String(p.sheetId)===String(GID));
console.log(JSON.stringify(s && s.gridProperties ? s.gridProperties.rowCount : null));
"""
    node = (node.replace("%ROOT%", str(BRIDGE)).replace("%SS%", SPREADSHEET_ID)
                .replace("%GID%", str(gid)))
    helper = BRIDGE / "_rerank_rowcount.mjs"
    try:
        helper.write_text(node)
        out = runner(["node", str(helper)], cwd=str(BRIDGE), capture_output=True,
                     text=True, timeout=120)
        if getattr(out, "returncode", 1) != 0:
            print(f"[82][warn] rowCount read for gid {gid} failed rc={out.returncode}: "
                  f"{(out.stderr or '')[-200:]}", file=sys.stderr)
            return None
        val = json.loads(out.stdout)
        return int(val) if val is not None else None
    except Exception as exc:  # noqa: BLE001
        print(f"[82][warn] rowCount read for gid {gid} raised: {exc}", file=sys.stderr)
        return None
    finally:
        try:
            helper.unlink()
        except OSError:
            pass


def _backup_tabs_full(backup_dir: Path, runner=subprocess.run,
                      *, thin_counts: dict[str, int] | None = None) -> dict:
    """Dump ALL 3 tabs' FULL grids (values+formats, every column) to
    backup_dir/<key>_before_grid.json BEFORE any write. This is the RESTORABLE backup
    _auto_revert reads. Returns {key: rows}. On ANY failure/empty for ANY tab returns {}
    (caller STOPS — never write without a complete restorable backup of all 3 tabs).

    The read window's LAST ROW is the tab's live gridProperties.rowCount (C2), so the
    backup can never thin-read past the real data block; the static FULL_GRID_RANGES value
    is only a degrade-safe fallback when the rowCount read fails — and ONLY when the thin
    backup is NOT near that cap (PW-37 fail-closed). The full-grid row count MUST be ≥
    the thin backup row count for the same tab (cross-check). The RESOLVED last_row is
    persisted into the backup JSON (`last_row`) so _auto_revert's orphan-row clear (C3) knows
    exactly how far the sheet extended when the backup was taken."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    thin_counts = thin_counts or {}
    dumps = {}
    for key, (title, gid) in TABS.items():
        last_col, first_row, fallback_last_row = FULL_GRID_RANGES[key]
        thin_n = int(thin_counts.get(key) or 0)
        # derive the read extent from the LIVE rowCount; fail-closed on probe failure near cap.
        rc = _sheet_row_count(gid, runner=runner)
        if rc and rc >= first_row:
            last_row = rc
            print(f"[82] '{title}' live rowCount={rc} -> backup window A{first_row}:{last_col}{last_row}")
        else:
            cap_data_rows = fallback_last_row - first_row + 1
            if thin_n >= cap_data_rows - THIN_NEAR_CAP_MARGIN:
                print(f"[82][FATAL] '{title}' rowCount probe failed/unavailable ({rc}) AND "
                      f"thin backup has {thin_n} rows (near static cap {fallback_last_row}) — "
                      f"REFUSING fallback backup (fail-closed; sheet may extend past cap).",
                      file=sys.stderr)
                return {}
            last_row = fallback_last_row
            print(f"[82][warn] '{title}' rowCount unavailable/too-small ({rc}); "
                  f"falling back to static cap {fallback_last_row} (thin_n={thin_n})",
                  file=sys.stderr)
        rows = _read_full_grid(title, last_col, first_row, last_row, runner=runner)
        if not rows:
            print(f"[82][warn] FULL-GRID backup of '{title}' came back empty — refusing to "
                  f"proceed (cannot guarantee a faithful restore).", file=sys.stderr)
            return {}
        if thin_n > 0 and len(rows) < thin_n:
            print(f"[82][FATAL] FULL-GRID backup of '{title}' captured {len(rows)} rows but "
                  f"thin backup had {thin_n} — truncated backup; STOP (fail-closed).",
                  file=sys.stderr)
            return {}
        (backup_dir / f"{key}_before_grid.json").write_text(json.dumps(
            {"tab": title, "gid": gid, "last_col": last_col,
             "first_row": first_row, "last_row": last_row, "rows": rows}, ensure_ascii=False))
        dumps[key] = rows
        print(f"[82] full-grid backup '{title}': {len(rows)} rows "
              f"-> {key}_before_grid.json")
    return dumps


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def _write_rerank_corrupt_marker(*, backup_dir: str | None, reason: str,
                                 degraded_flag: Path | None = None,
                                 corrupt_flag: Path | None = None) -> None:
    """Cross-cycle observability when _auto_revert fails (PW-37).

    Writes news_refresh.rerank_corrupt (heartbeat probe) AND refreshes DEGRADED so 73's
    stage-3c gate refuses the NEXT re-rank until an operator clears both flags."""
    if degraded_flag is None:
        degraded_flag = DEGRADED_FLAG
    if corrupt_flag is None:
        corrupt_flag = RERANK_CORRUPT_FLAG
    ts = datetime.now().astimezone().isoformat(timespec="seconds")
    body = (f"RERANK_CORRUPT {ts}\n"
            f"reason: {reason}\n"
            f"backup_dir: {backup_dir or '(unknown)'}\n")
    try:
        corrupt_flag.parent.mkdir(parents=True, exist_ok=True)
        corrupt_flag.write_text(body, encoding="utf-8")
        degraded_flag.write_text(
            f"RERANK_CORRUPT — programmatic restore failed; sheet may be mid-corruption\n{body}",
            encoding="utf-8")
        print(f"[82][RERANK_CORRUPT] wrote {corrupt_flag.name} + DEGRADED — "
              f"NEXT cycle must NOT re-rank until operator clears.\n{body}", file=sys.stderr)
    except OSError as exc:  # noqa: BLE001 — best-effort; still loud
        print(f"[82][RERANK_CORRUPT][WARN] could not write corrupt marker ({exc}); "
              f"reason was: {reason}", file=sys.stderr)


def _resolve_thin_last_row(gid: int, runner=subprocess.run) -> int:
    """Dashboard thin-read extent from live rowCount, else THIN_GRID_LAST_ROW."""
    rc = _sheet_row_count(gid, runner=runner)
    if rc and rc >= THIN_GRID_FIRST_ROW:
        return rc
    return THIN_GRID_LAST_ROW


def run_guard(*, tag: str, dossiers=None, runner=subprocess.run,
              read_current=None, build_order=None, do_publish=None,
              read_tabs=None,
              backup_dir: Path | None = None,
              degraded_flag: Path | None = None,
              rerank_corrupt_flag: Path | None = None,
              ledger_emit=None) -> dict:
    """Guarded Stage-6 publish orchestration.

    Steps (RERANK_AUTO default OFF):
      1. backup all 3 tabs (live mode) — skipped if read_current is injected (test path).
      2. build the proposed order (build_consolidation_publish --tag) -> proposed rows.
      3. read the CURRENT live dashboard rows.
      4. build the expected {ticker:(verdict,conv,iv_base)} oracle + the col-N oracle from the
         re-graded dossiers and AUGMENT proposed rows with the oracle iv_base (order file lacks it).
      5. assert_rerank_safe(current, proposed, expected). Print the order-diff.
      6. if NOT RERANK_AUTO -> STOP (dry-run only). if RERANK_AUTO=1 AND ok -> publish, then
         re-read + re-assert (dashboard verdict/conv + col N + all-3-tabs order), auto-revert on
         anomaly.

    Injectables (`read_current`, `build_order`, `do_publish`, `read_tabs`, dossiers) let the
    self-test run fully offline. In production they default to the real node/py runbook steps.
    `read_tabs()` -> {"conviction": [{rank,ticker}], "deep": [...]} for the E1/E2 tab-order check."""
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

    # ---- 0b. RERANK_CORRUPT refusal (PW-37) — prior cycle left the sheet mid-corruption ----
    if rerank_corrupt_flag is None:
        rerank_corrupt_flag = RERANK_CORRUPT_FLAG
    try:
        if rerank_corrupt_flag.exists():
            first = ""
            try:
                first = (rerank_corrupt_flag.read_text(encoding="utf-8").strip().splitlines()
                         or [""])[0]
            except OSError:
                first = "(marker present, body unreadable)"
            result["rerank_corrupt"] = True
            result["stopped_reason"] = (f"RERANK_CORRUPT marker present ({first}) — prior "
                                        f"auto-revert failed; REFUSING to re-rank.")
            print(f"[82] {result['stopped_reason']}", file=sys.stderr)
            return result
    except OSError as exc:
        result["rerank_corrupt"] = True
        result["stopped_reason"] = (f"could not check RERANK_CORRUPT marker ({exc}) — "
                                    f"failing closed, REFUSING to re-rank.")
        print(f"[82] {result['stopped_reason']}", file=sys.stderr)
        return result

    if dossiers is None:
        from dossier_fm import load_all_dossiers
        dossiers = load_all_dossiers()

    # ---- 1. backup (live only) ----
    if read_current is None:
        bdir = backup_dir or (BACKUP_ROOT / tag)
        thin_last_row = _resolve_thin_last_row(TABS["dashboard"][1], runner=runner)
        # 1a. thin 8-col projection (the checksum oracle path may rely on it) — keep as-is.
        backups = _backup_tabs(bdir, runner=runner, thin_last_row=thin_last_row)
        if not backups:
            result["stopped_reason"] = "backup-failed (could not dump all 3 tabs) — STOP"
            print(f"[82] {result['stopped_reason']}", file=sys.stderr)
            return result
        thin_counts = {k: len(v) for k, v in backups.items()}
        # 1b. FULL-GRID dump (all cols + values + formats) — the RESTORABLE backup that
        #     _auto_revert reads. If ANY of the 3 full dumps fails/empty, STOP: we never
        #     write the live sheet without a complete restorable backup of all 3 tabs.
        full = _backup_tabs_full(bdir, runner=runner, thin_counts=thin_counts)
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
        current = _read_live_grid(TABS["dashboard"][0], runner=runner,
                                  last_row=_resolve_thin_last_row(TABS["dashboard"][1],
                                                                  runner=runner))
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
    # B1: independent col-N oracle (re-rendered from the dossiers via the shared contract) —
    # used post-write to assert the LIVE col N ("why") the sanctioned sync writer produced.
    coln_oracle = build_coln_oracle(tickers, dossiers)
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
        # C1: a mid-runbook failure (e.g. multi_insert_conv/deep/sync fails AFTER
        # multi_insert_dashboard.js already reordered the dashboard) leaves the LOCKED
        # dashboard reordered with a partial/inconsistent write and NO revert. ANY publish-step
        # exception must therefore AUTO-REVERT all touched columns A..S from the full-grid backup,
        # not just record the failure. We mark wrote_live=True (a write DID land before the raise)
        # so the state is honest. Only attempt the revert when a real backup was taken (live path:
        # read_current is None); the injected-test path has no backup dir.
        result["wrote_live"] = True
        result["stopped_reason"] = (f"live publish raised: {exc} — mid-runbook failure; "
                                    f"AUTO-REVERTING from backup at {result.get('backup_dir')}")
        print(f"[82] {result['stopped_reason']}", file=sys.stderr)
        result["anomalies"] += [f"PUBLISH-STEP-FAILED: {exc}"]
        if read_current is None:
            restored = _auto_revert(result.get("backup_dir"), runner=runner)
            result["reverted"] = True
            result["revert_ok"] = bool(restored)
            if not restored:
                _write_rerank_corrupt_marker(
                    backup_dir=result.get("backup_dir"),
                    reason=f"mid-runbook publish failure; auto-revert failed ({exc})",
                    degraded_flag=degraded_flag,
                    corrupt_flag=rerank_corrupt_flag)
        result["ok"] = False
        return result

    # re-read + re-assert consistency after the write. FOUR independent post-write checks
    # (any failing aborts + reverts):
    #   (a) assert_rerank_safe(after, proposed, ...) — set integrity + non-grade column drift.
    #   (b) assert_after_matches_oracle(after, expected) — the AFTER grid's verdict+conv match
    #       the dossier oracle DIRECTLY (closes the verdict/conv post-write blind spot that
    #       (a) cannot see, since (a) compares after-vs-proposed and excludes the grades).
    #   (c) assert_after_matches_coln_oracle(after, coln_oracle) — the AFTER grid's col N ("why")
    #       matches the dossier col-N render (B1: sync_dashboard_extras.js writes col N with no
    #       single-column assert of its own; this is the independent post-write oracle for it).
    #   (d) assert_all_tabs_order(proposed, {conviction, deep}) — the two companion tabs were
    #       re-ordered to the SAME ticker sequence as the dashboard (E1/E2: they read the order
    #       file — a stale/poisoned one would desync them; this catches that).
    thin_last = (_resolve_thin_last_row(TABS["dashboard"][1], runner=runner)
                 if read_current is None else THIN_GRID_LAST_ROW)
    after = (_read_live_grid(TABS["dashboard"][0], runner=runner, last_row=thin_last)
             if read_current is None else read_current())
    if not after:
        after_anoms = ["post-write grid unreadable"]
    else:
        after_check = assert_rerank_safe(after, proposed, expected)
        oracle_check = assert_after_matches_oracle(after, expected)
        coln_check = assert_after_matches_coln_oracle(after, coln_oracle)
        # (d) all-3-tabs ticker-order equality: read the companion tabs' order, compare to proposed.
        if read_tabs is not None:
            tab_rows = read_tabs()
        elif read_current is None:
            tab_rows = {
                "conviction": _read_tab_tickers(TABS["conviction"][0],
                                                FULL_GRID_RANGES["conviction"][1], runner=runner),
                "deep": _read_tab_tickers(TABS["deep"][0],
                                          FULL_GRID_RANGES["deep"][1], runner=runner),
            }
        else:
            tab_rows = None
        tab_check = (assert_all_tabs_order(proposed, tab_rows) if tab_rows is not None
                     else RerankCheck(ok=True, anomalies=[]))
        after_anoms = (after_check.anomalies + oracle_check.anomalies
                       + coln_check.anomalies + tab_check.anomalies)
    if after_anoms:
        result["anomalies"] += ["POST-WRITE: " + a for a in after_anoms]
        result["stopped_reason"] = ("POST-WRITE anomaly — AUTO-REVERT required from backup "
                                    f"{result.get('backup_dir')}")
        print(f"[82] {result['stopped_reason']}", file=sys.stderr)
        restored = _auto_revert(result.get("backup_dir"), runner=runner)
        result["reverted"] = True
        result["revert_ok"] = bool(restored)
        if not restored:
            _write_rerank_corrupt_marker(
                backup_dir=result.get("backup_dir"),
                reason="post-write anomaly; auto-revert failed",
                degraded_flag=degraded_flag,
                corrupt_flag=rerank_corrupt_flag)
        result["ok"] = False
        return result

    print("[82] LIVE publish OK; post-write consistency re-asserted PASS "
          "(set integrity + verdict/conv vs oracle + col-N vs oracle + all-3-tabs order).")

    # ---- PW-21 DECISION LEDGER: record the rank changes this re-rank PUBLISHED. ----
    # We are here only AFTER wrote_live=True AND all four post-write consistency checks
    # passed, so every rank delta in check.rank_changes was actually applied to the LOCKED
    # dashboard and verified. One append-only row per ticker (field=rank, actor=rerank,
    # trigger=null — a re-rank is a consequence of prior graded-field changes, not a single
    # event). Best-effort: a ledger failure is loud but must NEVER abort or revert a
    # correctly-published, already-verified re-rank.
    if ledger_emit is None:
        ledger_emit = _default_ledger_emit()
    if ledger_emit is not None:
        recorded = 0
        for t, old_r, new_r in result.get("rank_changes", []):
            try:
                if ledger_emit(ticker=t, field="rank", old=old_r, new=new_r,
                               trigger_event_id=None, actor="rerank"):
                    recorded += 1
            except Exception as exc:  # noqa: BLE001 — audit is best-effort by contract
                print(f"[82][LEDGER][WARN] failed to record rank change {t} "
                      f"{old_r}->{new_r}: {exc} (re-rank NOT aborted)", file=sys.stderr)
        result["ledger_rows"] = recorded
        print(f"[82] decision ledger: recorded {recorded} rank-change row(s).")

    return result


def _live_publish(tag: str, runner=subprocess.run) -> None:
    """Run the real publish runbook (live writes). Only reached under RERANK_AUTO=1."""
    order_file = str(OUT_DIR / f"dashboard_order_{tag}.json")
    new_file = str(OUT_DIR / f"new_stocks_{tag}.json")
    # E1/E2: the canonical, tag-named companion order file build_companion_publish.py writes.
    # multi_insert_conv/deep.js read COMP_ORDER_FILE (this exact path) instead of the mutable
    # /tmp/order31_comp.json, so a stale/poisoned /tmp file can no longer silently reorder the
    # companion tabs against a different order than the dashboard.
    comp_order_file = str(OUT_DIR / f"comp_order_{tag}.json")
    env = dict(os.environ)
    env["COMP_ORDER_FILE"] = comp_order_file
    env["CONV_ROWS_FILE"] = str(OUT_DIR / f"conv_new_{tag}.json")
    env["DEEP_ROWS_FILE"] = str(OUT_DIR / f"deep_new_{tag}.json")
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

        # C3 orphan-row clear: compute (IN PYTHON, so it is unit-testable offline) the absolute
        # 0-based rows a bad write may have appended PAST the backed-up extent — every data row
        # from (max backed rowIndex + 1) through the sheet extent captured at backup time
        # (last_row). The node helper below just clears the exact indexes we compute here (across
        # the tab's full column span A..last_col), so the restore is a faithful row-for-row image
        # AND nothing survives past the real data block. maker≠checker: Python owns the logic.
        def _end_col_index(letter: str) -> int:
            n = 0
            for ch in str(letter or "P").upper():
                n = n * 26 + (ord(ch) - 64)
            return n  # 1-based count == exclusive end index for a 0-based start of 0

        clear_plan = {}
        for key, (title, gid) in TABS.items():
            data = payloads[key]
            rows = data.get("rows") or []
            backed = [r.get("rowIndex") for r in rows if r.get("rowIndex") is not None]
            orphans = _orphan_row_indexes(int(data.get("first_row") or 1),
                                          int(data.get("last_row") or 0), backed)
            clear_plan[key] = {"gid": gid, "endCol": _end_col_index(data.get("last_col")),
                               "rowIndexes": orphans}

        print("[82][REVERT] AUTO-REVERT starting — restoring all 3 tabs from full-grid "
              f"backup at {bdir}:", file=sys.stderr)
        for key, (title, _gid) in TABS.items():
            n_orphans = len(clear_plan[key]["rowIndexes"])
            print(f"[82][REVERT]   '{title}': {len(payloads[key]['rows'])} rows to restore"
                  f"{f', {n_orphans} orphan row(s) to clear' if n_orphans else ''}",
                  file=sys.stderr)

        # The node helper (a dumb executor) restores each captured row to its absolute rowIndex
        # via updateCells, then clears the exact orphan indexes CLEAR tells it to.
        node = r"""
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const ROOT="%ROOT%";
const SS="%SS%";
const BDIR="%BDIR%";
const KEYS=%KEYS%;          // [["dashboard", gid], ["conviction", gid], ["deep", gid]]
const CLEAR=%CLEAR%;        // {key:{gid,endCol,rowIndexes:[...]}} — orphan rows to blank (C3)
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
  // C3 orphan-row clear: blank the exact rows Python computed (past the backed-up extent).
  const plan=CLEAR[key]||{endCol:16, rowIndexes:[]};
  for(const ri of (plan.rowIndexes||[])){
    requests.push({updateCells:{
      range:{sheetId:gid, startRowIndex:ri, endRowIndex:ri+1, startColumnIndex:0, endColumnIndex:plan.endCol},
      fields:"userEnteredValue,userEnteredFormat",
      rows:[{values:[]}],
    }});
  }
  if(requests.length===0){ report[key]={written:0, cleared:0, replies:0}; continue; }
  const res=await sheets.spreadsheets.batchUpdate({spreadsheetId:SS, requestBody:{requests}});
  report[key]={written:rows.length, cleared:(plan.rowIndexes||[]).length, replies:(res.data.replies||[]).length};
}
console.log(JSON.stringify(report));
"""
        keys_json = json.dumps([[k, gid] for k, (_t, gid) in TABS.items()])
        node = (node.replace("%ROOT%", str(BRIDGE)).replace("%SS%", SPREADSHEET_ID)
                    .replace("%BDIR%", str(bdir)).replace("%KEYS%", keys_json)
                    .replace("%CLEAR%", json.dumps(clear_plan)))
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
            rep = report.get(key) or {}
            wrote = rep.get("written")
            cleared = rep.get("cleared", 0)
            print(f"[82][REVERT]   restored '{title}': {wrote} rows written"
                  f"{f', {cleared} orphan row(s) cleared' if cleared else ''}.",
                  file=sys.stderr)
        print(f"[82][REVERT] AUTO-REVERT SUCCEEDED — all 3 tabs restored from {bdir} "
              f"(orphan rows past the backed-up extent cleared). "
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



def _selftest_fullgrid_rows(n: int, *, first_row: int = 4) -> list:
    """Fake full-grid backup rows; count must match thin backup (PW-37 cross-check)."""
    tickers = ["IGI", "BEL", "AWL", "TEXRAIL", "X"]
    out = []
    for i in range(max(n, 0)):
        tk = tickers[i] if i < len(tickers) else f"T{i}"
        out.append({"rowIndex": first_row - 1 + i, "values": [
            {"userEnteredValue": {"numberValue": i + 1}},
            {"userEnteredValue": {"stringValue": tk}}]})
    return out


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

    # PW-21: pin the module's default ledger resolver to a NO-OP for the whole self-test
    # (same pinning pattern as DEGRADED_FLAG above). Without this, every RERANK_AUTO=1
    # success-path test that does not inject its own ledger_emit would fall through to the
    # REAL decision_ledger.emit and append FIXTURE rank rows to the real tracked ledger.
    # The dedicated PW-21 tests below inject their own capturing/raising emitters, which
    # take precedence over this default. Restored alongside DEGRADED_FLAG at the end.
    _saved_ledger_default = globals()["_default_ledger_emit"]
    globals()["_default_ledger_emit"] = lambda: (
        lambda *, ticker, field, old, new, trigger_event_id, actor: True)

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
    # PW-21: a CAPTURING ledger emitter (same signature as decision_ledger.emit). The safe
    # pure_reorder moves 2 ranks (AWL 3->2, BEL 2->3), so a successful guarded publish must
    # append EXACTLY 2 rank-change rows (actor=rerank, trigger=null).
    ledger_sink: list = []

    def _capturing_ledger(*, ticker, field, old, new, trigger_event_id, actor):
        ledger_sink.append({"ticker": ticker, "field": field, "old": old, "new": new,
                            "trigger_event_id": trigger_event_id, "actor": actor})
        return True

    try:
        res2 = run_guard(tag="selftest", dossiers=fake_dossiers,
                         read_current=lambda: current,        # post-write read == proposed-safe
                         build_order=lambda tag: pure_reorder,
                         do_publish=fake_publish,
                         ledger_emit=_capturing_ledger)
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
    # PW-21 ledger: exactly 2 rank-change rows appended, all actor=rerank, trigger=null.
    check("(v-b) PW-21: 2 rank-change ledger rows recorded (AWL 3->2, BEL 2->3)",
          len(ledger_sink) == 2 and res2.get("ledger_rows") == 2)
    check("(v-b) PW-21: every ledger row is field=rank actor=rerank trigger=null",
          all(r["field"] == "rank" and r["actor"] == "rerank"
              and r["trigger_event_id"] is None for r in ledger_sink))
    _awl = next((r for r in ledger_sink if r["ticker"] == "AWL"), None)
    _bel = next((r for r in ledger_sink if r["ticker"] == "BEL"), None)
    check("(v-b) PW-21: AWL row old=3 new=2, BEL row old=2 new=3 (exact deltas)",
          _awl is not None and _awl["old"] == 3 and _awl["new"] == 2
          and _bel is not None and _bel["old"] == 2 and _bel["new"] == 3)

    # ---- (v-b2) a ledger-write FAILURE is loud but NEVER aborts/reverts a verified publish ----
    print("\n--- (v-b2) PW-21: ledger emitter raising must NOT abort a verified re-rank ---")
    publish_called["hit"] = False
    os.environ["RERANK_AUTO"] = "1"

    def _raising_ledger(*, ticker, field, old, new, trigger_event_id, actor):
        raise RuntimeError("simulated ledger I/O failure")

    ledger_crashed = False
    try:
        res2b = run_guard(tag="selftest", dossiers=fake_dossiers,
                          read_current=lambda: current,
                          build_order=lambda tag: pure_reorder,
                          do_publish=fake_publish,
                          ledger_emit=_raising_ledger)
    except Exception:
        ledger_crashed = True
    finally:
        os.environ.pop("RERANK_AUTO", None)
    check("(v-b2) ledger emitter raising did NOT propagate (run_guard returned)",
          ledger_crashed is False)
    check("(v-b2) publish still succeeded + verified (wrote_live=True, ok=True)",
          res2b["wrote_live"] is True and res2b["ok"] is True)
    check("(v-b2) ledger_rows==0 recorded on the failing emitter (loud, contained)",
          res2b.get("ledger_rows") == 0)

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
        """Simulate the full-grid backup files _backup_tabs_full would have written (incl. the
        resolved `last_row` extent so the C3 orphan-clear has a bound to work against)."""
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
                {"tab": title, "gid": gid, "last_col": last_col, "first_row": first_row,
                 "last_row": first_row + 1, "rows": rows}, ensure_ascii=False))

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
            return _FakeProc(0, json.dumps(_selftest_fullgrid_rows(3)), "")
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
                return _FakeProc(0, json.dumps(_selftest_fullgrid_rows(3)), "")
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

    # =======================================================================
    # PW-10 HARDENING TESTS (C1 mid-runbook revert, C2 full-width A..S backup +
    # rowCount extent, C3 orphan-row clear, B1 col-N oracle, E1/E2 order file +
    # all-3-tabs order). All offline via injected fakes; zero network.
    # =======================================================================

    # ---- (P10-C2) full-width A..S backup: FULL_GRID_RANGES spans S, and _backup_tabs_full
    #      derives the read extent from the LIVE rowCount (not the static cap) and persists it. ----
    print("\n--- (P10-C2) full-width A..S backup + rowCount-derived extent ---")
    check("(P10-C2) dashboard backup range spans col S (covers N + P/Q/R, live A..S)",
          FULL_GRID_RANGES["dashboard"][0] == "S")
    check("(P10-C2) conviction/deep ranges still span U/W (>= their write width)",
          FULL_GRID_RANGES["conviction"][0] == "U" and FULL_GRID_RANGES["deep"][0] == "W")

    c2 = {"rowcount_reads": 0, "fullgrid_ranges": [], "backup_last_rows": {}}

    def fake_runner_c2(cmd, **kw):
        leaf = str(cmd[-1])
        if leaf.endswith("_rerank_rowcount.mjs"):
            c2["rowcount_reads"] += 1
            # simulate a sheet that grew to 512 rows (well past the old 400 static cap)
            return _FakeProc(0, json.dumps(512), "")
        if leaf.endswith("_rerank_read_fullgrid.mjs"):
            # capture the RANGE the helper was built with (proves S + rowCount extent)
            try:
                src = Path(cmd[-1]).read_text()
                import re as _re
                mm = _re.search(r'const RANGE="([^"]+)"', src)
                if mm:
                    c2["fullgrid_ranges"].append(mm.group(1))
            except OSError:
                pass
            return _FakeProc(0, json.dumps(_selftest_fullgrid_rows(3)), "")
        if leaf.endswith("_rerank_read_grid.mjs"):
            return _FakeProc(0, json.dumps(current), "")
        return _FakeProc(0, "[]", "")

    with tempfile.TemporaryDirectory() as td:
        bdir = Path(td) / "c2"
        full = _backup_tabs_full(bdir, runner=fake_runner_c2)
        for key in TABS:
            try:
                data = json.loads((bdir / f"{key}_before_grid.json").read_text())
                c2["backup_last_rows"][key] = data.get("last_row")
            except OSError:
                c2["backup_last_rows"][key] = None
    check("(P10-C2) _backup_tabs_full read the live rowCount for all 3 tabs",
          c2["rowcount_reads"] == 3)
    check("(P10-C2) backup read window uses the rowCount extent (512), not the 400/600 cap",
          len(c2["fullgrid_ranges"]) == 3
          and all(str(r).endswith("512") for r in c2["fullgrid_ranges"]))
    check("(P10-C2) dashboard read window is A4:S512 (full width + live extent)",
          "A4:S512" in c2["fullgrid_ranges"])
    check("(P10-C2) resolved last_row (512) is persisted into every backup JSON (for C3)",
          all(c2["backup_last_rows"][k] == 512 for k in TABS))

    # rowCount UNAVAILABLE -> fall back to the static cap (never crash / never thin past data).
    def fake_runner_c2_norc(cmd, **kw):
        leaf = str(cmd[-1])
        if leaf.endswith("_rerank_rowcount.mjs"):
            return _FakeProc(1, "", "boom")           # rowCount read fails
        if leaf.endswith("_rerank_read_fullgrid.mjs"):
            try:
                src = Path(cmd[-1]).read_text()
                import re as _re
                mm = _re.search(r'const RANGE="([^"]+)"', src)
                if mm:
                    c2.setdefault("fallback_ranges", []).append(mm.group(1))
            except OSError:
                pass
            return _FakeProc(0, json.dumps([{"rowIndex": 3, "values": [
                {"userEnteredValue": {"numberValue": 1}}]}]), "")
        return _FakeProc(0, "[]", "")

    with tempfile.TemporaryDirectory() as td:
        full2 = _backup_tabs_full(Path(td) / "c2b", runner=fake_runner_c2_norc)
    check("(P10-C2) rowCount unavailable -> falls back to the static cap 600 (dashboard A4:S600)",
          "A4:S600" in c2.get("fallback_ranges", []))
    check("(P10-C2) rowCount-fallback still produced a non-empty backup (degrade-safe)",
          bool(full2))

    # ---- (P10-C3) orphan-row clear: _auto_revert blanks rows past the backed-up extent. ----
    print("\n--- (P10-C3) _auto_revert clears orphan rows past the backed-up extent ---")
    # (P10-C3-pure) the orphan-index math (Python-owned, unit-testable):
    #   backup covered rows 4..10 (0-based 3..9); the sheet extended to 15 (1-based) after a bad
    #   write -> orphans are 0-based 10..14. Clean case (extent == last backed row) -> no orphans.
    check("(P10-C3) _orphan_row_indexes: rows appended past the extent are all cleared",
          _orphan_row_indexes(4, 15, [3, 4, 5, 6, 7, 8, 9]) == [10, 11, 12, 13, 14])
    check("(P10-C3) _orphan_row_indexes: NO orphans when extent == last backed row (clean write)",
          _orphan_row_indexes(4, 10, [3, 4, 5, 6, 7, 8, 9]) == [])
    check("(P10-C3) _orphan_row_indexes: NO orphans when the write SHRANK the block",
          _orphan_row_indexes(4, 6, [3, 4, 5, 6, 7, 8, 9]) == [])
    check("(P10-C3) _orphan_row_indexes: empty backup anchors the clear at first_row",
          _orphan_row_indexes(4, 6, []) == [3, 4, 5])

    # (P10-C3-plumbing) _auto_revert must EMIT the computed orphan indexes into the node CLEAR
    # plan. Backup rows at 0-based 3 & 4, sheet extent last_row=8 -> orphans 0-based 5,6,7.
    c3 = {"clear_plan": None}

    def _write_c3_backups_with_orphans(bdir: Path):
        bdir.mkdir(parents=True, exist_ok=True)
        for key, (title, gid) in TABS.items():
            last_col, first_row, _ = FULL_GRID_RANGES[key]
            rows = [
                {"rowIndex": first_row - 1, "values": [{"userEnteredValue": {"numberValue": 1}}]},
                {"rowIndex": first_row, "values": [{"userEnteredValue": {"numberValue": 2}}]},
            ]
            # extent 5 rows past first_row => 3 orphan rows beyond the 2 backed-up rows.
            (bdir / f"{key}_before_grid.json").write_text(json.dumps(
                {"tab": title, "gid": gid, "last_col": last_col, "first_row": first_row,
                 "last_row": first_row + 4, "rows": rows}, ensure_ascii=False))

    def fake_runner_c3(cmd, **kw):
        leaf = str(cmd[-1])
        if leaf.endswith("_rerank_restore.mjs"):
            # capture the emitted node source so we can assert the CLEAR plan is embedded
            try:
                src = Path(cmd[-1]).read_text()
                import re as _re
                mm = _re.search(r"const CLEAR=(\{.*?\});", src, _re.S)
                if mm:
                    c3["clear_plan"] = json.loads(mm.group(1))
            except (OSError, json.JSONDecodeError):
                c3["clear_plan"] = None
            report = {k: {"written": 2, "cleared": 3, "replies": 2} for k in TABS}
            return _FakeProc(0, json.dumps(report), "")
        return _FakeProc(0, "[]", "")

    with tempfile.TemporaryDirectory() as td:
        bdir = Path(td) / "c3"
        _write_c3_backups_with_orphans(bdir)
        restored_c3 = _auto_revert(str(bdir), runner=fake_runner_c3)
    check("(P10-C3) _auto_revert succeeds with orphan-clear enabled", restored_c3 is True)
    check("(P10-C3) restore helper received a CLEAR plan for all 3 tabs",
          c3["clear_plan"] is not None and set(c3["clear_plan"]) == set(TABS))
    # for the dashboard tab: first_row=4 -> backed 0-based [3,4], extent last_row=8 -> orphans [5,6,7]
    check("(P10-C3) CLEAR plan lists exactly the orphan rows past the backed-up extent",
          c3["clear_plan"] and c3["clear_plan"]["dashboard"]["rowIndexes"] == [5, 6, 7])
    check("(P10-C3) CLEAR plan spans the tab's full width (dashboard endCol=19 for A..S)",
          c3["clear_plan"] and c3["clear_plan"]["dashboard"]["endCol"] == 19)

    # ---- (P10-C1) mid-runbook publish failure -> run_guard auto-reverts (not just records). ----
    print("\n--- (P10-C1) mid-runbook publish failure -> auto-revert all touched cols A..S ---")
    c1 = {"published_steps": 0, "restore_calls": 0, "fullgrid_reads": 0}

    def fake_runner_c1(cmd, **kw):
        leaf = str(cmd[-1])
        if leaf.endswith("_rerank_rowcount.mjs"):
            return _FakeProc(0, json.dumps(300), "")
        if leaf.endswith("_rerank_read_fullgrid.mjs"):
            c1["fullgrid_reads"] += 1
            return _FakeProc(0, json.dumps(_selftest_fullgrid_rows(3)), "")
        if leaf.endswith("_rerank_read_grid.mjs"):
            return _FakeProc(0, json.dumps(current), "")
        if leaf.endswith("_rerank_restore.mjs"):
            c1["restore_calls"] += 1
            return _FakeProc(0, json.dumps({k: {"written": 1, "cleared": 0} for k in TABS}), "")
        return _FakeProc(0, "[]", "")

    def fake_publish_raises_midway(tag, runner=None):
        # models multi_insert_conv.js failing AFTER multi_insert_dashboard.js already reordered.
        c1["published_steps"] += 1
        raise RuntimeError("multi_insert_conv.js rc=1: boom mid-runbook (step 3)")

    os.environ["RERANK_AUTO"] = "1"
    with tempfile.TemporaryDirectory() as td:
        try:
            res_c1 = run_guard(tag="selftest", dossiers=fake_dossiers, runner=fake_runner_c1,
                               read_current=None,                    # REAL backup + revert path
                               build_order=lambda tag: pure_reorder,
                               do_publish=fake_publish_raises_midway,
                               backup_dir=Path(td) / "c1")
        finally:
            os.environ.pop("RERANK_AUTO", None)
    check("(P10-C1) mid-runbook failure -> ok=False", res_c1["ok"] is False)
    check("(P10-C1) mid-runbook failure -> wrote_live=True (a partial write DID land)",
          res_c1["wrote_live"] is True)
    check("(P10-C1) mid-runbook failure -> reverted=True (auto-revert invoked, not just recorded)",
          res_c1.get("reverted") is True)
    check("(P10-C1) mid-runbook failure -> real _auto_revert ran the restore writer",
          c1["restore_calls"] == 1)
    check("(P10-C1) mid-runbook failure -> revert_ok=True", res_c1.get("revert_ok") is True)
    check("(P10-C1) full-grid backup (all cols A..S) was taken before the publish (>=3 reads)",
          c1["fullgrid_reads"] >= 3)
    check("(P10-C1) anomaly names the failed publish step",
          any("PUBLISH-STEP-FAILED" in a for a in res_c1.get("anomalies", [])))

    # ---- (P10-B1) col-N oracle: a corrupted col N on the after-grid is CAUGHT. ----
    print("\n--- (P10-B1) col-N oracle catches a corrupted col N post-write ---")
    # dossiers WITH a `## One-line thesis` structured block so extract_why_from_dossier renders a
    # real col-N string (the fake FM-only dossiers above have empty text -> empty oracle).
    coln_text_igi = ("## One-line thesis\n\n**Verdict:** WATCH (WATCH, conviction 4/5)\n"
                     "**Best:** wide trust-franchise moat\n**Worst:** cyclical pricing\n")
    coln_text_bel = ("## One-line thesis\n\n**Verdict:** AVOID (AVOID, conviction 3/5)\n"
                     "**Best:** strong order book\n**Worst:** rich price vs IV\n")
    coln_dossiers = {
        "IGI": (Path("/x/IGI.md"), {"verdict": "WATCH", "conviction_level": "4",
                                    "iv_base": "400"}, coln_text_igi),
        "BEL": (Path("/x/BEL.md"), {"verdict": "AVOID", "conviction_level": "3",
                                    "iv_base": "235"}, coln_text_bel),
    }
    coln_oracle = build_coln_oracle({"IGI", "BEL"}, coln_dossiers)
    from extract_dashboard_why import extract_why_from_dossier as _exw
    check("(P10-B1) build_coln_oracle renders a non-empty col-N string from dossier text",
          coln_oracle.get("IGI", "").startswith("WATCH · ") and "✅ best:" in coln_oracle["IGI"])
    check("(P10-B1) col-N oracle equals the shared extractor's render (maker≠checker contract)",
          coln_oracle["IGI"] == _exw(coln_text_igi) and coln_oracle["BEL"] == _exw(coln_text_bel))
    # a CLEAN after-grid (col N == the oracle render) does NOT trip the check.
    clean_after_coln = [
        {"ticker": "IGI", "rank": 1, "why": coln_oracle["IGI"]},
        {"ticker": "BEL", "rank": 2, "why": coln_oracle["BEL"]},
    ]
    check("(P10-B1) clean after-grid col N matches oracle -> ok (no false positive)",
          assert_after_matches_coln_oracle(clean_after_coln, coln_oracle).ok is True)
    # a CORRUPTED col N (IGI carries BEL's why — the classic carry-drift symptom) is CAUGHT.
    corrupt_after_coln = [
        {"ticker": "IGI", "rank": 1, "why": coln_oracle["BEL"]},   # wrong ticker's col N
        {"ticker": "BEL", "rank": 2, "why": coln_oracle["BEL"]},
    ]
    rc_coln = assert_after_matches_coln_oracle(corrupt_after_coln, coln_oracle)
    check("(P10-B1) corrupted col N (IGI carries BEL's why) -> caught",
          (not rc_coln.ok) and any("IGI" in a and "col-N" in a for a in rc_coln.anomalies))
    # un-migrated dossier (empty col-N render) is OMITTED from the oracle -> never false-positives.
    check("(P10-B1) empty-render dossier omitted from oracle (legacy row never trips it)",
          "IGI" not in build_coln_oracle({"IGI"}, fake_dossiers))

    # end-to-end: RERANK_AUTO=1 + safe pre-write but the post-write grid corrupts col N -> revert.
    b1 = {"published": False, "restore_calls": 0}

    def fake_runner_b1(cmd, **kw):
        leaf = str(cmd[-1])
        if leaf.endswith("_rerank_rowcount.mjs"):
            return _FakeProc(0, json.dumps(300), "")
        if leaf.endswith("_rerank_read_fullgrid.mjs"):
            return _FakeProc(0, json.dumps(_selftest_fullgrid_rows(3)), "")
        if leaf.endswith("_rerank_read_grid.mjs"):
            # pre-write: clean col N; post-write: IGI's col N corrupted to BEL's.
            if b1["published"]:
                return _FakeProc(0, json.dumps([
                    {"ticker": "IGI", "rank": 1, "verdict": "WATCH", "conv": 4, "iv_base": 400,
                     "why": coln_oracle["BEL"]},                      # corrupted col N
                    {"ticker": "BEL", "rank": 2, "verdict": "AVOID", "conv": 3, "iv_base": 235,
                     "why": coln_oracle["BEL"]}]), "")
            return _FakeProc(0, json.dumps([
                {"ticker": "IGI", "rank": 1, "verdict": "WATCH", "conv": 4, "iv_base": 400,
                 "why": coln_oracle["IGI"]},
                {"ticker": "BEL", "rank": 2, "verdict": "AVOID", "conv": 3, "iv_base": 235,
                 "why": coln_oracle["BEL"]}]), "")
        if leaf.endswith("_rerank_read_tabtk.mjs"):
            # tabs are in-order (this test isolates col N); return the proposed order.
            return _FakeProc(0, json.dumps([{"rank": 1, "ticker": "IGI"},
                                            {"rank": 2, "ticker": "BEL"}]), "")
        if leaf.endswith("_rerank_restore.mjs"):
            b1["restore_calls"] += 1
            return _FakeProc(0, json.dumps({k: {"written": 1, "cleared": 0} for k in TABS}), "")
        return _FakeProc(0, "[]", "")

    coln_proposed = [{"ticker": "IGI", "rank": 1, "verdict": "WATCH", "conv": 4, "iv_base": 400},
                     {"ticker": "BEL", "rank": 2, "verdict": "AVOID", "conv": 3, "iv_base": 235}]

    def fake_publish_b1(tag, runner=None):
        b1["published"] = True

    os.environ["RERANK_AUTO"] = "1"
    with tempfile.TemporaryDirectory() as td:
        try:
            res_b1 = run_guard(tag="selftest", dossiers=coln_dossiers, runner=fake_runner_b1,
                               read_current=None, build_order=lambda tag: coln_proposed,
                               do_publish=fake_publish_b1, backup_dir=Path(td) / "b1")
        finally:
            os.environ.pop("RERANK_AUTO", None)
    check("(P10-B1) end-to-end: post-write col-N corruption -> ok=False", res_b1["ok"] is False)
    check("(P10-B1) end-to-end: post-write col-N corruption -> reverted=True",
          res_b1.get("reverted") is True)
    check("(P10-B1) end-to-end: real _auto_revert ran on the col-N corruption",
          b1["restore_calls"] == 1)
    check("(P10-B1) end-to-end: anomaly names the col-N corruption",
          any("POST-WRITE" in a and "col-N" in a for a in res_b1.get("anomalies", [])))

    # ---- (P10-E1/E2) all-3-tabs order equality + canonical order-file source guard. ----
    print("\n--- (P10-E1/E2) all-3-tabs ticker-order equality + order-file source guard ---")
    want_order = [{"rank": 1, "ticker": "IGI"}, {"rank": 2, "ticker": "BEL"},
                  {"rank": 3, "ticker": "AWL"}]
    # IN-ORDER tabs pass.
    good_tabs = {"conviction": [{"rank": 1, "ticker": "IGI"}, {"rank": 2, "ticker": "BEL"},
                                {"rank": 3, "ticker": "AWL"}],
                 "deep": [{"rank": 3, "ticker": "AWL"}, {"rank": 1, "ticker": "IGI"},
                          {"rank": 2, "ticker": "BEL"}]}   # unsorted input, rank-sorted internally
    check("(P10-E1/E2) all tabs in dashboard order -> ok",
          assert_all_tabs_order(want_order, good_tabs).ok is True)
    # A DESYNCED tab (deep re-ordered against a stale order file) is CAUGHT.
    bad_tabs = {"conviction": [{"rank": 1, "ticker": "IGI"}, {"rank": 2, "ticker": "BEL"},
                               {"rank": 3, "ticker": "AWL"}],
                "deep": [{"rank": 1, "ticker": "BEL"}, {"rank": 2, "ticker": "IGI"},
                         {"rank": 3, "ticker": "AWL"}]}    # BEL/IGI swapped vs dashboard
    rt = assert_all_tabs_order(want_order, bad_tabs)
    check("(P10-E1/E2) a desynced companion tab (stale order) -> caught",
          (not rt.ok) and any("deep" in a and "order" in a for a in rt.anomalies))
    # An empty/unreadable tab is itself an anomaly (cannot confirm it tracked the dashboard).
    check("(P10-E1/E2) empty/unreadable tab -> anomaly",
          not assert_all_tabs_order(want_order, {"conviction": [], "deep": good_tabs["deep"]}).ok)

    # end-to-end: RERANK_AUTO=1, clean dashboard/col-N, but a companion tab desynced -> revert.
    e1 = {"published": False, "restore_calls": 0}

    def fake_runner_e1(cmd, **kw):
        leaf = str(cmd[-1])
        if leaf.endswith("_rerank_rowcount.mjs"):
            return _FakeProc(0, json.dumps(300), "")
        if leaf.endswith("_rerank_read_fullgrid.mjs"):
            return _FakeProc(0, json.dumps(_selftest_fullgrid_rows(3)), "")
        if leaf.endswith("_rerank_read_grid.mjs"):
            return _FakeProc(0, json.dumps(current), "")     # dashboard clean (IGI/BEL/AWL)
        if leaf.endswith("_rerank_read_tabtk.mjs"):
            # DEEP tab desynced: return a swapped order for the deep read.
            src = Path(cmd[-1]).read_text() if Path(cmd[-1]).exists() else ""
            if "Buffett-Munger Deep Ranking" in src:
                return _FakeProc(0, json.dumps([{"rank": 1, "ticker": "BEL"},
                                                {"rank": 2, "ticker": "IGI"},
                                                {"rank": 3, "ticker": "AWL"}]), "")
            return _FakeProc(0, json.dumps([{"rank": 1, "ticker": "IGI"},
                                            {"rank": 2, "ticker": "BEL"},
                                            {"rank": 3, "ticker": "AWL"}]), "")
        if leaf.endswith("_rerank_restore.mjs"):
            e1["restore_calls"] += 1
            return _FakeProc(0, json.dumps({k: {"written": 1, "cleared": 0} for k in TABS}), "")
        return _FakeProc(0, "[]", "")

    def fake_publish_e1(tag, runner=None):
        e1["published"] = True

    os.environ["RERANK_AUTO"] = "1"
    with tempfile.TemporaryDirectory() as td:
        try:
            res_e1 = run_guard(tag="selftest", dossiers=fake_dossiers, runner=fake_runner_e1,
                               read_current=None, build_order=lambda tag: pure_reorder,
                               do_publish=fake_publish_e1, backup_dir=Path(td) / "e1")
        finally:
            os.environ.pop("RERANK_AUTO", None)
    check("(P10-E1/E2) end-to-end: desynced deep tab -> ok=False", res_e1["ok"] is False)
    check("(P10-E1/E2) end-to-end: desynced deep tab -> reverted=True",
          res_e1.get("reverted") is True)
    check("(P10-E1/E2) end-to-end: anomaly names the tab-order mismatch",
          any("deep" in a and "order" in a for a in res_e1.get("anomalies", [])))

    # SOURCE GUARD: the companion writers must read the CANONICAL order file (COMP_ORDER_FILE),
    # NOT hardcode /tmp/order31_comp.json as their PRIMARY source.
    for fname in ("multi_insert_conv.js", "multi_insert_deep.js"):
        src = (BRIDGE / fname).read_text()
        check(f"(P10-E1/E2) {fname} reads COMP_ORDER_FILE (canonical order file)",
              "COMP_ORDER_FILE" in src)
        check(f"(P10-E1/E2) {fname} does NOT hardcode-read /tmp/order31_comp.json as primary",
              'readFile("/tmp/order31_comp.json"' not in src)
    # And _live_publish must EXPORT COMP_ORDER_FILE pointing at the canonical comp_order_<tag>.json.
    _lp_src = Path(__file__).read_text()
    check("(P10-E1/E2) _live_publish exports COMP_ORDER_FILE = comp_order_<tag>.json",
          'env["COMP_ORDER_FILE"] = comp_order_file' in _lp_src
          and 'comp_order_{tag}.json' in _lp_src)


    # ---- (PW-37-a) post-write anomaly + revert FAILS -> RERANK_CORRUPT + DEGRADED markers ----
    print("\n--- (PW-37-a) revert failure -> corrupt marker + next-cycle refusal ---")
    flow_rf = {"published": False}

    def fake_runner_rf(cmd, **kw):
        leaf = str(cmd[-1])
        if leaf.endswith("_rerank_rowcount.mjs"):
            return _FakeProc(0, json.dumps(600), "")
        if leaf.endswith("_rerank_read_fullgrid.mjs"):
            return _FakeProc(0, json.dumps(_selftest_fullgrid_rows(3)), "")
        if leaf.endswith("_rerank_read_grid.mjs"):
            payload = tampered_thin if flow_rf["published"] else clean_thin
            return _FakeProc(0, json.dumps(payload), "")
        if leaf.endswith("_rerank_restore.mjs"):
            return _FakeProc(1, "", "boom: revert failed")
        return _FakeProc(0, "[]", "")

    def fake_publish_rf(tag, runner=None):
        flow_rf["published"] = True

    with tempfile.TemporaryDirectory() as td:
        tdpath = Path(td)
        corrupt_f = tdpath / "rerank_corrupt"
        degraded_f = tdpath / "DEGRADED"
        os.environ["RERANK_AUTO"] = "1"
        try:
            res_rf = run_guard(tag="selftest", dossiers=fake_dossiers,
                               runner=fake_runner_rf, read_current=None,
                               build_order=lambda tag: pure_reorder,
                               do_publish=fake_publish_rf,
                               backup_dir=tdpath / "bk",
                               rerank_corrupt_flag=corrupt_f,
                               degraded_flag=degraded_f)
            check("(PW-37-a) wrote RERANK_CORRUPT marker", corrupt_f.exists())
            check("(PW-37-a) wrote DEGRADED marker", degraded_f.exists())
            degraded_f.unlink(missing_ok=True)  # isolate the RERANK_CORRUPT gate (not DEGRADED)
            res_refuse = run_guard(tag="selftest", dossiers=fake_dossiers,
                                   read_current=lambda: current,
                                   build_order=lambda tag: pure_reorder,
                                   rerank_corrupt_flag=corrupt_f,
                                   degraded_flag=degraded_f)
        finally:
            os.environ.pop("RERANK_AUTO", None)
        check("(PW-37-a) post-write revert failure -> revert_ok=False",
              res_rf.get("revert_ok") is False)
        check("(PW-37-a) post-write revert failure -> ok=False", res_rf["ok"] is False)
        check("(PW-37-a) next cycle refuses re-rank (rerank_corrupt=True)",
              res_refuse.get("rerank_corrupt") is True)
        check("(PW-37-a) next cycle stopped_reason mentions RERANK_CORRUPT",
              "RERANK_CORRUPT" in (res_refuse.get("stopped_reason") or ""))

    # ---- (PW-37-b) truncated full-grid backup -> hard STOP (fail-closed) ----
    print("\n--- (PW-37-b) truncated backup vs thin count -> hard STOP ---")
    c37 = {"full_reads": 0}

    def fake_runner_trunc(cmd, **kw):
        leaf = str(cmd[-1])
        if leaf.endswith("_rerank_rowcount.mjs"):
            return _FakeProc(0, "600", "")
        if leaf.endswith("_rerank_read_fullgrid.mjs"):
            c37["full_reads"] += 1
            # return only ONE row while thin backup claimed 5
            rows = [{"rowIndex": 3, "values": [{"userEnteredValue": {"numberValue": 1}}]}]
            return _FakeProc(0, json.dumps(rows), "")
        return _FakeProc(0, "[]", "")

    with tempfile.TemporaryDirectory() as td:
        full_trunc = _backup_tabs_full(Path(td) / "trunc", runner=fake_runner_trunc,
                                       thin_counts={"dashboard": 5, "conviction": 2, "deep": 2})
    check("(PW-37-b) truncated full-grid vs thin_n -> empty dumps (hard STOP)",
          full_trunc == {})

    # ---- (PW-37-c) rowCount probe fail + thin near cap -> fail-closed (no fallback backup) ----
    print("\n--- (PW-37-c) rowCount fail near cap -> fail-closed ---")
    with tempfile.TemporaryDirectory() as td:
        full_near = _backup_tabs_full(Path(td) / "nearcap", runner=fake_runner_c2_norc,
                                      thin_counts={"dashboard": 590, "conviction": 10, "deep": 10})
    check("(PW-37-c) rowCount unavailable + thin near cap -> hard STOP (empty dumps)",
          full_near == {})

    # ---- (PW-37-d) build_companion_publish.py does NOT write /tmp order copies ----
    bcp = (SCRIPT_DIR / "build_companion_publish.py").read_text()
    check("(PW-37-d) build_companion_publish has no /tmp/order31_comp.json write",
          "/tmp/order31_comp.json" not in bcp)
    check("(PW-37-d) build_companion_publish has no /tmp/order_headwindow_comp.json write",
          "/tmp/order_headwindow_comp.json" not in bcp)
    check("(PW-37-d) _live_publish exports CONV_ROWS_FILE + DEEP_ROWS_FILE",
          'env["CONV_ROWS_FILE"]' in _lp_src and 'env["DEEP_ROWS_FILE"]' in _lp_src)

    # companion writers use >=600 thin read
    for fname, col in (("multi_insert_conv.js", "U600"), ("multi_insert_deep.js", "W600")):
        src = (BRIDGE / fname).read_text()
        check(f"(PW-37-d) {fname} thin read uses {col}", f":{col}" in src)

    # restore the pinned module DEGRADED_FLAG + PW-21 ledger-resolver defaults.
    globals()["DEGRADED_FLAG"] = _saved_degraded_default
    globals()["_default_ledger_emit"] = _saved_ledger_default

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
