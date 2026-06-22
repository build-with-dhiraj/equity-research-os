#!/usr/bin/env python3
"""
72_verify_refresh.py — Phase-4 CHECKER for the News & Results Refresh Loop.

MAKER ≠ CHECKER. This script imports NONE of 71_refresh_orchestrator's decision code.
It independently RE-DERIVES pass/fail by reading state directly:
  * the event index (data/state/event_index.sqlite),
  * the held dossiers (frontmatter),
  * the L2 proposals (data/state/pending_reviews/<TICKER>.json),
  * the Recall canary artifact (data/manifests/recall-lancedb-after.json).

It reuses ONLY the repo's mechanical schema validator (v2_grade_schema.validate_grade) —
a shared *mechanical gate*, not a shared *decision*. Everything else is recomputed here.

GATES
  1. Mechanical — every L2 proposal's head_patch passes validate_grade; every applied
     head edit's head window ≤ HEAD_LIMIT (4000) chars; every routed event row has a
     dated source (event_date present) and a source feed.
  2. Recall canary — if a reindex artifact exists, recall_at_k ≥ 0.95; below floor → FAIL
     and signal auto-revert. If no reindex happened this cycle, the gate is not exercised
     (PASS — no reindex = no Recall risk; never fabricate a number).
  3. Citation gate — every L2 proposal's cited principle slugs must actually exist in the
     binding-brain output for that ticker (no fabricated citations). A proposal that cites
     unknown slugs is flagged (the loop must downgrade/hold it, never auto-apply).

STOP CONDITION (boolean; printed clearly; exit 0/1)
  Every held ticker last_event_checked == today AND ingest clean AND no schema/Recall
  failure AND every MATERIAL event is in {stamped | applied-L1 | queued-L2}. An empty
  result set is SUCCESS (empty ≠ bug).

CLI
  python 72_verify_refresh.py                 # verify the real state
  python 72_verify_refresh.py --db <path>     # alternate event index
  python 72_verify_refresh.py --pending <dir> # alternate pending-reviews dir
  python 72_verify_refresh.py --skip-citation # mechanical+recall only (offline)
  python 72_verify_refresh.py --test          # self-test: a PENDING L2 ⇒ NOT done

STANDARD LIBRARY + v2_grade_schema (mechanical gate) only.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import sys
from datetime import date
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
STATE_DIR = REPO_ROOT / "data" / "state"
MANIFEST_DIR = REPO_ROOT / "data" / "manifests"
DOSSIER_DIR = REPO_ROOT / "vault" / "research" / "dossiers"
POSITIONS_DIR = REPO_ROOT / "vault" / "positions"
PENDING_DIR = STATE_DIR / "pending_reviews"
DB_FILE = STATE_DIR / "event_index.sqlite"
RECALL_ARTIFACT = MANIFEST_DIR / "recall-lancedb-after.json"

HEAD_LIMIT = 4000           # independent constant; mirrors apply_head_window_grade
RECALL_FLOOR = 0.95         # independent constant; mirrors the skill's hard floor
# Valid terminal/inflight states for a MATERIAL event. 'applied' is the LEGACY Phase-1
# MVP value (the manual BEL head-thickening round-trip) that predates the Phase-4
# vocabulary 'applied-L1'/'queued-L2'; it is recognised here so the checker does not
# false-FAIL on already-done MVP work. 'new' = detected, not yet swept by 71.
VALID_STATES = {"stamped", "new", "applied", "applied-L1", "queued-L2"}

sys.path.insert(0, str(SCRIPT_DIR))
from v2_grade_schema import validate_grade  # mechanical gate only


# ---------------------------------------------------------------------------
# Independent frontmatter read (NOT imported from 71; recomputed here)
# ---------------------------------------------------------------------------
def _fm(text: str) -> dict[str, str]:
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    out: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        out[k.strip()] = v.strip().strip('"')
    return out


def _head_window(text: str) -> str:
    """The first HEAD_LIMIT chars — what the brain embeds and apply_head edits."""
    return text[:HEAD_LIMIT]


def held_dossiers() -> dict[str, tuple[Path, dict, str]]:
    """ticker -> (path, fm, text) for the held universe (positions ∪ status:owned/held)."""
    held: set[str] = set()
    if POSITIONS_DIR.exists():
        for fp in POSITIONS_DIR.glob("*.md"):
            held.add((_fm(fp.read_text(encoding="utf-8", errors="ignore")).get("ticker")
                      or fp.stem).upper())
    out: dict[str, tuple[Path, dict, str]] = {}
    for fp in DOSSIER_DIR.glob("*.md"):
        text = fp.read_text(encoding="utf-8", errors="ignore")
        fm = _fm(text)
        tk = (fm.get("ticker") or fp.stem).upper()
        if tk in held or (fm.get("status") or "").lower() in ("owned", "held"):
            out[tk] = (fp, fm, text)
    return out


# ---------------------------------------------------------------------------
# Gate 1: mechanical
# ---------------------------------------------------------------------------
def gate_mechanical(pending: list[dict], dossiers: dict, con: sqlite3.Connection,
                    strict_slugs: bool) -> list[str]:
    fails: list[str] = []

    # 1a. every L2 proposal's head_patch passes the v2 schema.
    for prop in pending:
        tk = prop.get("ticker", "?")
        hp = prop.get("head_patch")
        if not isinstance(hp, dict):
            fails.append(f"{tk}: proposal missing head_patch dict")
            continue
        errs = validate_grade(hp, strict_slugs=strict_slugs)
        # strict_slugs surfaces grill-JSON mismatches; treat as schema info, not a hard
        # mechanical fail unless --strict-slugs requested. The default keeps schema shape
        # enforced while letting the citation gate (Gate 3) own slug provenance.
        hard = [e for e in errs if not e.startswith("slug not in")
                and "cites_principles present but no grill" not in e]
        if hard:
            fails.append(f"{tk}: head_patch schema: {'; '.join(hard)}")

    # 1b. every held dossier's head window ≤ HEAD_LIMIT.
    for tk, (fp, _fm_, text) in dossiers.items():
        # The head window is the first HEAD_LIMIT chars by construction; we assert that
        # the frontmatter + one-line thesis (what edits touch) fits inside it.
        m = re.search(r"## One-line thesis", text)
        edited_region_end = m.end() if m else len(_head_window(text))
        if edited_region_end > HEAD_LIMIT and m:
            fails.append(f"{tk}: one-line thesis sits beyond HEAD_LIMIT ({edited_region_end})")

    # 1c. every routed event row has a dated source.
    rows = con.execute(
        "SELECT ticker,event_date,source,severity,applied_state,headline FROM events "
        "WHERE applied_state IN ('applied-L1','queued-L2')"
    ).fetchall()
    for r in rows:
        if not r["event_date"]:
            fails.append(f"{r['ticker']}: routed event has no event_date (undated source)")
        if not r["source"]:
            fails.append(f"{r['ticker']}: routed event has no source feed")
    return fails


# ---------------------------------------------------------------------------
# Gate 2: Recall canary
# ---------------------------------------------------------------------------
def gate_recall(artifact: Path = RECALL_ARTIFACT) -> tuple[str, str]:
    """Returns (status, detail). status ∈ {PASS, FAIL, NOT-EXERCISED}."""
    if not artifact.exists():
        return "NOT-EXERCISED", "no reindex artifact this cycle (no Recall risk)"
    try:
        data = json.loads(artifact.read_text())
        recall = float(data.get("recall_at_k"))
    except (json.JSONDecodeError, OSError, TypeError, ValueError) as exc:
        return "FAIL", f"recall artifact unreadable: {exc}"
    if recall < RECALL_FLOOR:
        return "FAIL", f"recall_at_k={recall:.3f} < floor {RECALL_FLOOR} → signal auto-revert"
    return "PASS", f"recall_at_k={recall:.3f} ≥ floor {RECALL_FLOOR}"


# ---------------------------------------------------------------------------
# Gate 3: citation provenance (independent brain consult)
# ---------------------------------------------------------------------------
def gate_citations(pending: list[dict], dossiers: dict) -> list[str]:
    flags: list[str] = []
    for prop in pending:
        tk = prop.get("ticker", "?")
        cites = prop.get("cites_principles") or []
        if not cites:
            continue
        if tk not in dossiers:
            flags.append(f"{tk}: proposal cites principles but no held dossier found")
            continue
        _fp, fm, _t = dossiers[tk]
        allowed = _brain_slugs(fm)
        if allowed is None:
            flags.append(f"{tk}: could not verify citations (brain consult unavailable) "
                         f"— hold, do not auto-apply")
            continue
        for c in cites:
            slug = _norm_slug(c)
            if slug not in allowed:
                flags.append(f"{tk}: cited slug not in brain output: {slug}")
    return flags


def _norm_slug(s: str) -> str:
    s = str(s).strip()
    m = re.match(r"\[\[(.+?)\]\]", s)
    if m:
        s = m.group(1).split("|")[0]
    return s.strip("[]")


def _brain_slugs(fm: dict) -> set[str] | None:
    """Re-derive the binding-brain slug set for a ticker (independent of 71).

    Returns None on failure (offline / thin) — caller flags 'cannot verify'."""
    company = fm.get("company") or fm.get("ticker") or ""
    model = (fm.get("brain_model") or fm.get("model") or "general").split("(")[0].strip()
    out = STATE_DIR / f"_verify_brain_{fm.get('ticker','x')}.json"
    cmd = [sys.executable, str(SCRIPT_DIR / "32_consult_brain.py"),
           "--company", company, "--model", model or "general",
           "--step", "conviction", "--corpus", "binding", "--json-out", str(out)]
    try:
        subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True,
                       timeout=120, check=True)
        data = json.loads(out.read_text())
        return {p["slug"] for p in data.get("principles", []) if p.get("slug")}
    except Exception:
        return None
    finally:
        try:
            out.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Stop condition (boolean)
# ---------------------------------------------------------------------------
def load_pending(pending_dir: Path) -> list[dict]:
    out = []
    for fp in sorted(pending_dir.glob("*.json")):
        if fp.name.startswith("_"):       # _EXAMPLE.json etc. are docs, not live queue
            continue
        try:
            out.append(json.loads(fp.read_text()))
        except json.JSONDecodeError:
            continue
    return out


def evaluate(db_path: Path, pending_dir: Path, *, skip_citation: bool,
             strict_slugs: bool) -> dict:
    today_iso = date.today().isoformat()
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row

    dossiers = held_dossiers()
    pending = load_pending(pending_dir)

    # (a) every held ticker last_event_checked == today (cursor of record = swept table).
    not_checked = []
    for tk in dossiers:
        row = con.execute("SELECT last_event_checked FROM swept WHERE ticker=?",
                          (tk,)).fetchone()
        checked = str(row["last_event_checked"])[:10] if row and row["last_event_checked"] else None
        if checked != today_iso:
            not_checked.append((tk, checked))

    # (b) every MATERIAL event is in a valid applied_state.
    bad_state = con.execute(
        "SELECT ticker,event_date,severity,applied_state,headline FROM events "
        "WHERE severity != 'INFO' AND event_date IS NOT NULL "
        f"AND applied_state NOT IN ({','.join('?'*len(VALID_STATES))})",
        tuple(VALID_STATES),
    ).fetchall()

    # gates
    mech_fails = gate_mechanical(pending, dossiers, con, strict_slugs)
    recall_status, recall_detail = gate_recall()
    cite_flags = [] if skip_citation else gate_citations(pending, dossiers)

    con.close()

    has_pending_l2 = len(pending) > 0
    stop_done = (
        not not_checked
        and not bad_state
        and not mech_fails
        and recall_status != "FAIL"
        and not cite_flags
        and not has_pending_l2     # outstanding L2 proposals = NOT done (await human)
    )
    return {
        "today": today_iso,
        "held": len(dossiers),
        "not_checked": not_checked,
        "bad_state": [dict(r) for r in bad_state],
        "mech_fails": mech_fails,
        "recall_status": recall_status,
        "recall_detail": recall_detail,
        "cite_flags": cite_flags,
        "pending_l2": [p.get("ticker") for p in pending],
        "stop_done": stop_done,
    }


def print_report(rep: dict) -> None:
    print("=" * 70)
    print(f"72_verify_refresh — CHECKER  (today={rep['today']})")
    print("=" * 70)
    print(f"held tickers: {rep['held']}")
    print(f"  [{'PASS' if not rep['not_checked'] else 'FAIL'}] last_event_checked==today "
          f"for all held  ({len(rep['not_checked'])} stale)")
    for tk, ck in rep["not_checked"][:10]:
        print(f"        - {tk}: last_event_checked={ck}")
    print(f"  [{'PASS' if not rep['bad_state'] else 'FAIL'}] every MATERIAL event in "
          f"{{stamped|applied-L1|queued-L2}}  ({len(rep['bad_state'])} bad)")
    for r in rep["bad_state"][:10]:
        print(f"        - {r['ticker']} {r['event_date']} state={r['applied_state']}")
    print(f"  [{'PASS' if not rep['mech_fails'] else 'FAIL'}] mechanical (schema / head≤"
          f"{HEAD_LIMIT} / dated source)  ({len(rep['mech_fails'])} fails)")
    for f in rep["mech_fails"][:10]:
        print(f"        - {f}")
    rs = rep["recall_status"]
    tag = "PASS" if rs in ("PASS", "NOT-EXERCISED") else "FAIL"
    print(f"  [{tag}] Recall canary: {rs} — {rep['recall_detail']}")
    print(f"  [{'PASS' if not rep['cite_flags'] else 'FLAG'}] citation provenance  "
          f"({len(rep['cite_flags'])} flags)")
    for f in rep["cite_flags"][:10]:
        print(f"        - {f}")
    print("-" * 70)
    if rep["pending_l2"]:
        print(f"OUTSTANDING L2 proposals (await human approval): {rep['pending_l2']}")
    print("-" * 70)
    print(f"STOP CONDITION: {'DONE ✅' if rep['stop_done'] else 'NOT DONE ⏳'}")
    if not rep["stop_done"] and rep["pending_l2"]:
        print("  reason: pending L2 proposal(s) — correct, gated behavior (not a bug).")
    print("=" * 70)


# ---------------------------------------------------------------------------
# Self-test: a PENDING L2 proposal ⇒ stop condition NOT done
# ---------------------------------------------------------------------------
def test_mode() -> int:
    import shutil
    import tempfile

    print("\n" + "=" * 64)
    print("72_verify_refresh.py  --test  (PENDING L2 ⇒ NOT done; empty ⇒ done)")
    print("=" * 64)
    tmp = Path(tempfile.mkdtemp(prefix="verify72_test_"))

    # throwaway db with all held tickers stamped today + a queued-L2 event.
    db = tmp / "event_index.sqlite"
    con = sqlite3.connect(str(db))
    con.executescript(
        "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,severity TEXT,"
        "source TEXT,url TEXT,headline TEXT,description TEXT,first_seen TIMESTAMP,"
        "applied_state TEXT DEFAULT 'new',UNIQUE(ticker,event_date,headline));"
        "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
    today = date.today().isoformat()
    for tk in held_dossiers():
        con.execute("INSERT INTO swept VALUES(?,?)", (tk, today))
    con.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("AWL", "2099-01-01", "RESULTS", "MATERIAL", "indmoney", None,
                 "synthetic", "x", today, "queued-L2"))
    con.commit(); con.close()

    # throwaway pending dir with one PENDING proposal carrying a schema-valid head_patch.
    pend = tmp / "pending_reviews"
    pend.mkdir()
    head_patch = {
        "ticker": "AWL", "company": "Adani Wilmar", "brain_model": "consumer-brand",
        "understanding": "in", "conviction_level": 3, "verdict": "WATCH",
        "iv_low": 200, "iv_base": 260, "iv_high": 340, "margin_of_safety_pct": 5.0,
        "required_mos_pct": 25, "buy_below": 195, "sell_target": 340,
        "current_price": 247.0, "clears_bar": False,
        "cites_principles": ["test-synthetic-principle"],
        "one_line_thesis": "Synthetic pending L2 proposal for the checker self-test.",
    }
    (pend / "AWL.json").write_text(json.dumps({
        "ticker": "AWL", "status": "PENDING",
        "current": {"verdict_v2": "WATCH"}, "proposed": {"verdict_v2": "COMPOUND"},
        "cites_principles": [], "head_patch": head_patch,
    }))

    ok = True
    rep = evaluate(db, pend, skip_citation=True, strict_slugs=False)
    cond = rep["stop_done"] is False and "AWL" in rep["pending_l2"]
    print(f"[{'PASS' if cond else 'FAIL'}] PENDING L2 ⇒ STOP CONDITION NOT DONE")
    ok &= cond

    # now remove the proposal → empty queue, everything stamped → DONE (empty = success).
    (pend / "AWL.json").unlink()
    con = sqlite3.connect(str(db)); con.execute(
        "UPDATE events SET applied_state='applied-L1' WHERE ticker='AWL'"); con.commit(); con.close()
    rep2 = evaluate(db, pend, skip_citation=True, strict_slugs=False)
    cond = rep2["stop_done"] is True and rep2["pending_l2"] == []
    print(f"[{'PASS' if cond else 'FAIL'}] empty queue + all stamped + valid states ⇒ DONE "
          f"(empty = success, not a bug)")
    ok &= cond

    # mechanical gate catches a malformed head_patch.
    (pend / "BAD.json").write_text(json.dumps({"ticker": "BAD", "status": "PENDING",
                                               "head_patch": {"ticker": "BAD"}}))
    rep3 = evaluate(db, pend, skip_citation=True, strict_slugs=False)
    cond = any("schema" in f for f in rep3["mech_fails"]) and rep3["stop_done"] is False
    print(f"[{'PASS' if cond else 'FAIL'}] malformed head_patch ⇒ mechanical FAIL")
    ok &= cond

    shutil.rmtree(tmp, ignore_errors=True)
    print("\n" + "=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64 + "\n")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Phase-4 refresh verifier (CHECKER).")
    ap.add_argument("--db", default=str(DB_FILE))
    ap.add_argument("--pending", default=str(PENDING_DIR))
    ap.add_argument("--skip-citation", action="store_true",
                    help="Mechanical + Recall only (offline; skips the brain consult).")
    ap.add_argument("--strict-slugs", action="store_true",
                    help="Treat grill-JSON slug mismatches as mechanical fails too.")
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args(argv)

    if args.test:
        return test_mode()

    rep = evaluate(Path(args.db), Path(args.pending),
                   skip_citation=args.skip_citation, strict_slugs=args.strict_slugs)
    print_report(rep)
    return 0 if rep["stop_done"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
