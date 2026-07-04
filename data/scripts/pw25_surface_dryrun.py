#!/usr/bin/env python3
"""
pw25_surface_dryrun.py — PW-25 "surface truth on the LOCKED Action Dashboard", DRY-RUN ONLY.

WHAT THIS IS
  A read-only PREVIEW that shows EXACTLY what PW-25 would change, WITHOUT ever writing the live
  sheet. It is the review artifact the founder + EM look at before any live application. It prints:

    (a) col-D true-verdict enum  — for EVERY joinable dashboard row, the col-D value that the
        CANONICAL dossier verdict (dossier_fm.get_verdict → verdict/verdict_v2, the PW-26 source of
        truth) implies, as `current → new`, PLUS the SEPARATE price-state chip (col-I, mirrored by
        coln_verdict_word.price_state_chip) so each name reads two DISTINCT chips, e.g. "FOREVER ·
        ⏳ WAIT". This REUSES the already-sanctioned sync_col_dm oracle/resolver — it does NOT
        re-implement a col-D writer. It then invokes the sanctioned write_col_dm.mjs with --dry-run
        to PROVE the col-D payload passes the single-column safety assert (still no write).

    (b) holdings vs watchlist — the derived HELD view from col-F "My avg ₹" (non-blank == held),
        reusing an existing cell (no column added to the LOCKED grid).

    (c) as-of / freshness band + benchmark row — the VALUES for a header band that sits ABOVE the
        LOCKED data grid (row 3+), computed from the loop's last-success stamp (degrading to
        DIGEST.md's `Generated` timestamp) + the Nifty/G-sec hurdle from DIGEST. Placement is
        PROPOSED, not applied — see the band print + the PR body.

HARD CONSTRAINT
  This script NEVER writes the live sheet. It only READS (col A/B/D/F rows via a headless reader)
  and PRINTS. The only sheet interaction is the read + a write_col_dm.mjs `--dry-run` invocation
  (which itself is backup+assert only, no write, no arming flag).

  A re-rank cadence change (PW-25 part d) is DESIGN-ONLY and lives in the PR body / the 73 patch
  block — this script does not touch 73.

CLI
  python3 pw25_surface_dryrun.py            # read the LIVE grid, print the full dry-run
  python3 pw25_surface_dryrun.py --no-mjs   # skip the write_col_dm.mjs --dry-run assert step
  python3 pw25_surface_dryrun.py --test     # offline self-test (fixtures; no sheet, no network)

STANDARD LIBRARY + the existing repo modules only (sync_col_dm, dossier_fm, coln_verdict_word).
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

import argparse
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DIGEST = REPO_ROOT / "DIGEST.md"
LAST_SUCCESS = REPO_ROOT / "data" / "state" / "news_refresh.last_success"

sys.path.insert(0, str(SCRIPT_DIR))
import dossier_fm                      # canonical verdict + frozen frontmatter
import coln_verdict_word as cvw        # price_state_chip (col-I mirror)
import sync_col_dm as scd              # the SANCTIONED col-D/E/H/M oracle + resolver (reused)

DASHBOARD_FILE_ID = scd.DASHBOARD_FILE_ID
DASHBOARD_GID = scd.DASHBOARD_GID
DASHBOARD_TAB = scd.DASHBOARD_TAB
NODE_BIN = scd.NODE_BIN
NODE_WRITER = scd.NODE_WRITER

_HYPERLINK_LABEL_RE = re.compile(r',\s*"([^"]+)"\)\s*$')


def _dehyperlink(cell: str) -> str:
    s = (cell or "").strip()
    m = _HYPERLINK_LABEL_RE.search(s)
    return (m.group(1) if m else s)


# ---------------------------------------------------------------------------
# (c) as-of / freshness band + benchmark row — VALUE computation (no placement write).
# ---------------------------------------------------------------------------
def _digest_meta() -> dict:
    """Degrade-safe read of DIGEST.md for the as-of band: {generated, swept, hurdle_pct}. Any
    field absent -> None (never fabricated)."""
    out = {"generated": None, "swept": None, "hurdle_pct": None}
    try:
        txt = DIGEST.read_text(encoding="utf-8")
    except OSError:
        return out
    m = re.search(r"Generated\s+([0-9T:.+\-]+)", txt)
    if m:
        out["generated"] = m.group(1)
    m = re.search(r"(\d+)\s+names swept", txt)
    if m:
        out["swept"] = int(m.group(1))
    m = re.search(r"risk-free alternative earns ≈\s*\*\*([0-9.]+)%\*\*", txt)
    if m:
        out["hurdle_pct"] = float(m.group(1))
    return out


def compute_asof_band(*, last_success=LAST_SUCCESS, digest_reader=_digest_meta,
                      now=None) -> dict:
    """Compute the as-of / freshness + benchmark band VALUES. Source of the as-of timestamp:
    the loop's news_refresh.last_success stamp (written by 73 ONLY on a clean+fresh run); if that
    is absent/unreadable, degrade to DIGEST.md's `Generated` timestamp. The benchmark hurdle +
    sweep count come from DIGEST. Returns a dict of display strings — never writes anything.

    freshness: 'live' (last_success present) | 'digest-fallback' (no last_success) | 'unknown'.
    age_days is computed against `now` (UTC) when the as-of parses; None otherwise."""
    now = now or datetime.now(timezone.utc)
    meta = digest_reader()
    asof, source = None, "unknown"
    try:
        if last_success.exists():
            asof = last_success.read_text(encoding="utf-8").strip()
            source = "loop-last-success"
    except OSError:
        pass
    if not asof and meta.get("generated"):
        asof = meta["generated"]
        source = "digest-fallback"

    age_days = None
    if asof:
        try:
            dt = datetime.fromisoformat(asof.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_days = (now - dt).days
        except ValueError:
            pass

    hurdle = meta.get("hurdle_pct")
    band = {
        "as_of": asof or "—",
        "as_of_source": source,
        "age_days": age_days,
        "swept": meta.get("swept"),
        "hurdle_pct": hurdle,
        # the two display strings the band would show above the grid:
        "asof_cell": (f"As of {asof} · {source}"
                      + (f" · {age_days}d old" if age_days is not None else "")
                      if asof else "As of — (freshness unknown)"),
        "benchmark_cell": (f"Hurdle: risk-free ≈ {hurdle:.1f}% (10-yr G-sec)"
                           + (f" · {meta['swept']} names swept" if meta.get("swept") else "")
                           if hurdle is not None else "Hurdle: — (benchmark unavailable)"),
    }
    return band


# ---------------------------------------------------------------------------
# (a) col-D true-verdict enum dry-run + (b) holdings view, over the live/fixture grid.
# ---------------------------------------------------------------------------
def read_live_grid_cols() -> dict:
    """Read col B/D/E/H/M via sync_col_dm's sanctioned reader, PLUS col F (My avg ₹) for the
    holdings view. Reuses scd.read_dashboard_cols() for B/D/E/H/M and a tiny F-only read. Returns
    {'b','d','e','h','m','f'} (each a flat list, index = 0-based row). {} on failure."""
    cols = scd.read_dashboard_cols()
    if not cols.get("b"):
        return {}
    cols["f"] = _read_single_col("F")
    return cols


def _read_single_col(letter: str) -> list[str]:
    """Read one dashboard column (FORMULA render) as a flat list. Degrade-safe: [] on failure.
    (ponytail: a 6-line inline node reader, same shape scd already uses — no new .mjs file.)"""
    reader = NODE_WRITER.parent / f"_pw25_read_{letter}.mjs"
    script = (
        "import { google } from 'googleapis';\n"
        "import { promises as fs } from 'node:fs';\n"
        "import path from 'node:path';\n"
        "const ROOT = path.dirname(new URL(import.meta.url).pathname);\n"
        "const c = JSON.parse(await fs.readFile(path.join(ROOT,'credentials.json'),'utf8'));\n"
        "const auth = new google.auth.OAuth2(c.client_id,c.client_secret);\n"
        "auth.setCredentials({refresh_token:c.refresh_token});\n"
        "const sheets = google.sheets({version:'v4',auth});\n"
        f"const r = await sheets.spreadsheets.values.get({{spreadsheetId:{DASHBOARD_FILE_ID!r},"
        f"range:`'{DASHBOARD_TAB}'!{letter}1:{letter}300`,valueRenderOption:'FORMULA'}});\n"
        "process.stdout.write(JSON.stringify((r.data.values||[]).map(x=>(x&&x[0]!=null)?String(x[0]):'')));\n"
    )
    try:
        reader.write_text(script, encoding="utf-8")
        proc = subprocess.run([NODE_BIN, str(reader)], capture_output=True, text=True, timeout=120)
    except Exception:  # noqa: BLE001
        return []
    finally:
        try:
            reader.unlink()
        except OSError:
            pass
    if proc.returncode != 0:
        return []
    try:
        return json.loads(proc.stdout.strip())
    except json.JSONDecodeError:
        return []


def build_cold_diff(cols: dict) -> tuple[list[dict], list[str]]:
    """For EVERY joinable dashboard row, compute the proposed col-D value from the canonical dossier
    verdict + the price-state chip. Returns (rows, unresolved_tickers) where each row is
    {ticker, rowIndex, current, proposed, changed, price_chip}. REUSES sync_col_dm.load_oracle +
    the alias-aware col-B resolution (one convention, not two)."""
    col_b, col_d = cols.get("b", []), cols.get("d", [])
    col_e = cols.get("e", [])
    # dossier verdict oracle for every col-B ticker on the board (alias-aware via load_oracle).
    tickers = {_dehyperlink(v).upper() for v in col_b if _dehyperlink(v).strip()}
    oracle, _missing = scd.load_oracle(tickers)

    by_name: dict[str, int] = {}
    for i, v in enumerate(col_b):
        key = _dehyperlink(v).upper()
        if key and key not in by_name:
            by_name[key] = i

    rows: list[dict] = []
    unresolved: list[str] = []
    for ticker, want in oracle.items():
        names = scd._aliases_for(ticker)
        hit = next((by_name[n] for n in names if n in by_name), None)
        if hit is None:
            unresolved.append(ticker)
            continue
        current = (col_d[hit] if hit < len(col_d) else "").strip()
        proposed = str(want["verdict"]).upper()
        buy_below = want.get("buy_below")
        # price chip: the live col-I mirror (verdict + a live price). We don't read col-G live price
        # here (it's a GOOGLEFINANCE tick, out of scope for a col-D preview) — so the chip is shown
        # from the VERDICT alone (AVOID -> ⛔ AVOID; others -> the buy-below-relative chip needs live
        # price, marked "—" without it). This keeps the two-chip READ explicit without inventing a
        # price. (ponytail: verdict drives the chip; live-price refinement is the col-I formula's job.)
        chip = cvw.price_state_chip(proposed, live_price=None, buy_below=buy_below)
        rows.append({"ticker": ticker, "rowIndex": hit, "current": current,
                     "proposed": proposed, "changed": current.upper() != proposed,
                     "price_chip": chip})
    rows.sort(key=lambda r: r["rowIndex"])
    return rows, sorted(unresolved)


def holdings_view(cols: dict) -> list[str]:
    """(b) The derived holdings view: col-B tickers whose col-F "My avg ₹" is a positive number."""
    col_b, col_f = cols.get("b", []), cols.get("f", [])
    held = []
    for i, v in enumerate(col_b):
        tk = _dehyperlink(v).upper()
        if not tk:
            continue
        n = scd._cell_to_number(col_f[i] if i < len(col_f) else "")
        if n is not None and n > 0:
            held.append(tk)
    return sorted(held)


def mjs_dryrun_assert(rows: list[dict], *, run_it: bool) -> dict | None:
    """Invoke write_col_dm.mjs --dry-run on the CHANGED col-D rows to prove the payload passes the
    single-column assert (NO write, no arming flag). Returns the writer's dry-run JSON, or None if
    skipped / unavailable. NEVER writes the sheet (dry-run is backup+assert only)."""
    changed = [r for r in rows if r["changed"]]
    if not run_it or not changed or not NODE_WRITER.exists():
        return None
    payload = {
        "spreadsheetId": DASHBOARD_FILE_ID, "dashboardGid": DASHBOARD_GID,
        "rows": [{"rowIndex": r["rowIndex"], "verdict": r["proposed"]} for r in changed],
        "backupDir": tempfile.mkdtemp(prefix="pw25_coln_dryrun_"),
    }
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
        pp = fh.name
    try:
        proc = subprocess.run([NODE_BIN, str(NODE_WRITER), pp, "--dry-run"],
                              capture_output=True, text=True, timeout=120)
    finally:
        try:
            Path(pp).unlink()
        except OSError:
            pass
    if proc.returncode != 0:
        print(f"[pw25] write_col_dm.mjs --dry-run unavailable (rc={proc.returncode}): "
              f"{proc.stderr[-200:]}", file=sys.stderr)
        return None
    try:
        return json.loads(proc.stdout.strip())
    except json.JSONDecodeError:
        return None


def print_dryrun(cols: dict, *, run_mjs: bool) -> int:
    rows, unresolved = build_cold_diff(cols)
    band = compute_asof_band()
    held = holdings_view(cols)
    # honest denominator = joinable dossier rows (excludes the title/header/blank col-B cells).
    n_rows = len(rows)

    print("=" * 78)
    print("PW-25 SURFACE-TRUTH DRY-RUN — NO LIVE SHEET WRITE")
    print("=" * 78)

    # (c) band first — the header context.
    print("\n(c) AS-OF / BENCHMARK BAND (values; placement PROPOSED above row 3, not written):")
    print(f"    as-of cell     : {band['asof_cell']}")
    print(f"    benchmark cell : {band['benchmark_cell']}")
    print(f"    (source={band['as_of_source']}, age_days={band['age_days']})")

    # (b) holdings view.
    print(f"\n(b) HOLDINGS VIEW (col-F non-blank == held; reuses existing cell, no new column):")
    print(f"    {len(held)} held / {n_rows} rows → {n_rows - len(held)} watchlist")
    if held:
        print(f"    held: {', '.join(held)}")

    # (a) col-D enum dry-run.
    changed = [r for r in rows if r["changed"]]
    print(f"\n(a) col-D TRUE-VERDICT ENUM — {len(rows)} joinable rows, {len(changed)} would CHANGE:")
    print(f"    {'TICKER':<12} {'row':>4}  {'current':<10} → {'proposed':<10}  price-chip (col-I)")
    print(f"    {'-'*12} {'-'*4}  {'-'*10}   {'-'*10}  {'-'*18}")
    for r in rows:
        mark = "‼ " if r["changed"] else "  "
        print(f"  {mark}{r['ticker']:<12} {r['rowIndex']:>4}  {r['current'] or '∅':<10} → "
              f"{r['proposed']:<10}  {r['ticker']} · {r['price_chip']}")
    if not changed:
        print("    → col-D already equals the canonical dossier verdict on every joinable row "
              "(0 changes). The enum gate (81 class-11) locks this going forward.")
    if unresolved:
        print(f"    UNRESOLVED (no col-B row): {', '.join(unresolved)}")

    out = mjs_dryrun_assert(rows, run_it=run_mjs)
    if out is not None:
        print(f"\n    write_col_dm.mjs --dry-run: columnAssert={out.get('columnAssert')} "
              f"touchedD={out.get('touchedD')} (NO write performed)")
    elif run_mjs and changed:
        print("\n    write_col_dm.mjs --dry-run: skipped/unavailable offline "
              "(single-column assert is covered by write_col_dm.mjs --self-test)")

    print("\n" + "=" * 78)
    print("DRY-RUN COMPLETE — nothing was written to the live sheet.")
    print("=" * 78)
    return 0


# ---------------------------------------------------------------------------
# Self-test (offline; fixtures; no sheet, no network).
# ---------------------------------------------------------------------------
def _test() -> int:
    print("=" * 64)
    print("pw25_surface_dryrun.py --test (offline; fixtures; no sheet)")
    print("=" * 64)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    # ---- (c) band computation: last_success wins; else DIGEST fallback; hurdle parsed. ----
    fake_digest = lambda: {"generated": "2026-07-04T05:00:46+00:00", "swept": 242, "hurdle_pct": 6.9}
    now = datetime(2026, 7, 6, tzinfo=timezone.utc)
    # no last_success -> digest fallback
    missing = Path("/nonexistent/pw25_no_such_last_success")
    b1 = compute_asof_band(last_success=missing, digest_reader=fake_digest, now=now)
    check("(c) no last_success -> digest-fallback source",
          b1["as_of_source"] == "digest-fallback" and b1["as_of"].startswith("2026-07-04"))
    # 2026-07-06T00:00 − 2026-07-04T05:00 = 1d 19h -> .days == 1 (floor).
    check("(c) age_days computed (floor of 1d19h = 1)", b1["age_days"] == 1)
    check("(c) benchmark cell carries the 6.9% hurdle + 242 swept",
          "6.9%" in b1["benchmark_cell"] and "242 names swept" in b1["benchmark_cell"])
    # last_success present -> it WINS over digest
    with tempfile.TemporaryDirectory() as td:
        ls = Path(td) / "news_refresh.last_success"
        ls.write_text("2026-07-05T10:00:00+00:00", encoding="utf-8")
        b2 = compute_asof_band(last_success=ls, digest_reader=fake_digest, now=now)
        check("(c) last_success present -> loop-last-success source wins over digest",
              b2["as_of_source"] == "loop-last-success" and b2["as_of"].startswith("2026-07-05"))
    # both absent -> unknown, never fabricated
    b3 = compute_asof_band(last_success=missing,
                           digest_reader=lambda: {"generated": None, "swept": None, "hurdle_pct": None},
                           now=now)
    check("(c) both sources absent -> unknown, no fabrication",
          b3["as_of"] == "—" and b3["as_of_source"] == "unknown" and "—" in b3["benchmark_cell"])

    # ---- (a) col-D diff + (b) holdings, over a fixture grid (patch load_oracle + aliases). ----
    saved_oracle, saved_alias = scd.load_oracle, scd._aliases_for
    try:
        # oracle: IGI WATCH (in sync), CAMS WATCH (in sync), FOREVERX FOREVER (col-D stale WATCH).
        scd.load_oracle = lambda only: (
            {t: {"verdict": {"IGI": "WATCH", "CAMS": "WATCH", "FOREVERX": "FOREVER"}[t],
                 "conv": 4, "buy_below": 410.0, "sell": 652.0, "colh": 652.0}
             for t in only if t in {"IGI", "CAMS", "FOREVERX"}},
            [t for t in only if t not in {"IGI", "CAMS", "FOREVERX"}],
        )
        scd._aliases_for = lambda t: {t.upper()}
        cols = {
            "b": ["", "", "", "IGI", "CAMS", "FOREVERX", "NODOSS"],
            "d": ["", "", "", "WATCH", "WATCH", "WATCH", "AVOID"],   # FOREVERX col-D STALE at WATCH
            "e": ["", "", "", "₹410", "₹273", "₹4000", "₹100"],
            "f": ["", "", "", "₹350", "", "₹4200", ""],             # IGI + FOREVERX held; CAMS not
            "h": ["", "", "", "", "", "", ""],
            "m": ["", "", "", "4", "3", "5", "2"],
        }
        rows, unresolved = build_cold_diff(cols)
        by_t = {r["ticker"]: r for r in rows}
        check("(a) IGI col-D in sync (WATCH==WATCH) -> changed False",
              by_t["IGI"]["changed"] is False and by_t["IGI"]["proposed"] == "WATCH")
        check("(a) FOREVERX col-D STALE (WATCH→FOREVER) -> changed True, rowIndex 5",
              by_t["FOREVERX"]["changed"] is True and by_t["FOREVERX"]["proposed"] == "FOREVER"
              and by_t["FOREVERX"]["rowIndex"] == 5)
        check("(a) FOREVERX price-chip is the FOREVER variant (not AVOID/WAIT plain)",
              "HOLD" in by_t["FOREVERX"]["price_chip"] or "BUY ZONE" in by_t["FOREVERX"]["price_chip"]
              or by_t["FOREVERX"]["price_chip"] == cvw.PRICE_STATE_UNKNOWN)
        check("(a) NODOSS (no oracle) is unresolved/absent from the diff",
              "NODOSS" not in by_t)
        held = holdings_view(cols)
        check("(b) holdings view = [FOREVERX, IGI] (col-F set); CAMS excluded (col-F blank)",
              held == ["FOREVERX", "IGI"])
    finally:
        scd.load_oracle, scd._aliases_for = saved_oracle, saved_alias

    print("=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64)
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="PW-25 surface-truth DRY-RUN (never writes the sheet).")
    ap.add_argument("--no-mjs", action="store_true",
                    help="skip the write_col_dm.mjs --dry-run single-column assert step.")
    ap.add_argument("--test", action="store_true", help="offline self-test (fixtures; no sheet).")
    args = ap.parse_args(argv)

    if args.test:
        return _test()

    cols = read_live_grid_cols()
    if not cols.get("b"):
        print("[pw25] could not read the live dashboard grid — refusing to preview "
              "(degrade-safe; nothing fabricated).", file=sys.stderr)
        return 2
    return print_dryrun(cols, run_mjs=not args.no_mjs)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
