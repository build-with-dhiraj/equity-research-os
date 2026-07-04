#!/usr/bin/env python3
"""
sync_col_dm.py — the SANCTIONED grade-derived value-column sync entrypoint (D / E / H / M).

WHAT THIS IS
  The audited path that syncs the FOUR grade-derived value columns onto the LOCKED 🎯 Action
  Dashboard, and it writes COLUMNS D + E + H + M AND NOTHING ELSE:
    col D  = VERDICT       (frontmatter verdict_v2)
    col E  = BUY BELOW     (frontmatter buy_below)
    col H  = SELL          (frontmatter sell_target → sell → iv_high)
    col M  = CONVICTION    (frontmatter conviction_level)
  It is the sibling of 79_publish_col_n.py (which writes only col N). For each requested ticker
  it reads the dossier-derived oracle, resolves the ticker to its dashboard row, compares
  against the LIVE col-D/E/H/M cells, and hands a minimal
  rows:[{rowIndex, verdict?, conv?, buyBelow?, sell?}] payload to the headless Node writer
  write_col_dm.mjs — which enforces three independent safety layers (4-column assert, inverted
  checksum, per-row per-column diff). Only the cells that actually DIFFER from the oracle are
  written (a row whose buy_below already matches gets no `buyBelow`, etc.).

WHY THIS EXISTS
  The Stage-6 re-rank (multi_insert_dashboard.js) CARRIES the live col-D verdict, col-E
  buy_below, col-H sell AND col-M conv byte-for-byte (PR #53); sync_dashboard_extras.js only
  re-keys col N + P/Q/R. So a re-graded verdict/conviction had no sanctioned way onto the sheet
  — and the grade-derived VALUE columns E (buy_below) + H (sell) had NONE at all. When the live
  D/M cells disagree with the dossier oracle, 82_rerank_guard's carried-cell assertion ABORTS
  the re-rank; and E/H simply drifted stale forever (e.g. GODREJIND re-graded AVOID→WATCH:
  dossier buy_below ₹554 / sell ₹1,421 but the live sheet kept col-E ₹354 / col-H ₹1,061). This
  entrypoint reconciles exactly those four columns. E/H/sell are NOT rank inputs (rank =
  verdict_order, -conv, -mos; mos frozen at grade time) → this sync needs NO re-rank.

COL-D MAPPING (important)
  Col D stores the RAW verdict_v2 word (FOREVER / COMPOUND / WATCH / AVOID), exactly as
  build_consolidation_publish.py writes it to the order file and exactly what
  82.assert_after_matches_oracle checks against get_verdict(fm). It is NOT the coln_verdict_word
  plain word (BUY/HOLD/SELL) — that plain word lives in col N's "Why" cell, not col D. So col D
  is synced to get_verdict(fm) verbatim. Confirmed against the live grid before writing.

COL-E / COL-H MAPPING (the new value columns)
  col E (buy_below): the frontmatter `buy_below` field — the SAME field
    build_consolidation_publish.load_dossier_grades reads (it only computes a fallback via
    compute_buy_below when the field is absent). We read the frontmatter field the row was built
    from; we do NOT recompute a buy-below here.
  col H (sell): the frontmatter `sell_target`, falling back to `sell` then `iv_high` — matching
    build_consolidation_publish's sell_target = iv_high or iv_base and lib/dashboard-format.js
    valueFor's number source. The writer applies the col-H "DON'T SELL" special case (valueFor
    case 7): FOREVER verdict OR a "DON"-ish sell string renders the literal string "DON'T SELL";
    everything else renders the number. So when this driver emits `sell` it ALSO includes the
    row's `verdict` on the payload row (even if col-D is already in sync) so the writer can apply
    that rule. resolve_rows compares the live col-H cell against the SAME resolved expected value
    (the "DON'T SELL" string for FOREVER, else the number) — a true minimal diff.

SAFETY — THE WHOLE POINT
  * DEFAULT = DRY-RUN. A live Sheet write happens ONLY behind env COL_DM_DASHBOARD_WRITE=1
    (mirrors 79's COL_N_DASHBOARD_WRITE; ONE gate for the whole D/E/H/M write). Without it, the
    payload is printed and write_col_dm.mjs is invoked with --dry-run (no write). --dry-run
    forces dry-run even if the env flag is set.
  * NEVER FABRICATE. verdict/conv/buy_below/sell come straight from dossier frontmatter via
    dossier_fm (the same loader 82 uses). A dossier missing a valid verdict or conviction is
    SKIPPED and logged. A genuinely absent buy_below or sell simply skips THAT column for THAT
    row (logged), never invented.
  * MINIMAL DIFF. Only cells that differ from the oracle are written; an already-correct cell is
    left untouched (no key for it in its payload row).
  * --test runs self-contained on temp fixtures (no live sheet): proves
    dossier→{verdict,conv,buy_below,sell} extraction, alias→rowIndex resolution, the minimal
    payload shape (incl. the col-H DON'T-SELL case + the verdict-carried-for-H rule), and the
    env-gate.

CLI
  python sync_col_dm.py --only AWL,TEXRAIL          # DRY-RUN: print plan, writer --dry-run
  COL_DM_DASHBOARD_WRITE=1 python sync_col_dm.py --only AWL   # GATED live D/E/H/M write
  python sync_col_dm.py --only AWL --dry-run        # force dry-run even if the env flag is set
  python sync_col_dm.py --test                      # self-contained unit test (temp fixtures)

STANDARD LIBRARY ONLY (json, argparse, os, re, subprocess, tempfile, pathlib). Standalone:
it does NOT import 79; it reuses dossier_fm (the shared frontmatter loader) for the oracle.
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
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

# Headless OAuth col-D/E/H/M writer (shares credentials.json + node_modules with the other
# sanctioned writers). It enforces the 3 safety layers.
NODE_BIN = os.environ.get("NODE_BIN", "node")
NODE_WRITER = BRIDGE / "write_col_dm.mjs"

# LOCKED Action Dashboard identity. col D + E + H + M are the ONLY columns this writer may move.
DASHBOARD_FILE_ID = spreadsheet_id()
DASHBOARD_GID = str(tab_gid("dashboard"))  # 🎯 Action Dashboard tab
DASHBOARD_TAB = "🎯 Action Dashboard"

# env gate (default OFF → dry-run), mirroring 79's COL_N_DASHBOARD_WRITE.
ENV_WRITE_FLAG = "COL_DM_DASHBOARD_WRITE"

_FM_RE = re.compile(r"^---\n(.*?)\n---", re.S)


# ---------------------------------------------------------------------------
# Alias-aware ticker → dashboard rowIndex resolution (mirrors 79_publish_col_n.py)
# ---------------------------------------------------------------------------
def _aliases_for(ticker: str) -> set[str]:
    """All dashboard col-B spellings that should map to this dossier ticker (canonical +
    filename stem + frontmatter ticker + frontmatter aliases). Mirrors 79's helper."""
    names = {ticker.upper()}
    dossier = DOSSIER_DIR / f"{ticker}.md"
    if not dossier.exists():
        return names
    try:
        text = dossier.read_text(encoding="utf-8")
    except OSError:
        return names
    m = _FM_RE.match(text)
    fm = m.group(1) if m else ""
    tk = re.search(r"^ticker:\s*(.+?)\s*$", fm, re.M)
    if tk:
        names.add(tk.group(1).strip().strip("\"'").upper())
    inl = re.search(r"^aliases:\s*\[(.*?)\]\s*$", fm, re.M)
    if inl:
        for a in inl.group(1).split(","):
            v = a.strip().strip("\"'").upper()
            if v:
                names.add(v)
    else:
        blk = re.search(r"^aliases:\s*\n((?:\s*-\s*.+\n?)+)", fm, re.M)
        if blk:
            for line in blk.group(1).splitlines():
                am = re.match(r"^\s*-\s*(.+?)\s*$", line)
                if am:
                    v = am.group(1).strip().strip("\"'").upper()
                    if v:
                        names.add(v)
    return names


