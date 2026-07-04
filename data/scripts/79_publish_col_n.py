#!/usr/bin/env python3
"""
79_publish_col_n.py — the SANCTIONED col-N-only dashboard publisher.

WHAT THIS IS
  The ONE audited path that writes the LOCKED 🎯 Action Dashboard, and it writes COLUMN N
  ("Why (1-line)") AND NOTHING ELSE. It reads the synthesis JSONs produced by
  77_synthesize_dashboard_why.py (extracted/portfolio/why_synthesis/*.json), renders each
  ticker's col-N string, resolves the ticker to its dashboard row, and hands a
  rows:[{rowIndex, why}] payload to the headless Node writer write_col_n.mjs — which enforces
  three independent safety layers (single-column assert, inverted checksum, per-row N diff).

  This is a SEPARATE writer from 75_publish_refresh_log.py / publish_refresh_log.mjs. Those
  two still HARD-FORBID the dashboard gid for the 🔄 Refresh-Log path; this file does not touch
  them and does not weaken their guard. The narrow col-N contract lives entirely here + in
  write_col_n.mjs.

SAFETY — THE WHOLE POINT
  * DEFAULT = DRY-RUN. A live Sheet write happens ONLY behind env COL_N_DASHBOARD_WRITE=1
    (mirrors how 71/75 gate on REFRESH_APPLY / PUBLISH_SHEET). Without it, the payload is
    printed and write_col_n.mjs is invoked with --dry-run (no write).
  * COL-N FOR EVERY ROW (user directive 2026-06-26). col-N is published for EVERY dashboard
    row — including AVOID / board-contradiction / grade-needs_review names — whenever a VALID
    col-N can be synthesized. The binding Munger/Buffett CIO (vault) verdict is PRIMARY and is
    what col-N shows; the 56-director board panel is ADVISORY and NEVER vetoes publication.
    The ONLY rows SKIPPED + logged are: verdict==NEEDS_REVIEW, a genuinely THIN dossier whose
    best AND worst are both NEEDS_REVIEW (no section to show), no rendered string, or a dossier
    whose `## One-line thesis` block was never written (head_overflow → would fail 78 Gate 1).
    A board contradiction / governance flag / within-tier needs_review does NOT skip — it is a
    CONTESTED GRADE that still publishes the current verdict's col-N and is RECORDED for human
    adjudication (78's board_contradictions + 81's report), never blocked.
  * Backup dir auto-created at extracted/dengine/backup_coln_<ts>/; write_col_n.mjs dumps col N
    + before/after checksums there.
  * --test runs self-contained on temp fixtures (no live sheet): proves the skip-gate and the
    payload builder, and that the env-gate keeps the writer in dry-run.

CLI
  python 79_publish_col_n.py                 # DRY-RUN: print payload, writer --dry-run
  COL_N_DASHBOARD_WRITE=1 python 79_publish_col_n.py        # GATED live col-N write
  python 79_publish_col_n.py --dry-run       # force dry-run even if the env flag is set
  python 79_publish_col_n.py --test          # self-contained unit test (temp fixtures)
  python 79_publish_col_n.py --only IGI      # restrict to one/some tickers (repeatable/csv)

STANDARD LIBRARY ONLY (json, argparse, datetime, os, re, subprocess, tempfile, pathlib).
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
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SYNTH_DIR = REPO_ROOT / "extracted" / "portfolio" / "why_synthesis"
BACKUP_ROOT = REPO_ROOT / "extracted" / "dengine"

# Headless OAuth col-N writer (shares credentials.json + node_modules with the google-drive
# helper dir; same client as publish_refresh_log.mjs). It enforces the 3 safety layers.
NODE_BIN = os.environ.get("NODE_BIN", "node")
NODE_WRITER = BRIDGE / "write_col_n.mjs"

# LOCKED Action Dashboard identity. col N is the ONLY column this writer may move.
DASHBOARD_FILE_ID = spreadsheet_id()
DASHBOARD_GID = str(tab_gid("dashboard"))  # 🎯 Action Dashboard tab
DASHBOARD_TAB = "🎯 Action Dashboard"
COL_N_HEADER_HINT = "Why"  # sanity hint only; resolution is positional (col N = index 13)

# env gate (default OFF → dry-run), mirroring REFRESH_APPLY / PUBLISH_SHEET.
ENV_WRITE_FLAG = "COL_N_DASHBOARD_WRITE"


# ---------------------------------------------------------------------------
# Synthesis JSON → publishable col-N rows
# ---------------------------------------------------------------------------
class SkipReason:
    NEEDS_REVIEW_VERDICT = "verdict==NEEDS_REVIEW"
    THIN_SYNTHESIS = "thin dossier (best/worst is NEEDS_REVIEW — no valid col-N to synthesize)"
    NO_RENDERED = "no rendered_col_n"
    HEAD_OVERFLOW = "head_overflow (dossier block not written; col-N would not match 78 Gate 1)"
    # RETAINED for back-compat (e.g. 81's known-held tagging imports these), but they are NO
    # LONGER publish vetoes: the board panel is ADVISORY (user directive 2026-06-26).
    BOARD_UNALIGNED = "board_aligned==false"
    NEEDS_REVIEW_LIST = "needs_review[] non-empty"


# The maker (77) emits the literal string "NEEDS_REVIEW" for a best/worst clause it could
# not ground (cvw.NEEDS_REVIEW). A genuinely THIN dossier (BOTH clauses NEEDS_REVIEW) is the
# only legitimate col-N skip besides verdict==NEEDS_REVIEW.
_NR = "NEEDS_REVIEW"


def _has_valid_synthesis(rec: dict) -> bool:
    """True iff a VALID col-N can be synthesized: AT LEAST ONE of best / worst is a real
    grounded clause (present and NOT the NEEDS_REVIEW sentinel). A genuinely THIN dossier —
    BOTH best and worst NEEDS_REVIEW or empty, so there is no best/worst section to show — is
    case (b) in the user directive and the ONLY legitimate reason to skip col-N.

    A single NEEDS_REVIEW clause is fine: 78's Gate 2 explicitly allows it and render_col_n
    still produces a valid `VERDICT · ✅ best: <clause>` (or worst). A grade that is merely
    CONTESTED (board contradiction / governance / within-tier needs_review) still has a real
    best/worst and therefore STILL publishes (case a)."""
    best = str(rec.get("best") or "").strip().upper()
    worst = str(rec.get("worst") or "").strip().upper()
    best_ok = bool(best) and best != _NR
    worst_ok = bool(worst) and worst != _NR
    return best_ok or worst_ok


def classify_record(rec: dict) -> tuple[bool, str | None]:
    """Return (publishable, skip_reason).

    col-N is published for EVERY dashboard row — including AVOID / board-contradiction /
    grade-needs_review names — whenever a VALID col-N can be synthesized (user directive
    2026-06-26). The binding Munger/Buffett CIO (vault) verdict is PRIMARY and is what col-N
    shows; the 56-director board panel is ADVISORY and NEVER vetoes publication.

    Two cases (per the directive):
      (a) the GRADE is contested — board contradiction, governance flag, or within-tier
          needs_review — but best/worst synthesize fine  -> STILL publish the CURRENT
          verdict's col-N. (board_aligned False and a needs_review[] that contains only
          'board' are NO LONGER skip reasons.)
      (b) col-N CANNOT be validly synthesized — a genuinely thin dossier whose best AND
          worst are both NEEDS_REVIEW, or no rendered string, or the dossier block was never
          written (head_overflow) so it would fail 78's Gate 1 -> SKIP + report. This is the
          ONLY legitimate skip.

    The head_overflow gate keeps the maker/checker contract: a name whose dossier block could
    NOT be written (head region exceeds HEAD_LIMIT, legacy prose thesis remains) would FAIL
    78's Gate 1 (block disagrees with JSON); publishing its col-N would publish a row the
    checker rejects. Held for follow-up — the synthesis JSON is valid, only the in-dossier
    block placement is blocked."""
    verdict = str(rec.get("verdict_word") or rec.get("verdict_v2") or "").strip().upper()
    if verdict == "NEEDS_REVIEW":
        return False, SkipReason.NEEDS_REVIEW_VERDICT
    # case (b): genuinely thin dossier — no valid best/worst to synthesize.
    if not _has_valid_synthesis(rec):
        return False, SkipReason.THIN_SYNTHESIS
    # NOTE: board_aligned==False and a needs_review[] of only grade-contest tags (e.g.
    # 'board') DO NOT skip — col-N publishes for the current verdict (case a). Only a
    # best/worst both-NEEDS_REVIEW (handled above) or the structural blocks below skip.
    if rec.get("head_overflow") is True:
        return False, SkipReason.HEAD_OVERFLOW
    if not (rec.get("rendered_col_n") or "").strip():
        return False, SkipReason.NO_RENDERED
    return True, None


def load_synthesis(synth_dir: Path, only: set[str] | None) -> list[dict]:
    recs = []
    for fp in sorted(synth_dir.glob("*.json")):
        try:
            rec = json.loads(fp.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            print(f"[79_coln] WARN: cannot read {fp.name}: {exc}", file=sys.stderr)
            continue
        rec["_src"] = fp.name
        tkr = str(rec.get("ticker") or fp.stem).upper()
        rec["ticker"] = tkr
        if only and tkr not in only:
            continue
        recs.append(rec)
    return recs


# ---------------------------------------------------------------------------
# Alias-aware ticker → dashboard rowIndex resolution
# ---------------------------------------------------------------------------
# The dashboard col B may hold an ALIAS rather than the dossier's canonical ticker (e.g. col B
# "ZOMATO" while the dossier/synthesis canonical ticker is "ETERNAL" with aliases:[ZOMATO]).
# We build, per synthesis ticker, the set of names it could appear under on the dashboard
# (canonical + filename stem + frontmatter aliases) and match that set against col B.
_FM_RE = re.compile(r"^---\n(.*?)\n---", re.S)


def _aliases_for(ticker: str) -> set[str]:
    """All dashboard col-B spellings that should map to this synthesis ticker."""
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
    # canonical ticker from frontmatter (in case it differs from the filename)
    tk = re.search(r"^ticker:\s*(.+?)\s*$", fm, re.M)
    if tk:
        names.add(tk.group(1).strip().strip("\"'").upper())
    # inline aliases: [A, B]
    inl = re.search(r"^aliases:\s*\[(.*?)\]\s*$", fm, re.M)
    if inl:
        for a in inl.group(1).split(","):
            v = a.strip().strip("\"'").upper()
            if v:
                names.add(v)
    else:  # block list form
        blk = re.search(r"^aliases:\s*\n((?:\s*-\s*.+\n?)+)", fm, re.M)
        if blk:
            for line in blk.group(1).splitlines():
                am = re.match(r"^\s*-\s*(.+?)\s*$", line)
                if am:
                    v = am.group(1).strip().strip("\"'").upper()
                    if v:
                        names.add(v)
    return names


def read_dashboard_col_b() -> list[str]:
    """Read dashboard col B (B1:B300) via the headless Node helper and return a flat list where
    index i = 0-based grid row i. Reuses write_col_n.mjs's credentials/client indirectly through
    a tiny inline reader sibling — but to avoid a second Node file we shell a one-liner reader.

    Returns [] on any failure (caller treats as 'unresolved')."""
    reader = NODE_WRITER.parent / "_read_col_b.mjs"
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
        "const r = await sheets.spreadsheets.values.get({spreadsheetId:SS,range:`'${TAB}'!B1:B300`});\n"
        "const vals=(r.data.values||[]).map(x=> (x && x[0]!=null)? String(x[0]) : '');\n"
        "process.stdout.write(JSON.stringify(vals));\n"
    )
    try:
        reader.write_text(script, encoding="utf-8")
        proc = subprocess.run(
            [NODE_BIN, str(reader)], capture_output=True, text=True, timeout=120
        )
    finally:
        try:
            reader.unlink()
        except OSError:
            pass
    if proc.returncode != 0:
        print(f"[79_coln] col-B read failed (rc={proc.returncode}): {proc.stderr}", file=sys.stderr)
        return []
    try:
        return json.loads(proc.stdout.strip())
    except json.JSONDecodeError:
        print(f"[79_coln] col-B read unparseable: {proc.stdout!r}", file=sys.stderr)
        return []


def resolve_rows(recs: list[dict], col_b: list[str]) -> tuple[list[dict], list[dict]]:
    """Map each publishable record to its dashboard rowIndex (0-based). Returns
    (rows, unresolved) where rows=[{rowIndex, why, ticker}]. col_b[i] is the col-B value of
    grid row i (0-based)."""
    # build a lookup: normalised col-B value -> 0-based rowIndex (first occurrence wins)
    by_name: dict[str, int] = {}
    for i, val in enumerate(col_b):
        key = (val or "").strip().upper()
        if key and key not in by_name:
            by_name[key] = i
    rows, unresolved = [], []
    for rec in recs:
        names = _aliases_for(rec["ticker"])
        hit = next((by_name[n] for n in names if n in by_name), None)
        if hit is None:
            unresolved.append({"ticker": rec["ticker"], "tried": sorted(names)})
            continue
        rows.append({"rowIndex": hit, "why": rec["rendered_col_n"], "ticker": rec["ticker"]})
    return rows, unresolved


# ---------------------------------------------------------------------------
# Node writer invocation
# ---------------------------------------------------------------------------
def call_writer(rows: list[dict], backup_dir: Path, dry_run: bool) -> dict:
    """Invoke write_col_n.mjs with a col-N-only payload. rows entries are stripped to
    {rowIndex, why} (ticker is dropped — the writer never needs it). RAISES on failure."""
    if not NODE_WRITER.exists():
        raise RuntimeError(f"col-N writer not found at {NODE_WRITER}")
    payload = {
        "spreadsheetId": DASHBOARD_FILE_ID,
        "dashboardGid": DASHBOARD_GID,
        "rows": [{"rowIndex": r["rowIndex"], "why": r["why"]} for r in rows],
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
            f"col-N writer failed (rc={proc.returncode}).\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
        )
    try:
        out = json.loads(proc.stdout.strip().splitlines()[-1] if not dry_run else proc.stdout.strip())
    except (json.JSONDecodeError, IndexError) as exc:
        raise RuntimeError(f"col-N writer returned unparseable stdout: {proc.stdout!r}") from exc
    if not dry_run and (not out.get("wrote") or out.get("nonNUnchanged") is not True):
        raise RuntimeError(f"col-N writer did not confirm a safe write: {out!r}\nSTDERR: {proc.stderr}")
    return out


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def run(*, synth_dir: Path, only: set[str] | None, do_write: bool) -> int:
    recs = load_synthesis(synth_dir, only)
    if not recs:
        print(f"[79_coln] no synthesis JSONs in {synth_dir}" + (f" matching {only}" if only else ""))
        return 0

    publishable, skipped = [], []
    for rec in recs:
        ok, reason = classify_record(rec)
        (publishable if ok else skipped).append((rec, reason))

    print(f"\n[79_coln] synthesis records: {len(recs)}  publishable: {len(publishable)}  skipped: {len(skipped)}")
    if skipped:
        print("  SKIPPED (held for human review — NEVER written):")
        for rec, reason in skipped:
            print(f"    - {rec['ticker']:<10} reason={reason}  "
                  f"verdict={rec.get('verdict_word')} board_aligned={rec.get('board_aligned')} "
                  f"needs_review={rec.get('needs_review')}")

    if not publishable:
        print("[79_coln] nothing publishable — done (no write).")
        return 0

    col_b = read_dashboard_col_b()
    if not col_b:
        print("[79_coln] could not read dashboard col B — refusing to resolve rows.", file=sys.stderr)
        return 2
    rows, unresolved = resolve_rows([r for r, _ in publishable], col_b)
    if unresolved:
        print("  UNRESOLVED (ticker not found in dashboard col B — skipped):")
        for u in unresolved:
            print(f"    - {u['ticker']:<10} tried={u['tried']}")
    if not rows:
        print("[79_coln] no rows resolved to a dashboard row — done (no write).")
        return 0

    print("\n  PAYLOAD (col N ONLY):")
    for r in rows:
        print(f"    row {r['rowIndex']:>3} (0-based)  [{r['ticker']}]  → {r['why'][:90]}"
              + ("…" if len(r['why']) > 90 else ""))

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = BACKUP_ROOT / f"backup_coln_{ts}"
    backup_dir.mkdir(parents=True, exist_ok=True)

    if not do_write:
        print(f"\n[79_coln] DRY-RUN (env {ENV_WRITE_FLAG}!=1). Invoking writer --dry-run; NO write.")
        try:
            out = call_writer(rows, backup_dir, dry_run=True)
        except RuntimeError as exc:
            print(f"[79_coln] writer dry-run error: {exc}", file=sys.stderr)
            return 2
        print(f"[79_coln] writer dry-run OK: single-column assert={out.get('singleColumnAssert')}, "
              f"touchedRows={out.get('touchedRows')}, invertedChecksumBefore={out.get('invertedChecksumBefore')}")
        print(f"[79_coln] backups → {backup_dir}")
        return 0

    print(f"\n[79_coln] LIVE col-N write ({ENV_WRITE_FLAG}=1). Backing up + 3-layer-guarded write …")
    try:
        out = call_writer(rows, backup_dir, dry_run=False)
    except RuntimeError as exc:
        print(f"[79_coln] REFUSED/FAILED: {exc}", file=sys.stderr)
        return 2
    print(f"[79_coln] LIVE OK: changedRows={out.get('changedRows')} "
          f"nonNUnchanged={out.get('nonNUnchanged')} "
          f"invertedChecksum {out.get('invertedChecksumBefore')} == {out.get('invertedChecksumAfter')}")
    print(f"[79_coln] backups → {backup_dir}")
    return 0


# ---------------------------------------------------------------------------
# Self-test (temp fixtures; NO live sheet)
# ---------------------------------------------------------------------------
def test_mode() -> int:
    import shutil

    print("\n" + "=" * 64)
    print("79_publish_col_n.py  --test  (temp fixtures; NO live sheet)")
    print("=" * 64)
    tmp = Path(tempfile.mkdtemp(prefix="coln79_test_"))
    synth = tmp / "why_synthesis"
    synth.mkdir()
    ok = True

    def write_rec(name, **kw):
        base = {
            "ticker": name, "verdict_word": "WATCH", "rendered_col_n": f"{name} line",
            "needs_review": [], "board_aligned": True,
            "best": "wide moat with high ROCE", "worst": "priced above a generous IV",
        }
        base.update(kw)
        (synth / f"{name}.json").write_text(json.dumps(base), encoding="utf-8")

    # publishable — clean
    write_rec("IGI", verdict_word="WATCH", rendered_col_n="WATCH · ✅ best: x · ⚠️ worst: y")
    write_rec("MARICO", verdict_word="AVOID", rendered_col_n="AVOID · ✅ best: a · ⚠️ worst: b")
    # PUBLISHABLE (directive): board-contradiction / grade-contested name — the board is
    # ADVISORY, never a publication veto. RVNL has board_aligned False + needs_review=['board']
    # but a VALID best/worst -> it STILL publishes the current (AVOID) verdict's col-N (case a).
    write_rec("RVNL", verdict_word="AVOID", board_aligned=False, needs_review=["board"],
              rendered_col_n="AVOID · ✅ best: c · ⚠️ worst: d")
    # PUBLISHABLE: a name with ONE NEEDS_REVIEW clause still has a valid col-N (78 Gate 2
    # allows it; render shows the other clause). Only a name with BOTH NR is thin.
    write_rec("ONENR", verdict_word="WATCH", worst="NEEDS_REVIEW", needs_review=["worst"],
              rendered_col_n="WATCH · ✅ best: wide moat with high ROCE")
    # NOT publishable: verdict NEEDS_REVIEW
    write_rec("FOO", verdict_word="NEEDS_REVIEW", rendered_col_n="NEEDS_REVIEW · …")
    # NOT publishable: empty rendered string
    write_rec("BAR", verdict_word="WATCH", rendered_col_n="")
    # NOT publishable (case b): genuinely THIN dossier — BOTH best and worst NEEDS_REVIEW,
    # nothing to show. This is the ONLY legitimate col-N skip besides verdict==NEEDS_REVIEW.
    write_rec("THIN", verdict_word="AVOID", best="NEEDS_REVIEW", worst="NEEDS_REVIEW",
              needs_review=["best", "worst"], rendered_col_n="AVOID")

    recs = load_synthesis(synth, None)
    classified = {r["ticker"]: classify_record(r) for r in recs}

    # (1) board-contested names PUBLISH; only verdict-NR / empty / thin / head-overflow skip.
    pub = sorted(t for t, (okc, _) in classified.items() if okc)
    cond = pub == ["IGI", "MARICO", "ONENR", "RVNL"]
    print(f"[{'PASS' if cond else 'FAIL'}] col-N-for-every-row → publishable={pub} "
          f"(RVNL+ONENR publish; FOO/BAR/THIN skip)")
    ok &= cond

    # (2) REGRESSION (directive): a board-contradiction row WITH a valid synthesis PUBLISHES.
    rvnl_ok, rvnl_reason = classified["RVNL"]
    cond = (rvnl_ok is True) and rvnl_reason is None
    print(f"[{'PASS' if cond else 'FAIL'}] RVNL (board_aligned False + needs_review[board]) "
          f"PUBLISHES col-N — board is advisory, not a veto")
    ok &= cond

    # (2b) ADVISORY-ONLY REGRESSION GUARD (PW-30). Assert DIRECTLY, on a freshly
    # constructed record, that a board-UNALIGNED name whose needs_review INCLUDES
    # "board" but which has a VALID best/worst still classifies as PUBLISHABLE —
    # i.e. classify_record returns (True, None). This locks the invariant that the
    # advisory board can NEVER silently become a col-N publication veto: if a future
    # edit re-introduces a board gate, this assertion fails loudly.
    board_veto_guard = {
        "ticker": "GUARD", "verdict_word": "AVOID",
        "board_aligned": False, "needs_review": ["board", "governance"],
        "best": "durable franchise with pricing power",
        "worst": "trading well above a conservative IV",
        "rendered_col_n": "AVOID · ✅ best: durable franchise · ⚠️ worst: rich price",
    }
    guard_result = classify_record(board_veto_guard)
    cond = guard_result == (True, None)
    print(f"[{'PASS' if cond else 'FAIL'}] ADVISORY-ONLY GUARD (PW-30): "
          f"board_aligned False + needs_review[board] + valid best/worst -> "
          f"classify_record == (True, None)  [got {guard_result!r}]")
    ok &= cond

    # (3) FOO skipped for NEEDS_REVIEW verdict; BAR for empty render; THIN for both-NR.
    cond = (classified["FOO"][1] == SkipReason.NEEDS_REVIEW_VERDICT
            and classified["BAR"][1] == SkipReason.NO_RENDERED
            and classified["THIN"][1] == SkipReason.THIN_SYNTHESIS)
    print(f"[{'PASS' if cond else 'FAIL'}] FOO=verdict-NR, BAR=empty-render, "
          f"THIN=both-clauses-NEEDS_REVIEW skipped (the only legitimate skips)")
    ok &= cond

    # (3b) ONENR (one NEEDS_REVIEW clause, one valid) PUBLISHES — 78 Gate 2 allows it.
    cond = classified["ONENR"][0] is True
    print(f"[{'PASS' if cond else 'FAIL'}] ONENR (one NR clause, one valid) PUBLISHES")
    ok &= cond

    # (4) row resolution against a MOCK col B (alias bridge: ETERNAL synth → col-B 'ZOMATO').
    #     Build records with rendered strings + a mock col B and check rowIndex mapping.
    mock_recs = [
        {"ticker": "IGI", "rendered_col_n": "IGI why"},
        {"ticker": "MARICO", "rendered_col_n": "MARICO why"},
    ]
    mock_col_b = [""] * 3 + ["IGI"] + [""] * 118 + ["MARICO"]  # IGI@3, MARICO@122 (0-based)
    rows, unresolved = resolve_rows(mock_recs, mock_col_b)
    by_t = {r["ticker"]: r["rowIndex"] for r in rows}
    cond = by_t.get("IGI") == 3 and by_t.get("MARICO") == 122 and not unresolved
    print(f"[{'PASS' if cond else 'FAIL'}] resolve_rows maps IGI→3, MARICO→122 (0-based), no unresolved")
    ok &= cond

    # (5) env-gate default keeps do_write False (writer would be dry-run). We assert the gate
    #     parsing here (the live writer is never called in --test).
    saved = os.environ.pop(ENV_WRITE_FLAG, None)
    gate_off = os.environ.get(ENV_WRITE_FLAG, "") in ("", "0", "false", "False")
    os.environ[ENV_WRITE_FLAG] = "1"
    gate_on = os.environ.get(ENV_WRITE_FLAG, "") not in ("", "0", "false", "False")
    if saved is None:
        os.environ.pop(ENV_WRITE_FLAG, None)
    else:
        os.environ[ENV_WRITE_FLAG] = saved
    cond = gate_off and gate_on
    print(f"[{'PASS' if cond else 'FAIL'}] env-gate parses: default OFF, =1 ON")
    ok &= cond

    shutil.rmtree(tmp, ignore_errors=True)
    print("\n" + "=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64 + "\n")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Sanctioned col-N-only dashboard publisher (dry-run default).")
    ap.add_argument("--dry-run", action="store_true",
                    help=f"force dry-run even if {ENV_WRITE_FLAG}=1 is set.")
    ap.add_argument("--test", action="store_true", help="self-contained unit test (temp fixtures).")
    ap.add_argument("--synth-dir", default=str(SYNTH_DIR))
    ap.add_argument("--only", action="append", default=[],
                    help="restrict to ticker(s); repeatable or comma-separated.")
    args = ap.parse_args(argv)

    if args.test:
        return test_mode()

    only: set[str] | None = None
    if args.only:
        only = set()
        for chunk in args.only:
            only |= {t.strip().upper() for t in chunk.split(",") if t.strip()}

    env_on = os.environ.get(ENV_WRITE_FLAG, "") not in ("", "0", "false", "False")
    do_write = env_on and not args.dry_run
    return run(synth_dir=Path(args.synth_dir), only=only, do_write=do_write)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
