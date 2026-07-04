#!/usr/bin/env python3
"""
sync_deep_value_cells.py — SANCTIONED ticker-keyed reconciler for the grade-derived cells on the
"Buffett-Munger Deep Ranking" tab (gid 508986127). It DRIVES patch_deep_cells.mjs.

WHAT THIS IS / WHY
  The Stage-6 re-rank CARRIES whole Deep rows byte-for-byte (multi_insert_deep.js), so a re-graded
  name keeps STALE Deep cells: the col-D "Lifelong holding potential?" prose (which, for the
  held34-template vintage, embeds verdict/IV/MoS), the col-E buy-below, the col-G sell, and the
  col-I Tier. This driver regenerates those cells DETERMINISTICALLY from the CURRENT dossier
  frontmatter and hands a minimal {ticker,col,value} patch to the audited writer
  patch_deep_cells.mjs (which backs up, asserts an inverted whole-tab-minus-targets checksum, and
  auto-reverts on any anomaly). It NEVER reorders or rebuilds the tab.

SCOPE — deliberately narrow (mirrors the brief's "col-D prose for the stale names"):
  Only rows whose col-D prose is the held34 TEMPLATE ("… — held position under v2 review: …") are
  prose-regenerated (that template embeds the stale verdict/IV/MoS, so it is safe + correct to
  rebuild it from the dossier). Rows with HAND-WRITTEN prose are NEVER prose-rewritten — only their
  stale buy-below/sell/tier value cells may be reconciled (and only if --include-values). A
  genuinely-absent dossier field is skipped (never fabricated).

DETERMINISTIC, NO BRAIN: the prose template is reproduced from run_held34_dossier_batch.py
  (the generator that wrote it) + build_consolidation_companion.deep_row's display formatting.
  The unchanged ROCE/ROE "Returns ~X% on capital." suffix is CARRIED from the existing cell (a
  fundamental that a re-grade does not change), never invented.

SAFETY: DEFAULT = DRY-RUN. A live write needs env DEEP_PATCH_WRITE=1 (passed through to the
  writer). --dry-run forces dry-run. --test runs offline (no sheet).

CLI
  python sync_deep_value_cells.py --only GODREJIND,AWL,TEXRAIL,TATACONSUM            # DRY-RUN
  DEEP_PATCH_WRITE=1 python sync_deep_value_cells.py --only GODREJIND,AWL,TEXRAIL,TATACONSUM
  python sync_deep_value_cells.py --test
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
NODE_BIN = os.environ.get("NODE_BIN", "node")
WRITER = BRIDGE / "patch_deep_cells.mjs"

SPREADSHEET_ID = spreadsheet_id()
DEEP_GID = str(tab_gid("deep"))
DEEP_TAB = "Buffett-Munger Deep Ranking"

# Deep sheet column map (0-based) — pinned against the live header row:
#   D(3)=Lifelong prose  E(4)=Buy-below  F(5)=Live  G(6)=Sell  H(7)=MaxSize  I(8)=Tier
COL_LIFELONG, COL_BUYBELOW, COL_SELL, COL_TIER = 3, 4, 6, 8

HELD34_MARKER = "— held position under v2 review:"
ENV_WRITE_FLAG = "DEEP_PATCH_WRITE"


def _num(s) -> float | None:
    s = str(s if s is not None else "").replace("₹", "").replace(",", "").strip()
    if s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def read_deep_rows() -> dict[str, dict]:
    """Read the Deep tab via a headless node helper → {TICKER: {sheetRow, ncols, idx3,idx4,idx6,idx8}}.
    Returns {} on failure (caller stays dry-run / aborts)."""
    helper = BRIDGE / "_deep_read_for_sync.mjs"
    script = (
        "import { google } from 'googleapis';\n"
        "import { promises as fs } from 'node:fs';\n"
        "import path from 'node:path';\n"
        "const ROOT = path.dirname(new URL(import.meta.url).pathname);\n"
        "const c = JSON.parse(await fs.readFile(path.join(ROOT,'credentials.json'),'utf8'));\n"
        "const auth = new google.auth.OAuth2(c.client_id,c.client_secret);\n"
        "auth.setCredentials({refresh_token:c.refresh_token});\n"
        "const sheets = google.sheets({version:'v4',auth});\n"
        f"const SS={SPREADSHEET_ID!r};\n"
        f"const TAB={DEEP_TAB!r};\n"
        "const r = await sheets.spreadsheets.values.get({spreadsheetId:SS,range:`'${TAB}'!A2:W400`,valueRenderOption:'UNFORMATTED_VALUE'});\n"
        "const raw = r.data.values||[];\n"
        "const out={};\n"
        "raw.forEach((x,i)=>{ if(!x.length||!/^\\d+$/.test(String(x[0])))return; const tk=String(x[1]||'').toUpperCase().trim(); if(!tk)return; out[tk]={sheetRow:i+2,ncols:x.length,idx3:String(x[3]||''),idx4:String(x[4]??''),idx6:String(x[6]??''),idx8:String(x[8]??'')}; });\n"
        "process.stdout.write(JSON.stringify(out));\n"
    )
    try:
        helper.write_text(script, encoding="utf-8")
        proc = subprocess.run([NODE_BIN, str(helper)], cwd=str(BRIDGE), capture_output=True,
                              text=True, timeout=120)
    finally:
        try:
            helper.unlink()
        except OSError:
            pass
    if proc.returncode != 0:
        print(f"[sync_deep] Deep read failed rc={proc.returncode}: {proc.stderr}", file=sys.stderr)
        return {}
    try:
        return json.loads(proc.stdout.strip())
    except json.JSONDecodeError:
        print(f"[sync_deep] Deep read unparseable: {proc.stdout!r}", file=sys.stderr)
        return {}


def regen_lifelong(prev_prose: str, *, company: str, verdict: str, conv: int,
                   live: float | None, iv_base: float, mos: float, req: int) -> str:
    """Regenerate the held34-template lifelong cell from CURRENT dossier values, reproducing
    run_held34_dossier_batch.py's exact text + build_consolidation_companion.deep_row's
    'Not a FOREVER candidate at conviction {conv}/5. ' prefix. The unchanged 'Returns ~X% on
    capital.' suffix (a fundamental ROCE/ROE) is CARRIED verbatim from the previous cell — never
    fabricated. If live price is unknown, the previous live figure is carried."""
    # carry the "Returns ~X% on capital." suffix verbatim (unchanged fundamental).
    m_ret = re.search(r"(Returns ~[\d.]+% on capital\.)", prev_prose)
    ret_suffix = (" " + m_ret.group(1)) if m_ret else ""
    # carry the previous live figure if we have no current price (never invent a price).
    if live is None:
        m_live = re.search(r"live ~₹([\d,]+(?:\.\d+)?)", prev_prose)
        live = _num(m_live.group(1)) if m_live else 0.0
    thesis = (
        f"{company} — held position under v2 review: {verdict} at conv {conv}/5; "
        f"live ~₹{live:.0f}, base IV ~₹{int(round(iv_base))}, MoS {mos:+.1f}% vs required {req}%."
    )
    return f"Not a FOREVER candidate at conviction {conv}/5. {thesis}{ret_suffix}"


def sell_display(verdict: str, sell_target: float) -> str:
    """deep_row()'s sell display: 'DON'T SELL (lifelong hold thesis)' for FOREVER/COMPOUND,
    else '₹{sell:,.0f}' (or '—' when absent)."""
    if verdict in ("FOREVER", "COMPOUND"):
        return "DON'T SELL (lifelong hold thesis)"
    return f"₹{sell_target:,.0f}" if sell_target else "—"


def build_cells(only: set[str], deep: dict[str, dict], *, include_values: bool) -> tuple[list[dict], list[str]]:
    """Build the minimal {ticker,col,value} patch list for the requested tickers. Returns
    (cells, notes). Only emits a cell when the live value DIFFERS from the dossier-derived one."""
    sys.path.insert(0, str(SCRIPT_DIR))
    from dossier_fm import (parse_frontmatter, get_verdict, get_conviction, get_mos,
                            get_iv_triple, parse_float, required_mos, load_all_dossiers)

    # DOSSIER RESOLUTION (alias-aware — mirrors sync_col_dm.load_oracle / the 81 auditor): a
    # requested ticker resolves via stem (fast path) OR FRONTMATTER ticker (load_all_dossiers,
    # so UNICOMMERCE.md with `ticker: UNIECOM` resolves) OR a live-label→canonical alias
    # (build_dossier_authority().by_alias, so ZOMATO→ETERNAL). Without this, a Deep row whose
    # dossier is filed under a non-matching stem/alias is wrongly skipped as "no dossier".
    all_d = load_all_dossiers()  # {FRONTMATTER ticker: (path, fm, text)}
    by_alias: dict[str, str] = {}
    try:  # same alias authority build_consolidation_publish + 82 use — one convention, not two.
        from build_sweep_universe import build_dossier_authority
        by_alias = build_dossier_authority(DOSSIER_DIR).get("by_alias", {}) or {}
    except Exception as exc:  # noqa: BLE001 — alias-map failure must NOT crash the sync.
        print(f"[sync_deep] note: alias authority unavailable ({exc}); "
              f"stem/frontmatter resolution only.", file=sys.stderr)

    cells: list[dict] = []
    notes: list[str] = []
    for t in sorted(only):
        row = deep.get(t)
        if not row:
            notes.append(f"{t}: not on the Deep tab (skipped)")
            continue
        fp = DOSSIER_DIR / f"{t}.md"
        if fp.exists():
            text = fp.read_text(encoding="utf-8", errors="ignore")
            fm = parse_frontmatter(text)
        else:
            rec = all_d.get(t.upper())
            if rec is None:
                canon = by_alias.get(t.upper())   # live label may be an alias → canonical dossier
                if canon:
                    rec = all_d.get(canon)
            if rec is None:
                notes.append(f"{t}: no dossier (skipped)")
                continue
            _fp, fm, text = rec
        verdict = get_verdict(fm) or "WATCH"
        conv = get_conviction(fm)
        mos = get_mos(fm)
        _lo, iv_base, iv_high = get_iv_triple(fm, text)
        bb = parse_float(fm.get("buy_below"))
        sell_target = parse_float(fm.get("sell_target")) or iv_high or iv_base or 0
        live = parse_float(fm.get("current_price"))
        company = fm.get("company") or t
        req = int(parse_float(fm.get("required_mos_pct")) or required_mos(conv))

        is_held34 = HELD34_MARKER in row["idx3"]

        # --- col-D lifelong prose (ONLY for held34-template rows) ---
        if is_held34:
            new_prose = regen_lifelong(row["idx3"], company=company, verdict=verdict, conv=conv,
                                       live=live, iv_base=iv_base, mos=mos, req=req)
            if new_prose.strip() != row["idx3"].strip():
                cells.append({"ticker": t, "col": COL_LIFELONG, "value": new_prose})
        else:
            notes.append(f"{t}: hand-written lifelong prose — NOT regenerated (only value cells)")

        if not include_values:
            continue

        # --- col-E buy-below --- (only if dossier has buy_below)
        if bb is not None and bb > 0:
            live_bb = _num(row["idx4"])
            if live_bb is None or int(round(live_bb)) != int(round(bb)):
                cells.append({"ticker": t, "col": COL_BUYBELOW, "value": f"₹{bb:,.0f}"})
        # --- col-G sell ---
        want_sell = sell_display(verdict, sell_target)
        if verdict in ("FOREVER", "COMPOUND"):
            differs = "DON" not in row["idx6"].upper()
        else:
            live_sell = _num(row["idx6"])
            differs = (sell_target > 0) and (live_sell is None or int(round(live_sell)) != int(round(sell_target)))
        if differs:
            cells.append({"ticker": t, "col": COL_SELL, "value": want_sell})
        # --- col-I tier (verdict word) ---
        if row["idx8"].strip().upper() != verdict.upper():
            cells.append({"ticker": t, "col": COL_TIER, "value": verdict})

    return cells, notes


def call_writer(cells: list[dict], backup_dir: Path, dry_run: bool) -> dict:
    if not WRITER.exists():
        raise RuntimeError(f"Deep patch writer not found at {WRITER}")
    payload = {"spreadsheetId": SPREADSHEET_ID, "deepGid": DEEP_GID, "cells": cells,
               "backupDir": str(backup_dir)}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
        pp = fh.name
    cmd = [NODE_BIN, str(WRITER), pp]
    if dry_run:
        cmd.append("--dry-run")
    try:
        proc = subprocess.run(cmd, cwd=str(BRIDGE), capture_output=True, text=True, timeout=240)
    finally:
        try:
            os.unlink(pp)
        except OSError:
            pass
    if proc.returncode != 0:
        raise RuntimeError(f"Deep writer failed rc={proc.returncode}.\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}")
    out = json.loads(proc.stdout.strip().splitlines()[-1] if not dry_run else proc.stdout.strip())
    if not dry_run and (not out.get("wrote") or out.get("nonTargetUnchanged") is not True):
        raise RuntimeError(f"Deep writer did not confirm a safe write: {out!r}\nSTDERR:{proc.stderr}")
    return out


def run(*, only: set[str], do_write: bool, include_values: bool) -> int:
    deep = read_deep_rows()
    if not deep:
        print("[sync_deep] could not read the Deep tab — STOP (never write blind).", file=sys.stderr)
        return 1
    cells, notes = build_cells(only, deep, include_values=include_values)
    for n in notes:
        print(f"[sync_deep] note: {n}")
    if not cells:
        print("[sync_deep] nothing to patch — every requested Deep cell already matches the dossier.")
        return 0
    print(f"\n[sync_deep] {len(cells)} Deep cell(s) to patch:")
    COLNAME = {COL_LIFELONG: "D/lifelong", COL_BUYBELOW: "E/buy-below", COL_SELL: "G/sell", COL_TIER: "I/tier"}
    for c in cells:
        v = c["value"]
        disp = (v[:70] + "…") if isinstance(v, str) and len(v) > 70 else v
        print(f"    - {c['ticker']:<12} {COLNAME.get(c['col'], c['col']):<12} = {disp}")

    env_armed = os.environ.get(ENV_WRITE_FLAG) == "1"
    dry_run = not (do_write and env_armed)
    backup_dir = REPO_ROOT / "data" / "state" / "deep_patch_backups" / "sync"
    print(f"\n[sync_deep] {'LIVE WRITE' if not dry_run else 'DRY-RUN'} "
          f"({ENV_WRITE_FLAG}={'1' if env_armed else 'unset'})")
    out = call_writer(cells, backup_dir, dry_run)
    print("[sync_deep] writer result:")
    print(json.dumps(out, indent=2, ensure_ascii=False))
    print("[sync_deep] DRY-RUN complete — NO live write." if dry_run
          else "[sync_deep] LIVE write complete (writer confirmed targeted-only change).")
    return 0


# ---------------------------------------------------------------------------
def test_mode() -> int:
    print("=" * 64)
    print("sync_deep_value_cells.py --test  (offline; no live sheet)")
    print("=" * 64)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    # regen_lifelong reproduces the held34 template with current values + carries the ROCE suffix.
    prev = ("Not a FOREVER candidate at conviction 1/5. Godrej Industries Ltd — held position "
            "under v2 review: AVOID at conv 1/5; live ~₹1122, base IV ~₹786, MoS -42.8% vs "
            "required 55%. Returns ~7.0% on capital.")
    new = regen_lifelong(prev, company="Godrej Industries Ltd", verdict="WATCH", conv=1,
                         live=1160.7, iv_base=1232, mos=5.8, req=55)
    check("regen embeds WATCH + ₹1232 + +5.8% (GODREJIND target)",
          "WATCH at conv 1/5" in new and "base IV ~₹1232" in new and "MoS +5.8%" in new)
    check("regen carries the unchanged 'Returns ~7.0% on capital.' suffix (not fabricated)",
          "Returns ~7.0% on capital." in new)
    check("regen drops the stale AVOID / ₹786 / -42.8%",
          "AVOID" not in new and "786" not in new and "-42.8" not in new)
    check("regen keeps the 'Not a FOREVER candidate at conviction 1/5.' prefix",
          new.startswith("Not a FOREVER candidate at conviction 1/5."))

    # sell_display
    check("sell_display WATCH numeric -> ₹1,421", sell_display("WATCH", 1421) == "₹1,421")
    check("sell_display FOREVER -> DON'T SELL", sell_display("FOREVER", 9000) == "DON'T SELL (lifelong hold thesis)")
    check("sell_display COMPOUND -> DON'T SELL", "DON'T SELL" in sell_display("COMPOUND", 0))

    # build_cells minimal-diff against a synthetic Deep grid + temp dossiers.
    # build_cells now resolves dossiers via dossier_fm.load_all_dossiers() (frontmatter-ticker
    # index) too, so the test must point dossier_fm.DOSSIER_DIR at the temp dir as well (not just
    # the local one) — mirrors sync_col_dm.test_mode.
    sys.path.insert(0, str(SCRIPT_DIR))
    import dossier_fm as _dfm
    global DOSSIER_DIR
    saved = DOSSIER_DIR
    saved_dfm_dir = _dfm.DOSSIER_DIR
    with tempfile.TemporaryDirectory() as td:
        DOSSIER_DIR = Path(td)
        _dfm.DOSSIER_DIR = Path(td)
        (DOSSIER_DIR / "GODREJIND.md").write_text(
            "---\nticker: GODREJIND\ncompany: Godrej Industries Ltd\nverdict: WATCH\nverdict_v2: WATCH\n"
            "conviction_level: 1\niv_base: 1232\niv_high: 1421\nbuy_below: 554\nsell_target: 1421\n"
            "current_price: 1160.7\nmargin_of_safety_pct: 5.8\nrequired_mos_pct: 55\n---\nb\n",
            encoding="utf-8")
        (DOSSIER_DIR / "HANDWR.md").write_text(
            "---\nticker: HANDWR\ncompany: Hand Co\nverdict: AVOID\nverdict_v2: AVOID\n"
            "conviction_level: 2\niv_base: 100\niv_high: 130\nbuy_below: 40\nsell_target: 130\n"
            "current_price: 90\nmargin_of_safety_pct: -10\nrequired_mos_pct: 40\n---\nb\n",
            encoding="utf-8")
        # FILENAME stem ≠ frontmatter ticker (UNICOMMERCE.md whose ticker is UNIECOM) — build_cells
        # must resolve it by frontmatter ticker via load_all_dossiers (the UNIECOM gap), not skip it.
        (DOSSIER_DIR / "UNICOMMERCE.md").write_text(
            "---\nticker: UNIECOM\ncompany: Unicommerce eSolutions Ltd\nverdict: WATCH\n"
            "verdict_v2: WATCH\nconviction_level: 3\niv_base: 300\niv_high: 365\nbuy_below: 132\n"
            "sell_target: 365\ncurrent_price: 150\nmargin_of_safety_pct: -10\nrequired_mos_pct: 25\n"
            "---\nb\n", encoding="utf-8")
        # canonical dossier ETERNAL whose live Deep label is the ALIAS ZOMATO — build_cells must
        # resolve ZOMATO→ETERNAL via build_dossier_authority().by_alias (stubbed below).
        (DOSSIER_DIR / "ETERNAL.md").write_text(
            "---\nticker: ETERNAL\ncompany: Eternal Ltd\nverdict: AVOID\nverdict_v2: AVOID\n"
            "conviction_level: 2\niv_base: 200\niv_high: 240\nbuy_below: 90\nsell_target: 240\n"
            "current_price: 260\nmargin_of_safety_pct: -30\nrequired_mos_pct: 40\n---\nb\n",
            encoding="utf-8")
        deep = {
            "GODREJIND": {"sheetRow": 113, "ncols": 16,
                          "idx3": prev, "idx4": "₹354", "idx6": "₹1,061", "idx8": "AVOID"},
            "HANDWR": {"sheetRow": 50, "ncols": 23,
                       "idx3": "Hand-written analysis: durable brand but sub-WACC returns.",
                       "idx4": "₹50", "idx6": "₹120", "idx8": "WATCH"},
            "UNIECOM": {"sheetRow": 60, "ncols": 16,
                        "idx3": "Hand-written: omnichannel SaaS, thin moat.",
                        "idx4": "₹100", "idx6": "₹300", "idx8": "AVOID"},
            "ZOMATO": {"sheetRow": 70, "ncols": 16,
                       "idx3": "Hand-written: food-delivery duopoly, rich price.",
                       "idx4": "₹50", "idx6": "₹200", "idx8": "WATCH"},
        }
        cells, notes = build_cells({"GODREJIND", "HANDWR", "UNIECOM"}, deep, include_values=True)
        bycol = {(c["ticker"], c["col"]): c["value"] for c in cells}
        check("GODREJIND lifelong (col3) regenerated", ("GODREJIND", COL_LIFELONG) in bycol
              and "WATCH at conv 1/5" in bycol[("GODREJIND", COL_LIFELONG)])
        check("GODREJIND buy-below (col4) -> ₹554", bycol.get(("GODREJIND", COL_BUYBELOW)) == "₹554")
        check("GODREJIND sell (col6) -> ₹1,421", bycol.get(("GODREJIND", COL_SELL)) == "₹1,421")
        check("GODREJIND tier (col8) -> WATCH", bycol.get(("GODREJIND", COL_TIER)) == "WATCH")
        check("HANDWR lifelong NOT regenerated (hand-written prose preserved)",
              ("HANDWR", COL_LIFELONG) not in bycol
              and any("HANDWR" in n and "NOT regenerated" in n for n in notes))
        check("HANDWR value cells still reconciled (buy-below ₹50->₹40, sell ₹120->₹130, tier WATCH->AVOID)",
              bycol.get(("HANDWR", COL_BUYBELOW)) == "₹40"
              and bycol.get(("HANDWR", COL_SELL)) == "₹130"
              and bycol.get(("HANDWR", COL_TIER)) == "AVOID")
        # FRONTMATTER-ticker path: requesting UNIECOM resolves UNICOMMERCE.md (stem≠ticker) and
        # reconciles its value cells instead of skipping with a "no dossier" note.
        check("UNIECOM resolves via FRONTMATTER ticker from UNICOMMERCE.md (stem≠ticker), not skipped",
              not any("UNIECOM" in n and "no dossier" in n for n in notes)
              and bycol.get(("UNIECOM", COL_BUYBELOW)) == "₹132"
              and bycol.get(("UNIECOM", COL_SELL)) == "₹365"
              and bycol.get(("UNIECOM", COL_TIER)) == "WATCH")

        # ALIAS path: ZOMATO (live Deep label) → ETERNAL (canonical dossier) via build_dossier_
        # authority().by_alias. Stub that authority so the offline test exercises the alias branch
        # without importing the real build_sweep_universe.
        import build_sweep_universe as _bsu
        _saved_auth = _bsu.build_dossier_authority
        _bsu.build_dossier_authority = lambda *_a, **_k: {"by_alias": {"ZOMATO": "ETERNAL"}}
        try:
            cells_z, notes_z = build_cells({"ZOMATO"}, deep, include_values=True)
        finally:
            _bsu.build_dossier_authority = _saved_auth
        byz = {(c["ticker"], c["col"]): c["value"] for c in cells_z}
        check("ZOMATO resolves to ETERNAL.md via by_alias; emits cells keyed by live label ZOMATO",
              not any("ZOMATO" in n and "no dossier" in n for n in notes_z)
              and byz.get(("ZOMATO", COL_BUYBELOW)) == "₹90"
              and byz.get(("ZOMATO", COL_SELL)) == "₹240"
              and byz.get(("ZOMATO", COL_TIER)) == "AVOID")

        # minimal diff: an already-in-sync row emits nothing.
        deep_clean = {"GODREJIND": {"sheetRow": 113, "ncols": 16,
                                    "idx3": regen_lifelong(prev, company="Godrej Industries Ltd",
                                                           verdict="WATCH", conv=1, live=1160.7,
                                                           iv_base=1232, mos=5.8, req=55),
                                    "idx4": "₹554", "idx6": "₹1,421", "idx8": "WATCH"}}
        cells2, _ = build_cells({"GODREJIND"}, deep_clean, include_values=True)
        check("already-in-sync GODREJIND emits NO cells (minimal diff)", cells2 == [])
    DOSSIER_DIR = saved
    _dfm.DOSSIER_DIR = saved_dfm_dir

    print("=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64)
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Sanctioned ticker-keyed Deep-tab grade-cell reconciler.")
    ap.add_argument("--only", action="append", default=[], help="tickers (repeatable or csv). REQUIRED.")
    ap.add_argument("--dry-run", action="store_true", help="force dry-run even if DEEP_PATCH_WRITE=1.")
    ap.add_argument("--no-values", action="store_true",
                    help="patch ONLY the col-D lifelong prose, not buy-below/sell/tier value cells.")
    ap.add_argument("--test", action="store_true", help="offline self-test (no sheet).")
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
        print("[sync_deep] --only <TICKER[,...]> is required.", file=sys.stderr)
        return 2
    return run(only=only, do_write=not args.dry_run, include_values=not args.no_values)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