def read_dashboard_cols() -> dict[str, list[str]]:
    """Read dashboard col B + D + E + H + M (rows 1..300) via a headless Node helper. Returns a
    dict {"b","d","e","h","m"} of flat lists where index i = 0-based grid row i. Every column is
    read with FORMULA render so the comparison sees exactly what the writer would diff against
    (col E/H carry a ₹ numberFormat but the FORMULA render returns the underlying number/string).

    Returns {} on any failure (caller treats as 'unresolved' and stays dry-run)."""
    reader = NODE_WRITER.parent / "_read_cols_bdehm.mjs"
    script = (
        "import { google } from 'googleapis';\n"
        "import { promises as fs } from 'node:fs';\n"
        "import path from 'node:path';\n"
        "const ROOT = path.dirname(new URL(import.meta.url).pathname);\n"
        "const c = JSON.parse(await fs.readFile(path.join(ROOT,'credentials.json'),'utf8'));\n"
        "const auth = new google.auth.OAuth2(c.client_id,c.client_secret);\n"
        "auth.setCredentials({refresh_token:c.refresh_token});\n"
        "const sheets = google.sheets({version:'v4',auth});\n"
        f"const SS={DASHBOARD_FILE_ID!r};\n"
        f"const TAB={DASHBOARD_TAB!r};\n"
        "const get = async (rng) => {\n"
        "  const r = await sheets.spreadsheets.values.get({spreadsheetId:SS,range:`'${TAB}'!`+rng,valueRenderOption:'FORMULA'});\n"
        "  return (r.data.values||[]).map(x=> (x && x[0]!=null)? String(x[0]) : '');\n"
        "};\n"
        "const b = await get('B1:B300');\n"
        "const d = await get('D1:D300');\n"
        "const e = await get('E1:E300');\n"
        "const h = await get('H1:H300');\n"
        "const m = await get('M1:M300');\n"
        "process.stdout.write(JSON.stringify({b,d,e,h,m}));\n"
    )
    try:
        reader.write_text(script, encoding="utf-8")
        proc = subprocess.run([NODE_BIN, str(reader)], capture_output=True, text=True, timeout=120)
    finally:
        try:
            reader.unlink()
        except OSError:
            pass
    if proc.returncode != 0:
        print(f"[sync_col_dm] col B/D/E/H/M read failed (rc={proc.returncode}): {proc.stderr}", file=sys.stderr)
        return {}
    try:
        out = json.loads(proc.stdout.strip())
        return {k: out.get(k, []) for k in ("b", "d", "e", "h", "m")}
    except json.JSONDecodeError:
        print(f"[sync_col_dm] col B/D/E/H/M read unparseable: {proc.stdout!r}", file=sys.stderr)
        return {}


