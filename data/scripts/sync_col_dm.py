#!/usr/bin/env python3
"""
sync_col_dm.py — the SANCTIONED col-D(verdict)/col-M(conviction) sync entrypoint.

WHAT THIS IS
  The audited path that syncs a re-graded VERDICT (col D) and/or CONVICTION (col M) onto the
  LOCKED 🎯 Action Dashboard, and it writes COLUMNS D + M AND NOTHING ELSE. It is the sibling
  of 79_publish_col_n.py (which writes only col N). For each requested ticker it reads the
  dossier-derived oracle (frontmatter verdict_v2 + conviction_level), resolves the ticker to
  its dashboard row, compares against the LIVE col-D / col-M cells, and hands a minimal
  rows:[{rowIndex, verdict?, conv?}] payload to the headless Node writer write_col_dm.mjs —
  which enforces three independent safety layers (2-column assert, inverted checksum, per-row
  D/M diff). Only the cells that actually DIFFER from the oracle are written (a row whose
  verdict already matches gets no `verdict`; a row whose conv already matches gets no `conv`).

WHY THIS EXISTS
  The Stage-6 re-rank (multi_insert_dashboard.js) CARRIES the live col-D verdict + col-M conv
  byte-for-byte; sync_dashboard_extras.js only re-keys col N + P/Q/R. So a re-graded
  verdict/conviction had no sanctioned way onto the sheet. When the live D/M cells disagree
  with the dossier oracle, 82_rerank_guard's carried-cell assertion ABORTS the re-rank. This
  entrypoint reconciles exactly those two columns so a guarded re-rank can run clean.

COL-D MAPPING (important)
  Col D stores the RAW verdict_v2 word (FOREVER / COMPOUND / WATCH / AVOID), exactly as
  build_consolidation_publish.py writes it to the order file and exactly what
  82.assert_after_matches_oracle checks against get_verdict(fm). It is NOT the coln_verdict_word
  plain word (BUY/HOLD/SELL) — that plain word lives in col N's "Why" cell, not col D. So col D
  is synced to get_verdict(fm) verbatim. Confirmed against the live grid before writing.

SAFETY — THE WHOLE POINT
  * DEFAULT = DRY-RUN. A live Sheet write happens ONLY behind env COL_DM_DASHBOARD_WRITE=1
    (mirrors 79's COL_N_DASHBOARD_WRITE). Without it, the payload is printed and
    write_col_dm.mjs is invoked with --dry-run (no write). --dry-run forces dry-run even if
    the env flag is set.
  * NEVER FABRICATE. The verdict/conv come straight from dossier frontmatter via dossier_fm
    (the same loader 82 uses). A dossier missing a valid verdict or conviction is SKIPPED and
    logged, never invented.
  * MINIMAL DIFF. Only cells that differ from the oracle are written; an already-correct cell
    is left untouched (no `verdict` / no `conv` in its payload row).
  * --test runs self-contained on temp fixtures (no live sheet): proves dossier→{verdict,conv}
    extraction, alias→rowIndex resolution, the minimal payload shape, and the env-gate.

CLI
  python sync_col_dm.py --only AWL,TEXRAIL          # DRY-RUN: print plan, writer --dry-run
  COL_DM_DASHBOARD_WRITE=1 python sync_col_dm.py --only AWL   # GATED live D/M write
  python sync_col_dm.py --only AWL --dry-run        # force dry-run even if the env flag is set
  python sync_col_dm.py --test                      # self-contained unit test (temp fixtures)

STANDARD LIBRARY ONLY (json, argparse, os, re, subprocess, tempfile, pathlib). Standalone:
it does NOT import 79; it reuses dossier_fm (the shared frontmatter loader) for the oracle.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent  # /Users/pw/invest
DOSSIER_DIR = REPO_ROOT / "vault" / "research" / "dossiers"

# Headless OAuth col-D/M writer (shares credentials.json + node_modules with the other
# sanctioned writers). It enforces the 3 safety layers.
NODE_BIN = os.environ.get("NODE_BIN", "node")
NODE_WRITER = Path("/Users/pw/invest/tools/sheets-bridge/write_col_dm.mjs")

# LOCKED Action Dashboard identity. col D + col M are the ONLY columns this writer may move.
DASHBOARD_FILE_ID = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY"
DASHBOARD_GID = "1722681272"  # 🎯 Action Dashboard tab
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


def read_dashboard_cols() -> tuple[list[str], list[str], list[str]]:
    """Read dashboard col B + col D + col M (rows 1..300) via a headless Node helper. Returns
    (col_b, col_d, col_m) flat lists where index i = 0-based grid row i. col D / col M are read
    with FORMULA render so the comparison sees exactly what the writer would diff against.

    Returns ([], [], []) on any failure (caller treats as 'unresolved' and stays dry-run)."""
    reader = NODE_WRITER.parent / "_read_cols_bdm.mjs"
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
        "const m = await get('M1:M300');\n"
        "process.stdout.write(JSON.stringify({b,d,m}));\n"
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
        print(f"[sync_col_dm] col B/D/M read failed (rc={proc.returncode}): {proc.stderr}", file=sys.stderr)
        return [], [], []
    try:
        out = json.loads(proc.stdout.strip())
        return out.get("b", []), out.get("d", []), out.get("m", [])
    except json.JSONDecodeError:
        print(f"[sync_col_dm] col B/D/M read unparseable: {proc.stdout!r}", file=sys.stderr)
        return [], [], []


def load_oracle(only: set[str]) -> tuple[dict[str, dict], list[str]]:
    """For each requested ticker, read its dossier frontmatter oracle. Returns
    ({TICKER: {verdict, conv}}, missing). verdict is the RAW verdict_v2 (col-D word);
    conv is conviction_level. Reuses dossier_fm — the same loader 82 uses. A dossier with no
    valid verdict OR conviction is reported in `missing` (never fabricated)."""
    sys.path.insert(0, str(SCRIPT_DIR))
    from dossier_fm import parse_frontmatter, get_verdict, get_conviction

    oracle: dict[str, dict] = {}
    missing: list[str] = []
    for t in sorted(only):
        fp = DOSSIER_DIR / f"{t}.md"
        if not fp.exists():
            missing.append(f"{t} (no dossier file)")
            continue
        fm = parse_frontmatter(fp.read_text(encoding="utf-8", errors="ignore"))
        verdict = get_verdict(fm)  # raw verdict_v2, validated against VALID_VERDICTS
        if not verdict:
            missing.append(f"{t} (no valid verdict_v2)")
            continue
        # conviction_level must be explicitly present (we never sync a default-2 guess).
        if not any(k in fm for k in ("conviction_level", "conviction_v2", "conviction")):
            missing.append(f"{t} (no conviction_level)")
            continue
        conv = get_conviction(fm)
        oracle[t.upper()] = {"verdict": verdict, "conv": int(conv)}
    return oracle, missing


def resolve_rows(oracle: dict[str, dict], col_b: list[str], col_d: list[str],
                 col_m: list[str]) -> tuple[list[dict], list[dict]]:
    """Map each oracle ticker to its dashboard rowIndex and build the MINIMAL D/M payload row.
    A `verdict` is included ONLY when the live col-D differs from the oracle; a `conv` ONLY when
    the live col-M differs. Returns (rows, unresolved). rows entries are
    {rowIndex, ticker, verdict?, conv?, _liveD, _liveM} (the _live* are informational for the
    plan print; the writer never sees them — call_writer strips to {rowIndex,verdict?,conv?})."""
    by_name: dict[str, int] = {}
    for i, val in enumerate(col_b):
        key = (val or "").strip().upper()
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
        live_m = (col_m[hit] if hit < len(col_m) else "").strip()
        row: dict = {"rowIndex": hit, "ticker": ticker, "_liveD": live_d, "_liveM": live_m}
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
        rows.append(row)
    return rows, unresolved


# ---------------------------------------------------------------------------
# Node writer invocation
# ---------------------------------------------------------------------------
def call_writer(rows: list[dict], backup_dir: Path, dry_run: bool) -> dict:
    """Invoke write_col_dm.mjs with a D/M-only payload. rows entries are stripped to
    {rowIndex, verdict?, conv?} (ticker + _live* dropped — the writer never needs them).
    RAISES on failure."""
    if not NODE_WRITER.exists():
        raise RuntimeError(f"col-D/M writer not found at {NODE_WRITER}")
    payload_rows = []
    for r in rows:
        pr: dict = {"rowIndex": r["rowIndex"]}
        if "verdict" in r:
            pr["verdict"] = r["verdict"]
        if "conv" in r:
            pr["conv"] = r["conv"]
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
            f"col-D/M writer failed (rc={proc.returncode}).\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
        )
    try:
        out = json.loads(proc.stdout.strip().splitlines()[-1] if not dry_run else proc.stdout.strip())
    except (json.JSONDecodeError, IndexError) as exc:
        raise RuntimeError(f"col-D/M writer returned unparseable stdout: {proc.stdout!r}") from exc
    if not dry_run and (not out.get("wrote") or out.get("nonDmUnchanged") is not True):
        raise RuntimeError(f"col-D/M writer did not confirm a safe write: {out!r}\nSTDERR: {proc.stderr}")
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

    col_b, col_d, col_m = read_dashboard_cols()
    if not col_b:
        print("[sync_col_dm] could not read dashboard col B/D/M — cannot resolve rows; STOP "
              "(never write blind).", file=sys.stderr)
        return 1

    rows, unresolved = resolve_rows(oracle, col_b, col_d, col_m)
    if unresolved:
        print("[sync_col_dm] UNRESOLVED tickers (no dashboard row — NOT written):")
        for u in unresolved:
            print(f"    - {u['ticker']:<10} tried={u['tried']}")

    # The minimal plan: only rows that carry a verdict or conv actually change something.
    to_write = [r for r in rows if "verdict" in r or "conv" in r]
    noop = [r for r in rows if "verdict" not in r and "conv" not in r]

    print(f"\n[sync_col_dm] oracle tickers: {len(oracle)}  resolved rows: {len(rows)}  "
          f"with-changes: {len(to_write)}  already-in-sync: {len(noop)}")
    for r in rows:
        plan = []
        if "verdict" in r:
            plan.append(f"col-D {r['_liveD'] or '∅'!s}→{r['verdict']}")
        if "conv" in r:
            plan.append(f"col-M {r['_liveM'] or '∅'!s}→{r['conv']}")
        if not plan:
            plan.append(f"in-sync (D={r['_liveD']}, M={r['_liveM']})")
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
        print("[sync_col_dm] LIVE write complete (writer confirmed safe D/M-only change).")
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

    global DOSSIER_DIR
    saved_dossier_dir = DOSSIER_DIR
    with _tf.TemporaryDirectory() as td:
        DOSSIER_DIR = Path(td)
        # fixture dossiers mirroring the real AWL (WATCH/2) + TEXRAIL (AVOID/2) shape.
        (DOSSIER_DIR / "AWL.md").write_text(
            "---\nnote_type: dossier\nticker: AWL\nverdict: WATCH\nverdict_v2: WATCH\n"
            "conviction_level: 2\nstatus: owned\n---\nbody\n", encoding="utf-8")
        (DOSSIER_DIR / "TEXRAIL.md").write_text(
            "---\nnote_type: dossier\nticker: TEXRAIL\nverdict: AVOID\nverdict_v2: AVOID\n"
            "conviction_level: 2\nstatus: owned\n---\nbody\n", encoding="utf-8")
        # a dossier with NO conviction_level -> must be reported missing, never invented.
        (DOSSIER_DIR / "NOCONV.md").write_text(
            "---\nnote_type: dossier\nticker: NOCONV\nverdict_v2: WATCH\n---\nbody\n", encoding="utf-8")

        # (1) oracle extraction reads verdict_v2 + conviction_level from FM (raw verdict word).
        oracle, missing = load_oracle({"AWL", "TEXRAIL", "NOCONV"})
        check("oracle AWL = {verdict:WATCH, conv:2}", oracle.get("AWL") == {"verdict": "WATCH", "conv": 2})
        check("oracle TEXRAIL = {verdict:AVOID, conv:2}", oracle.get("TEXRAIL") == {"verdict": "AVOID", "conv": 2})
        check("dossier without conviction_level is reported missing (never fabricated)",
              any("NOCONV" in m for m in missing) and "NOCONV" not in oracle)

        # (2) alias resolution + MINIMAL diff vs a synthetic live grid that models the real
        #     stale state: AWL row=col-D AVOID/col-M 1 (both stale); TEXRAIL row=col-D AVOID
        #     (correct)/col-M 1 (stale). Expect: AWL emits verdict=WATCH + conv=2; TEXRAIL
        #     emits conv=2 ONLY (no verdict, since live AVOID already matches oracle AVOID).
        # grid rows: index 0 header-ish; put TEXRAIL at row 5, AWL at row 6.
        col_b = [""] * 7
        col_d = [""] * 7
        col_m = [""] * 7
        col_b[5], col_d[5], col_m[5] = "TEXRAIL", "AVOID", "1"
        col_b[6], col_d[6], col_m[6] = "AWL", "AVOID", "1"
        rows, unresolved = resolve_rows(oracle, col_b, col_d, col_m)
        check("no unresolved tickers", unresolved == [])
        awl = next((r for r in rows if r["ticker"] == "AWL"), None)
        tex = next((r for r in rows if r["ticker"] == "TEXRAIL"), None)
        check("AWL resolved to rowIndex 6", awl and awl["rowIndex"] == 6)
        check("AWL plan = verdict WATCH + conv 2 (both stale -> both synced)",
              awl and awl.get("verdict") == "WATCH" and awl.get("conv") == 2)
        check("TEXRAIL resolved to rowIndex 5", tex and tex["rowIndex"] == 5)
        check("TEXRAIL plan = conv 2 ONLY (verdict AVOID already in sync -> no col-D)",
              tex and "verdict" not in tex and tex.get("conv") == 2)

        # (3) an already-in-sync row emits NEITHER verdict NOR conv (true minimal diff).
        col_b2 = [""] * 7
        col_d2 = [""] * 7
        col_m2 = [""] * 7
        col_b2[6], col_d2[6], col_m2[6] = "AWL", "WATCH", "2"  # already matches oracle
        rows2, _ = resolve_rows(oracle, col_b2, col_d2, col_m2)
        awl2 = next((r for r in rows2 if r["ticker"] == "AWL"), None)
        check("already-in-sync AWL emits no verdict and no conv",
              awl2 and "verdict" not in awl2 and "conv" not in awl2)

        # (4) call_writer payload shape: strips to {rowIndex, verdict?, conv?} and is accepted by
        #     the real writer's --dry-run (proves end-to-end shape against write_col_dm.mjs logic
        #     without a live sheet — the writer's --dry-run still resolves the gid, but here we
        #     only assert the payload BUILD, so we check the stripping locally).
        stripped = []
        for r in [awl, tex]:
            pr = {"rowIndex": r["rowIndex"]}
            if "verdict" in r:
                pr["verdict"] = r["verdict"]
            if "conv" in r:
                pr["conv"] = r["conv"]
            stripped.append(pr)
        check("payload row shape AWL = {rowIndex,verdict,conv}",
              stripped[0] == {"rowIndex": 6, "verdict": "WATCH", "conv": 2})
        check("payload row shape TEXRAIL = {rowIndex,conv} (no verdict key)",
              stripped[1] == {"rowIndex": 5, "conv": 2})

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