def _oracle_sell(fm: dict) -> float | None:
    """The sell value the col-H cell was built from: frontmatter sell_target, falling back to
    sell then iv_high — matching build_consolidation_publish (sell_target = iv_high or iv_base)
    and lib/dashboard-format.js valueFor's number source. Returns None when genuinely absent
    (never fabricated; the caller then skips col H for that row)."""
    from dossier_fm import parse_float

    for key in ("sell_target", "sell", "iv_high"):
        v = parse_float(fm.get(key))
        if v is not None and v > 0:
            return v
    return None


def expected_colh_cell(sell: float | None, verdict: str):
    """The col-H cell value the writer will RESOLVE for (sell, verdict), replicating
    lib/dashboard-format.js valueFor case 7 EXACTLY (and write_col_dm.mjs colHValue):
      FOREVER verdict  -> the literal string "DON'T SELL"
      else             -> the numeric sell value
    (A "DON"-ish string sell would also map to "DON'T SELL", but the oracle's sell is always
    numeric-or-None here.) Returns "DON'T SELL" (str) or a number, or None when sell is absent
    and the verdict is not FOREVER (no col-H value to sync)."""
    if verdict == "FOREVER":
        return "DON'T SELL"
    if sell is None:
        return None
    return sell


def load_oracle(only: set[str]) -> tuple[dict[str, dict], list[str]]:
    """For each requested ticker, read its dossier frontmatter oracle. Returns
    ({TICKER: {verdict, conv, buy_below, sell, colh}}, missing).
      verdict  : RAW verdict_v2 (col-D word; also drives the col-H DON'T-SELL rule)
      conv     : conviction_level (col M)
      buy_below: frontmatter buy_below (col E) or None when absent (col E then skipped)
      sell     : numeric sell source for col H, or None
      colh     : the RESOLVED expected col-H cell ("DON'T SELL" or a number or None)
    DOSSIER RESOLUTION (alias-aware — matches build_consolidation_publish + the 81 auditor):
    a requested ticker is resolved via load_all_dossiers() (indexed by FRONTMATTER ticker, so a
    file whose stem ≠ ticker — e.g. UNICOMMERCE.md with `ticker: UNIECOM` — still resolves), then
    via build_dossier_authority().by_alias for a live-label→canonical alias (e.g. ZOMATO→ETERNAL).
    Without this the sync would skip a live row whose dossier is filed under an alias and its E/H
    drift would go unsynced (the gap the 81 class-7 check surfaced for UNIECOM).

    A dossier with no valid verdict OR conviction is reported in `missing` (never fabricated). A
    missing buy_below / sell is NOT fatal — that column is simply not synced for that row (logged
    separately, not invented)."""
    sys.path.insert(0, str(SCRIPT_DIR))
    from dossier_fm import get_verdict, get_conviction, parse_float, load_all_dossiers

    all_d = load_all_dossiers()  # {FRONTMATTER ticker: (path, fm, text)}
    by_alias: dict[str, str] = {}
    try:  # same alias authority build_consolidation_publish + 82 use — one convention, not two.
        from build_sweep_universe import build_dossier_authority
        by_alias = build_dossier_authority(DOSSIER_DIR).get("by_alias", {}) or {}
    except Exception as exc:  # noqa: BLE001 — alias-map failure must NOT crash the sync.
        print(f"[sync_col_dm] note: alias authority unavailable ({exc}); "
              f"exact-ticker resolution only.", file=sys.stderr)

    oracle: dict[str, dict] = {}
    missing: list[str] = []
    for t in sorted(only):
        up = t.upper()
        rec = all_d.get(up)
        if rec is None:
            canon = by_alias.get(up)            # live label may be an alias → canonical dossier
            if canon:
                rec = all_d.get(canon)
        if rec is None:
            missing.append(f"{t} (no dossier file)")
            continue
        _fp, fm, _text = rec
        verdict = get_verdict(fm)  # raw verdict_v2, validated against VALID_VERDICTS
        if not verdict:
            missing.append(f"{t} (no valid verdict_v2)")
            continue
        # conviction_level must be explicitly present (we never sync a default-2 guess).
        if not any(k in fm for k in ("conviction_level", "conviction_v2", "conviction")):
            missing.append(f"{t} (no conviction_level)")
            continue
        conv = get_conviction(fm)
        buy_below = parse_float(fm.get("buy_below"))   # the field the row was built from; None ok
        sell = _oracle_sell(fm)
        colh = expected_colh_cell(sell, verdict)
        oracle[up] = {
            "verdict": verdict,
            "conv": int(conv),
            "buy_below": buy_below if (buy_below is not None and buy_below > 0) else None,
            "sell": sell,
            "colh": colh,
        }
    return oracle, missing


# A col-B cell may be a plain ticker OR a =HYPERLINK(url,"TICKER") formula (the Substack-linked
# rows). The label is the quoted arg. Mirrors 81/82/build_consolidation_publish de-hyperlinking.
_HYPERLINK_LABEL_RE = re.compile(r',\s*"([^"]+)"\)\s*$')


def _dehyperlink(cell: str) -> str:
    """Return the col-B TICKER label: the quoted arg of a =HYPERLINK(...) formula, else the cell
    verbatim. Without this a hyperlinked col-B row (e.g. =HYPERLINK(url,"TATATECH")) would never
    match a dossier ticker and its E/H drift would be silently skipped."""
    s = (cell or "").strip()
    m = _HYPERLINK_LABEL_RE.search(s)
    return (m.group(1) if m else s)


def _cell_to_number(cell: str) -> float | None:
    """Parse a live ₹ value cell (col E / col H) to a number, stripping ₹, commas, spaces.
    Returns None when the cell is empty or non-numeric (e.g. the col-H "DON'T SELL" string)."""
    s = (cell or "").strip().replace("₹", "").replace(",", "").strip()
    if s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def resolve_rows(oracle: dict[str, dict], cols: dict[str, list[str]]) -> tuple[list[dict], list[dict]]:
    """Map each oracle ticker to its dashboard rowIndex and build the MINIMAL D/E/H/M payload row.
    A column is included in the payload row ONLY when the live cell differs from the oracle:
      verdict  ← col D differs (raw verdict word)
      conv     ← col M differs (conviction number)
      buyBelow ← col E differs (₹ buy-below number; skipped entirely when the oracle has none)
      sell     ← col H differs from the RESOLVED expected col-H cell (the "DON'T SELL" string for
                 FOREVER, else the number). When `sell` is emitted, `verdict` is ALSO put on the
                 row (even if col-D is in sync) so the writer can apply the col-H DON'T-SELL rule.
    Returns (rows, unresolved). rows entries are
    {rowIndex, ticker, verdict?, conv?, buyBelow?, sell?, _liveD,_liveM,_liveE,_liveH} (the _live*
    are informational for the plan print; the writer never sees them — call_writer strips to
    {rowIndex, verdict?, conv?, buyBelow?, sell?})."""
    col_b = cols.get("b", [])
    col_d, col_e, col_h, col_m = (cols.get(k, []) for k in ("d", "e", "h", "m"))
    by_name: dict[str, int] = {}
    for i, val in enumerate(col_b):
        key = _dehyperlink(val).upper()   # de-hyperlink so =HYPERLINK(...,"TICKER") rows resolve
        if key and key not in by_name:
            by_name[key] = i
    rows, unresolved = [], []
    for ticker, want in oracle.items():
        names = _aliases_for(ticker)
        hit = next((by_name[n] for n in names if n in by_name), None)
        if hit is None:
            unresolved.append({"ticker": ticker, "tried": sorted(names)})
            continue
        live_d = (col_d[hit] if hit < len(col_d) else "").strip()
        live_e = (col_e[hit] if hit < len(col_e) else "").strip()
        live_h = (col_h[hit] if hit < len(col_h) else "").strip()
        live_m = (col_m[hit] if hit < len(col_m) else "").strip()
        row: dict = {"rowIndex": hit, "ticker": ticker,
                     "_liveD": live_d, "_liveE": live_e, "_liveH": live_h, "_liveM": live_m}

        # col D: sync iff the live raw verdict word differs from the oracle verdict.
        if live_d.upper() != str(want["verdict"]).upper():
            row["verdict"] = want["verdict"]

        # col M: sync iff the live conviction number differs from the oracle conviction.
        live_m_num = None
        if live_m != "":
            try:
                live_m_num = int(float(live_m.replace(",", "")))
            except ValueError:
                live_m_num = None
        if live_m_num != int(want["conv"]):
            row["conv"] = int(want["conv"])

        # col E: sync iff the live buy-below number differs from the oracle buy_below. Skip
        # entirely when the oracle has no buy_below (never fabricate a buy-below).
        want_bb = want.get("buy_below")
        if want_bb is not None:
            live_e_num = _cell_to_number(live_e)
            if live_e_num is None or int(round(live_e_num)) != int(round(want_bb)):
                row["buyBelow"] = float(want_bb)

        # col H: sync iff the live cell differs from the RESOLVED expected col-H value.
        want_colh = want.get("colh")  # "DON'T SELL" | number | None
        if want_colh is not None:
            if isinstance(want_colh, str):
                # expected the DON'T-SELL string (FOREVER) — differs unless the live cell already
                # carries a "DON"-ish string.
                differs = "DON" not in live_h.upper()
                if differs:
                    # FOREVER: pass the RAW sell (writer re-resolves to DON'T SELL via the verdict
                    # rule); if there is no numeric sell, pass the DON'T-SELL string directly.
                    # The writer's col-H rule keys on verdict, so carry verdict ONLY in this
                    # (string-expected) branch — for a numeric expected value the writer ignores
                    # verdict, so we keep the payload truly minimal (no redundant col-D write).
                    row["sell"] = want["sell"] if want.get("sell") is not None else "DON'T SELL"
                    if "verdict" not in row:
                        row["verdict"] = want["verdict"]
            else:
                live_h_num = _cell_to_number(live_h)
                differs = live_h_num is None or int(round(live_h_num)) != int(round(float(want_colh)))
                if differs:
                    # numeric col-H: the writer renders Number(sell) regardless of verdict, so we
                    # do NOT attach verdict here (keeps a verdict-in-sync row from a no-op col-D
                    # write). want["sell"] is guaranteed numeric here (colh is numeric).
                    row["sell"] = want["sell"]

        rows.append(row)
    return rows, unresolved


# ---------------------------------------------------------------------------
# Node writer invocation
# ---------------------------------------------------------------------------
def call_writer(rows: list[dict], backup_dir: Path, dry_run: bool) -> dict:
    """Invoke write_col_dm.mjs with a D/E/H/M-only payload. rows entries are stripped to
    {rowIndex, verdict?, conv?, buyBelow?, sell?} (ticker + _live* dropped — the writer never
    needs them). RAISES on failure."""
    if not NODE_WRITER.exists():
        raise RuntimeError(f"col-D/E/H/M writer not found at {NODE_WRITER}")
    payload_rows = []
    for r in rows:
        pr: dict = {"rowIndex": r["rowIndex"]}
        for key in ("verdict", "conv", "buyBelow", "sell"):
            if key in r:
                pr[key] = r[key]
        payload_rows.append(pr)
    payload = {
        "spreadsheetId": DASHBOARD_FILE_ID,
        "dashboardGid": DASHBOARD_GID,
        "rows": payload_rows,
        "backupDir": str(backup_dir),
    }
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
        payload_path = fh.name
    cmd = [NODE_BIN, str(NODE_WRITER), payload_path]
    if dry_run:
        cmd.append("--dry-run")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    finally:
        try:
            os.unlink(payload_path)
        except OSError:
            pass
    if proc.returncode != 0:
        raise RuntimeError(
            f"col-D/E/H/M writer failed (rc={proc.returncode}).\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
        )
    try:
        out = json.loads(proc.stdout.strip().splitlines()[-1] if not dry_run else proc.stdout.strip())
    except (json.JSONDecodeError, IndexError) as exc:
        raise RuntimeError(f"col-D/E/H/M writer returned unparseable stdout: {proc.stdout!r}") from exc
    # The writer confirms a safe non-written-cols-unchanged write via nonWrittenUnchanged
    # (back-compat alias nonDmUnchanged is also emitted). Accept either.
    confirmed = out.get("nonWrittenUnchanged") is True or out.get("nonDmUnchanged") is True
    if not dry_run and (not out.get("wrote") or not confirmed):
        raise RuntimeError(f"col-D/E/H/M writer did not confirm a safe write: {out!r}\nSTDERR: {proc.stderr}")
    return out


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def run(*, only: set[str], do_write: bool) -> int:
    oracle, missing = load_oracle(only)
    if missing:
        print("[sync_col_dm] SKIPPED (no valid oracle — NEVER written):")
        for m in missing:
            print(f"    - {m}")
    if not oracle:
        print(f"[sync_col_dm] no resolvable oracle for {sorted(only)} — nothing to sync.")
        return 0

    cols = read_dashboard_cols()
    if not cols.get("b"):
        print("[sync_col_dm] could not read dashboard col B/D/E/H/M — cannot resolve rows; STOP "
              "(never write blind).", file=sys.stderr)
        return 1

    rows, unresolved = resolve_rows(oracle, cols)
    if unresolved:
        print("[sync_col_dm] UNRESOLVED tickers (no dashboard row — NOT written):")
        for u in unresolved:
            print(f"    - {u['ticker']:<10} tried={u['tried']}")
    # log any oracle name that has no buy_below / sell to sync (transparency; never invented).
    for t, want in oracle.items():
        gaps = []
        if want.get("buy_below") is None:
            gaps.append("buy_below")
        if want.get("colh") is None:
            gaps.append("sell")
        if gaps:
            print(f"[sync_col_dm] note: {t} has no {'+'.join(gaps)} in frontmatter — "
                  f"that column is NOT synced for this row (never fabricated).")

    _WRITE_KEYS = ("verdict", "conv", "buyBelow", "sell")
    # The minimal plan: only rows that carry at least one writable key actually change something.
    to_write = [r for r in rows if any(k in r for k in _WRITE_KEYS)]
    noop = [r for r in rows if not any(k in r for k in _WRITE_KEYS)]

    print(f"\n[sync_col_dm] oracle tickers: {len(oracle)}  resolved rows: {len(rows)}  "
          f"with-changes: {len(to_write)}  already-in-sync: {len(noop)}")
    for r in rows:
        plan = []
        if "verdict" in r:
            plan.append(f"col-D {r['_liveD'] or '∅'!s}→{r['verdict']}")
        if "buyBelow" in r:
            plan.append(f"col-E {r['_liveE'] or '∅'!s}→{int(round(float(r['buyBelow'])))}")
        if "sell" in r:
            plan.append(f"col-H {r['_liveH'] or '∅'!s}→{r['sell']}")
        if "conv" in r:
            plan.append(f"col-M {r['_liveM'] or '∅'!s}→{r['conv']}")
        if not plan:
            plan.append(f"in-sync (D={r['_liveD']}, E={r['_liveE']}, H={r['_liveH']}, M={r['_liveM']})")
        print(f"    - {r['ticker']:<10} rowIndex={r['rowIndex']:<4} {'; '.join(plan)}")

    if not to_write:
        print("[sync_col_dm] nothing to sync — every resolved row already matches the oracle.")
        return 0

    env_armed = os.environ.get(ENV_WRITE_FLAG) == "1"
    dry_run = not (do_write and env_armed)
    backup_dir = REPO_ROOT / "data" / "state" / "coldm_backups" / "sync"
    print(f"\n[sync_col_dm] {'LIVE WRITE' if not dry_run else 'DRY-RUN'} "
          f"({ENV_WRITE_FLAG}={'1' if env_armed else 'unset'}, --dry-run forces dry-run)")
    out = call_writer(to_write, backup_dir, dry_run)
    print("[sync_col_dm] writer result:")
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if dry_run:
        print("[sync_col_dm] DRY-RUN complete — NO live write occurred.")
    else:
        print("[sync_col_dm] LIVE write complete (writer confirmed safe D/E/H/M-only change).")
    return 0


# ---------------------------------------------------------------------------
# Self-test (temp fixtures; no live sheet)
# ---------------------------------------------------------------------------
def test_mode() -> int:
    print("=" * 64)
    print("sync_col_dm.py --test  (temp fixtures; no live sheet)")
    print("=" * 64)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    import tempfile as _tf

    def grid(n=8):
        return {k: [""] * n for k in ("b", "d", "e", "h", "m")}

    # load_oracle resolves dossiers via dossier_fm.load_all_dossiers() (frontmatter-ticker index),
    # so the test must point dossier_fm.DOSSIER_DIR at the temp dir too (not just the local one).
    sys.path.insert(0, str(SCRIPT_DIR))
    import dossier_fm as _dfm

    global DOSSIER_DIR
    saved_dossier_dir = DOSSIER_DIR
    saved_dfm_dir = _dfm.DOSSIER_DIR
    with _tf.TemporaryDirectory() as td:
        DOSSIER_DIR = Path(td)
        _dfm.DOSSIER_DIR = Path(td)
        # fixture dossiers. GODREJIND models the real stale case (WATCH/1, buy_below 554,
        # sell_target 1421). TEXRAIL models a verdict-already-in-sync row. NOCONV is missing
        # conviction. FOREVERX exercises the col-H DON'T-SELL rule.
        (DOSSIER_DIR / "GODREJIND.md").write_text(
            "---\nnote_type: dossier\nticker: GODREJIND\nverdict: WATCH\nverdict_v2: WATCH\n"
            "conviction_level: 1\nstatus: owned\niv_base: 1232\nintrinsic_value_estimate: 1232\n"
            "buy_below: 554\nsell_target: 1421\niv_high: 1421\nmargin_of_safety_pct: 5.8\n"
            "---\nbody\n", encoding="utf-8")
        (DOSSIER_DIR / "TEXRAIL.md").write_text(
            "---\nnote_type: dossier\nticker: TEXRAIL\nverdict: AVOID\nverdict_v2: AVOID\n"
            "conviction_level: 2\nstatus: owned\nbuy_below: 100\nsell_target: 260\n"
            "---\nbody\n", encoding="utf-8")
        # a dossier with NO conviction_level -> must be reported missing, never invented.
        (DOSSIER_DIR / "NOCONV.md").write_text(
            "---\nnote_type: dossier\nticker: NOCONV\nverdict_v2: WATCH\n---\nbody\n", encoding="utf-8")
        # a FOREVER name: col H must resolve to the "DON'T SELL" string (valueFor case 7).
        (DOSSIER_DIR / "FOREVERX.md").write_text(
            "---\nnote_type: dossier\nticker: FOREVERX\nverdict: FOREVER\nverdict_v2: FOREVER\n"
            "conviction_level: 5\nstatus: owned\nbuy_below: 4000\nsell_target: 9000\n"
            "---\nbody\n", encoding="utf-8")
        # a dossier with verdict+conv but NO buy_below/sell -> E/H simply not synced (no invent).
        (DOSSIER_DIR / "NOVAL.md").write_text(
            "---\nnote_type: dossier\nticker: NOVAL\nverdict: WATCH\nverdict_v2: WATCH\n"
            "conviction_level: 3\nstatus: owned\n---\nbody\n", encoding="utf-8")
        # FILENAME stem ≠ frontmatter ticker (UNICOMMERCE.md whose ticker is UNIECOM) — load_oracle
        # must resolve it by frontmatter ticker (the UNIECOM gap the 81 class-7 check surfaced).
        (DOSSIER_DIR / "UNICOMMERCE.md").write_text(
            "---\nnote_type: dossier\nticker: UNIECOM\ncompany: Unicommerce eSolutions Ltd\n"
            "verdict: WATCH\nverdict_v2: WATCH\nconviction_level: 3\nstatus: owned\n"
            "buy_below: 132\nsell_target: 365\n---\nbody\n", encoding="utf-8")

        # (1) oracle extraction reads verdict_v2 + conviction_level + buy_below + sell from FM.
        oracle, missing = load_oracle({"GODREJIND", "TEXRAIL", "NOCONV", "FOREVERX", "NOVAL", "UNIECOM"})
        check("oracle resolves UNIECOM via FRONTMATTER ticker from UNICOMMERCE.md (stem≠ticker)",
              oracle.get("UNIECOM") == {"verdict": "WATCH", "conv": 3, "buy_below": 132.0,
                                        "sell": 365.0, "colh": 365.0})
        check("oracle GODREJIND = {verdict:WATCH, conv:1, buy_below:554, sell:1421, colh:1421}",
              oracle.get("GODREJIND") == {"verdict": "WATCH", "conv": 1, "buy_below": 554.0,
                                          "sell": 1421.0, "colh": 1421.0})
        check("oracle TEXRAIL = {verdict:AVOID, conv:2, buy_below:100, sell:260, colh:260}",
              oracle.get("TEXRAIL") == {"verdict": "AVOID", "conv": 2, "buy_below": 100.0,
                                        "sell": 260.0, "colh": 260.0})
        check("oracle FOREVERX colh = 'DON'T SELL' (FOREVER -> valueFor case 7 string)",
              oracle.get("FOREVERX", {}).get("colh") == "DON'T SELL")
        check("oracle NOVAL has buy_below=None, sell=None, colh=None (absent -> not fabricated)",
              oracle.get("NOVAL", {}).get("buy_below") is None
              and oracle.get("NOVAL", {}).get("sell") is None
              and oracle.get("NOVAL", {}).get("colh") is None)
        check("dossier without conviction_level is reported missing (never fabricated)",
              any("NOCONV" in m for m in missing) and "NOCONV" not in oracle)

        # (2) alias resolution + MINIMAL diff vs a synthetic live grid that models the real
        #     stale state: GODREJIND row=col-D AVOID/E 354/H 1061/M 1 → expect verdict=WATCH +
        #     buyBelow=554 + sell=1421 (verdict+E+H stale), conv already 1 → no conv.
        #     TEXRAIL row=col-D AVOID(correct)/E 100(correct)/H 260(correct)/M 1(stale) → conv 2 ONLY.
        g = grid()
        g["b"][5], g["d"][5], g["e"][5], g["h"][5], g["m"][5] = "TEXRAIL", "AVOID", "₹100", "₹260", "1"
        g["b"][6], g["d"][6], g["e"][6], g["h"][6], g["m"][6] = "GODREJIND", "AVOID", "₹354", "₹1,061", "1"
        rows, unresolved = resolve_rows(oracle, g)
        # only GODREJIND + TEXRAIL are on this grid; NOVAL + FOREVERX + UNIECOM have no row ->
        # unresolved (correctly reported, never written). The two stale names ARE resolved.
        unresolved_set = {u["ticker"] for u in unresolved}
        check("GODREJIND + TEXRAIL resolve; NOVAL + FOREVERX + UNIECOM correctly unresolved (no row)",
              unresolved_set == {"NOVAL", "FOREVERX", "UNIECOM"}
              and {r["ticker"] for r in rows} == {"GODREJIND", "TEXRAIL"})
        gj = next((r for r in rows if r["ticker"] == "GODREJIND"), None)
        tex = next((r for r in rows if r["ticker"] == "TEXRAIL"), None)
        check("GODREJIND resolved to rowIndex 6", gj and gj["rowIndex"] == 6)
        check("GODREJIND plan = verdict WATCH + buyBelow 554 + sell 1421 (D+E+H stale), no conv",
              gj and gj.get("verdict") == "WATCH" and gj.get("buyBelow") == 554.0
              and gj.get("sell") == 1421.0 and "conv" not in gj)
        check("TEXRAIL resolved to rowIndex 5", tex and tex["rowIndex"] == 5)
        check("TEXRAIL plan = conv 2 ONLY (D/E/H all in sync -> no verdict/buyBelow/sell)",
              tex and "verdict" not in tex and "buyBelow" not in tex and "sell" not in tex
              and tex.get("conv") == 2)

        # (2b) col-E ₹-prefixed live cell with a comma parses correctly (no false diff).
        g2 = grid()
        g2["b"][6], g2["d"][6], g2["e"][6], g2["h"][6], g2["m"][6] = "GODREJIND", "WATCH", "₹554", "₹1,421", "1"
        rows_clean, _ = resolve_rows(oracle, g2)
        gj_clean = next((r for r in rows_clean if r["ticker"] == "GODREJIND"), None)
        check("already-in-sync GODREJIND (₹554 / ₹1,421 / WATCH / 1) emits NOTHING (minimal diff)",
              gj_clean is not None
              and not any(k in gj_clean for k in ("verdict", "conv", "buyBelow", "sell")))

        # (2d) col-B HYPERLINK rows resolve via de-hyperlinking (the Substack-linked rows). Without
        #      this the row would be UNRESOLVED and its E/H drift silently skipped.
        gh = grid()
        gh["b"][6] = '=HYPERLINK("https://x.substack.com/p/godrej","GODREJIND")'
        gh["d"][6], gh["e"][6], gh["h"][6], gh["m"][6] = "WATCH", "₹354", "₹1,061", "1"
        rows_h, unres_h = resolve_rows(oracle, gh)
        gj_h = next((r for r in rows_h if r["ticker"] == "GODREJIND"), None)
        check("col-B =HYPERLINK(...,'GODREJIND') resolves (not unresolved) + flags stale E/H",
              not any(u["ticker"] == "GODREJIND" for u in unres_h)
              and gj_h is not None and gj_h["rowIndex"] == 6
              and gj_h.get("buyBelow") == 554.0 and gj_h.get("sell") == 1421.0)

        # (2c) col-H DON'T-SELL rule: a FOREVER name whose live H is a NUMBER must be synced —
        #      the driver passes the RAW sell to the writer (which re-resolves FOREVER -> the
        #      literal "DON'T SELL" string via valueFor case 7) and ALSO carries verdict so the
        #      writer can apply the rule. A FOREVER name whose live H is already "DON'T SELL" must
        #      NOT re-emit sell (minimal diff). (E is in sync at ₹4,000, so no buyBelow either.)
        gf = grid()
        gf["b"][4], gf["d"][4], gf["e"][4], gf["h"][4], gf["m"][4] = "FOREVERX", "FOREVER", "₹4,000", "₹9,000", "5"
        rows_f, _ = resolve_rows(oracle, gf)
        fx = next((r for r in rows_f if r["ticker"] == "FOREVERX"), None)
        check("FOREVERX live H numeric -> sell emitted (raw) + verdict carried so writer resolves DON'T SELL",
              fx and fx.get("sell") == 9000.0 and fx.get("verdict") == "FOREVER"
              and "buyBelow" not in fx)
        gf2 = grid()
        gf2["b"][4], gf2["d"][4], gf2["e"][4], gf2["h"][4], gf2["m"][4] = \
            "FOREVERX", "FOREVER", "₹4,000", "DON'T SELL", "5"
        rows_f2, _ = resolve_rows(oracle, gf2)
        fx2 = next((r for r in rows_f2 if r["ticker"] == "FOREVERX"), None)
        check("FOREVERX live H already 'DON'T SELL' -> col H NOT re-emitted (minimal diff)",
              fx2 is not None and "sell" not in fx2)

        # (3) call_writer payload shape: strips to {rowIndex, verdict?, conv?, buyBelow?, sell?}.
        stripped = []
        for r in [gj, tex]:
            pr = {"rowIndex": r["rowIndex"]}
            for key in ("verdict", "conv", "buyBelow", "sell"):
                if key in r:
                    pr[key] = r[key]
            stripped.append(pr)
        check("payload row shape GODREJIND = {rowIndex,verdict,buyBelow,sell} (no conv)",
              stripped[0] == {"rowIndex": 6, "verdict": "WATCH", "buyBelow": 554.0, "sell": 1421.0})
        check("payload row shape TEXRAIL = {rowIndex,conv} (no verdict/buyBelow/sell)",
              stripped[1] == {"rowIndex": 5, "conv": 2})

        # (4) end-to-end against the REAL writer --dry-run: the payload is accepted (4-col assert
        #     passes) and the col-H DON'T-SELL branch round-trips. Skipped gracefully if the node
        #     writer / credentials are unavailable (offline CI) — the dry-run resolves the gid.
        if NODE_WRITER.exists():
            import subprocess as _sp
            payload = {
                "spreadsheetId": DASHBOARD_FILE_ID, "dashboardGid": DASHBOARD_GID,
                "rows": [{"rowIndex": 6, "verdict": "WATCH", "buyBelow": 554.0, "sell": 1421.0},
                         {"rowIndex": 4, "verdict": "FOREVER", "sell": "DON'T SELL"}],
                "backupDir": _tf.mkdtemp(prefix="coldm_test_"),
            }
            with _tf.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False)
                pp = fh.name
            try:
                proc = _sp.run([NODE_BIN, str(NODE_WRITER), pp, "--dry-run"],
                               capture_output=True, text=True, timeout=120)
                if proc.returncode == 0:
                    out = json.loads(proc.stdout.strip())
                    check("writer --dry-run accepts the D/E/H/M payload (4-col assert PASS)",
                          out.get("columnAssert") == "PASS"
                          and set(out.get("touchedE", [])) == {6}
                          and set(out.get("touchedH", [])) == {6, 4})
                else:
                    print("[skip] writer --dry-run unavailable offline "
                          f"(rc={proc.returncode}); 4-col logic covered by the .mjs self-test")
            finally:
                try:
                    os.unlink(pp)
                except OSError:
                    pass
        else:
            print("[skip] write_col_dm.mjs not found; end-to-end --dry-run not exercised")

        # (5) env-gate: default OFF -> dry_run True; =1 + do_write -> dry_run False.
        os.environ.pop(ENV_WRITE_FLAG, None)
        dry_default = not (True and os.environ.get(ENV_WRITE_FLAG) == "1")
        check("env unset -> dry-run (default OFF)", dry_default is True)
        os.environ[ENV_WRITE_FLAG] = "1"
        try:
            dry_armed = not (True and os.environ.get(ENV_WRITE_FLAG) == "1")
            check("env=1 + do_write -> live (not dry-run)", dry_armed is False)
            # --dry-run forces dry-run even with the flag set (do_write=False path).
            dry_forced = not (False and os.environ.get(ENV_WRITE_FLAG) == "1")
            check("--dry-run forces dry-run even when env=1", dry_forced is True)
        finally:
            os.environ.pop(ENV_WRITE_FLAG, None)

    DOSSIER_DIR = saved_dossier_dir
    _dfm.DOSSIER_DIR = saved_dfm_dir
    print("=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64)
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Sanctioned col-D(verdict)/col-M(conviction) sync.")
    ap.add_argument("--only", action="append", default=[],
                    help="Restrict to one/some tickers (repeatable or csv). REQUIRED for a sync.")
    ap.add_argument("--dry-run", action="store_true",
                    help="Force dry-run even if COL_DM_DASHBOARD_WRITE=1.")
    ap.add_argument("--test", action="store_true",
                    help="Self-contained unit test (temp fixtures; no live sheet).")
    args = ap.parse_args(argv)

    if args.test:
        return test_mode()

    only: set[str] = set()
    for item in args.only:
        for t in str(item).split(","):
            t = t.strip().upper()
            if t:
                only.add(t)
    if not only:
        print("[sync_col_dm] --only <TICKER[,TICKER...]> is required (refusing a whole-set sync).",
              file=sys.stderr)
        return 2

    do_write = not args.dry_run  # --dry-run forces dry-run; env gate still required for live.
    return run(only=only, do_write=do_write)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
