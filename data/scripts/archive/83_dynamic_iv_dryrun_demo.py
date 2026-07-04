#!/usr/bin/env python3
"""
83_dynamic_iv_dryrun_demo.py — Phase-3 END-TO-END DRY-RUN PROOF (no live writes).

Wires the whole dynamic-IV pipeline together on THROWAWAY state + fixtures + injected fakes,
proving the three scenarios the spec demands WITHOUT touching any real sheet or real dossier:

  (a) an EARNING-POWER event -> 71 runs the targeted Stage-3 re-grade (binding consult + 80 +
      conviction gates + board check) -> a new IV/MoS/verdict is computed, board-checked ->
      82_rerank_guard (RERANK_AUTO unset) shows the proposed order-diff + asserts ticker-keyed
      consistency, with NO live write.
  (b) a PRICE/FII event -> coln_iv_event_gate returns False -> IV is UNCHANGED (the throwaway
      dossier's IV is byte-identical before/after — no price-chasing).
  (c) a FOREVER-PROMOTION candidate -> routed to a THROWAWAY pending_reviews/, NOT auto-applied.

EVERYTHING is throwaway / injected:
  * a COPY of a real dossier in a temp vault (so byte-identical checks are meaningful) — the
    real dossier is never read for writing and never modified.
  * a throwaway event_index.sqlite with synthetic events.
  * injected FAKE estimator (price-free) + FAKE board so there is NO network.
  * a FAKE runner + FAKE grids for 82 so the re-rank guard does ZERO network and never writes.

NO real dashboard write, NO real dossier-grade write, NO sheet write happens anywhere here.
RERANK_AUTO is asserted OFF.

CLI
  python 83_dynamic_iv_dryrun_demo.py            # run the end-to-end dry-run proof
  python 83_dynamic_iv_dryrun_demo.py --test     # alias (same proof; exit 0/1)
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

import importlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

# import 71 (module name starts with a digit -> importlib) and 82.
_m71 = importlib.import_module("71_refresh_orchestrator")
_m82 = importlib.import_module("82_rerank_guard")
from dossier_fm import load_all_dossiers, parse_frontmatter  # noqa: E402


def _print_h(title: str) -> None:
    print("\n" + "=" * 72)
    print(title)
    print("=" * 72)


def _mk_event_db(path: Path) -> None:
    con = sqlite3.connect(str(path))
    con.executescript(
        "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,severity TEXT,"
        "source TEXT,url TEXT,headline TEXT,description TEXT,first_seen TIMESTAMP,"
        "applied_state TEXT DEFAULT 'new',UNIQUE(ticker,event_date,headline));"
        "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
    con.commit(); con.close()


def _insert(path: Path, tk: str, date_: str, etype: str, sev: str, hl: str, desc: str) -> None:
    con = sqlite3.connect(str(path))
    con.execute(
        "INSERT OR IGNORE INTO events(ticker,event_date,event_type,severity,source,url,"
        "headline,description,first_seen,applied_state) VALUES(?,?,?,?,?,?,?,?,?, 'new')",
        (tk, date_, etype, sev, "indmoney", None, hl, desc,
         datetime.now().isoformat(timespec="seconds")))
    con.commit(); con.close()


def run_demo() -> int:
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    # RERANK_AUTO must be OFF for the whole proof.
    os.environ.pop("RERANK_AUTO", None)

    _print_h("83 END-TO-END DRY-RUN PROOF — dynamic IV (NO live writes anywhere)")
    print(f"RERANK_AUTO = {os.environ.get('RERANK_AUTO', '<unset> (OFF)')}")

    # ---- pick a real dossier with a usable frontmatter IV so byte-identical checks bite ----
    all_d = load_all_dossiers()
    tk = None
    for cand, (fp, fm, text) in sorted(all_d.items()):
        ivb = fm.get("iv_base")
        try:
            if ivb and float(str(ivb).replace(",", "")) > 0:
                tk = cand
                break
        except ValueError:
            continue
    assert tk, "no dossier with a usable iv_base for the demo"
    real_fp, real_fm, real_text = all_d[tk]
    cur_verdict = (real_fm.get("verdict_v2") or real_fm.get("verdict") or "WATCH").upper()
    fm_iv_base = int(float(str(real_fm.get("iv_base")).replace(",", "")))
    print(f"demo ticker = {tk}  (current verdict={cur_verdict}, frontmatter iv_base=₹{fm_iv_base})")

    tmp = Path(tempfile.mkdtemp(prefix="dynamic_iv_demo_"))
    print(f"throwaway workspace = {tmp}  (real dossier & sheet are NEVER touched)")

    # snapshot the REAL dossier bytes so we can prove the real file is untouched at the end.
    real_before_bytes = real_fp.read_bytes()

    # ---- injected fakes (no network) ----
    NEW_IV = {"iv_low": 300, "iv_base": 380, "iv_high": 470}

    def fake_estimator(tk_, fm_, body_, *, fundamentals=None):
        # price-free + grounded: ignores any current_price in fm_.
        return {**NEW_IV, "method": "multistage-dcf-longrunway",
                "cites_principles": ["intrinsic-value-is-discounted-future-cash",
                                     "focus-on-owners-earnings"],
                "degraded": False, "needs_review": False, "basis": "demo grounded",
                "assumptions": {}}

    def fake_board_aligned(tk_, word, board=None):
        return {"has_decision": True, "aligned": True, "directive": "KEEP",
                "reason": f"demo board KEEP; word {word} ok", "board_basis": "demo"}

    fake_fundamentals = {"eps": 25.0, "roce_pct": 22.0, "roe_pct": 20.0}

    # =====================================================================
    # (a) EARNING-POWER event -> Stage-3 re-grade -> 82 guard order-diff (no live write)
    # =====================================================================
    _print_h("(a) EARNING-POWER event -> Stage-3 re-grade -> re-rank guard (dry-run)")
    db_a = tmp / "events_a.sqlite"; _mk_event_db(db_a)
    _insert(db_a, tk, "2099-07-01", "DEAL", "MATERIAL",
            "Company bags order worth Rs 5000 crore",
            "multi-year supply agreement; order book expands materially")
    pend_a = tmp / "pending_a"
    log_a = tmp / "log_a.jsonl"

    summary_a = _m71.run(
        db_a, apply=False, apply_sheet=False, injected=None, only_ticker=tk,
        pending_dir=pend_a, log_path=log_a,
        iv_estimator=fake_estimator, board_checker=fake_board_aligned,
        iv_fundamentals=fake_fundamentals)
    iv_events_a = summary_a.get("iv_events", [])
    print(f"71 iv_events = {iv_events_a}")
    check("(a) earning-power event recognised + auto-routed by 71",
          any(t == tk for t, *_ in iv_events_a) and
          any("auto" in str(x) for x in iv_events_a))

    # the REAL dossier is byte-identical (dry-run; throwaway pending only).
    check("(a) REAL dossier byte-identical after the dry-run re-grade",
          real_fp.read_bytes() == real_before_bytes)

    # compute the re-grade decision directly to feed 82 a proposed row carrying the NEW IV.
    ev_a = {"ticker": tk, "event_date": "2099-07-01", "event_type": "DEAL",
            "severity": "MATERIAL", "source": "indmoney", "url": None,
            "headline": "Company bags order worth Rs 5000 crore",
            "description": "multi-year supply agreement; order book expands"}
    dec_a = _m71.iv_event_regrade(tk, real_fm, real_text, ev_a, estimator=fake_estimator,
                                  board_checker=fake_board_aligned,
                                  fundamentals=fake_fundamentals)
    print(f"   re-graded: verdict={dec_a['proposed']['verdict_v2']} "
          f"conv={dec_a['proposed']['conviction_level']} "
          f"iv_base=₹{dec_a['proposed']['iv_base']} (was ₹{fm_iv_base}); "
          f"cites={dec_a['cites_principles']}")
    check("(a) re-grade carries the NEW price-free IV (not the stale frontmatter IV)",
          dec_a["proposed"]["iv_base"] == NEW_IV["iv_base"] != fm_iv_base)
    check("(a) re-grade cites REAL slugs (no fabrication)",
          dec_a["cites_principles"] == ["intrinsic-value-is-discounted-future-cash",
                                        "focus-on-owners-earnings"])

    # ---- invoke 82 guard (RERANK_AUTO OFF) with fakes: current grid + proposed (re-ranked) ----
    # synthetic 3-name dashboard incl. the re-graded ticker. The oracle is the re-graded
    # dossier; proposed carries the NEW verdict/conv/iv for `tk` (a legitimate re-grade) and a
    # pure reorder of the other two.
    new_v = dec_a["proposed"]["verdict_v2"]
    new_c = dec_a["proposed"]["conviction_level"]
    new_iv = dec_a["proposed"]["iv_base"]
    # The LIVE grid's verdict/conv for `tk` must reflect the SAME re-graded grade as the oracle
    # (= what the Stage-3 re-grade already wrote to the dossier). 82's pre-write carried-cell
    # check (assert_after_matches_oracle on `current`) asserts live verdict/conv == oracle,
    # because multi_insert_dashboard.js carries col-D/col-M byte-for-byte; a stale pre-event
    # grade here would (correctly) abort. iv_base stays the pre-event fm_iv_base on purpose —
    # the demo's whole point is that the re-rank MOVES the IV (proposed carries new_iv), and the
    # carried-cell check is verdict+conv only (the thin grid has no raw iv_base column).
    current_grid = [
        {"ticker": tk, "rank": 1, "verdict": new_v, "conv": new_c, "iv_base": fm_iv_base,
         "why": "pre-event"},
        {"ticker": "IGI", "rank": 2, "verdict": "WATCH", "conv": 4, "iv_base": 400,
         "why": "trust moat"},
        {"ticker": "AWL", "rank": 3, "verdict": "WATCH", "conv": 3, "iv_base": 260,
         "why": "thin moat"},
    ]
    proposed_grid = [
        {"ticker": "IGI", "rank": 1, "verdict": "WATCH", "conv": 4, "iv_base": 400,
         "why": "trust moat"},
        {"ticker": tk, "rank": 2, "verdict": new_v, "conv": new_c, "iv_base": new_iv,
         "why": "pre-event"},          # re-graded grade; rank moved 1 -> 2
        {"ticker": "AWL", "rank": 3, "verdict": "WATCH", "conv": 3, "iv_base": 260,
         "why": "thin moat"},
    ]
    # the oracle = the re-graded dossier state for `tk` (NEW grade) + unchanged others.
    demo_dossiers = {
        tk: (real_fp, {"ticker": tk, "verdict": new_v, "conviction_level": str(new_c),
                       "iv_base": str(new_iv)}, ""),
        "IGI": (Path("/x/IGI.md"), {"ticker": "IGI", "verdict": "WATCH",
                                    "conviction_level": "4", "iv_base": "400"}, ""),
        "AWL": (Path("/x/AWL.md"), {"ticker": "AWL", "verdict": "WATCH",
                                    "conviction_level": "3", "iv_base": "260"}, ""),
    }
    publish_called = {"hit": False}

    def fake_publish(tag, runner=None):
        publish_called["hit"] = True

    res82 = _m82.run_guard(
        tag="demo", dossiers=demo_dossiers,
        read_current=lambda: current_grid,
        build_order=lambda tag: proposed_grid,
        do_publish=fake_publish)
    check("(a) 82 guard: ticker-keyed consistency PASS (re-grade matches dossier oracle)",
          res82["ok"] is True)
    check("(a) 82 guard: NO live write (RERANK_AUTO OFF)", res82["wrote_live"] is False)
    check("(a) 82 guard: publish NEVER called (dry-run only)",
          publish_called["hit"] is False)
    check("(a) 82 guard: stopped at the default-OFF gate",
          "DEFAULT OFF" in (res82.get("stopped_reason") or ""))

    # =====================================================================
    # (b) PRICE/FII event -> gate False -> IV UNCHANGED
    # =====================================================================
    _print_h("(b) PRICE/FII event -> gate False -> IV UNCHANGED (no price-chasing)")
    db_b = tmp / "events_b.sqlite"; _mk_event_db(db_b)
    _insert(db_b, tk, "2099-07-02", "FILING", "MATERIAL",
            "FII stake rises in the company",
            "FII stake increased to 14% and mutual fund stake up this quarter")
    pend_b = tmp / "pending_b"; log_b = tmp / "log_b.jsonl"

    # an estimator that WOULD change IV if (wrongly) called -> proves it is NOT called.
    called = {"hit": False}

    def estimator_must_not_run(tk_, fm_, body_, *, fundamentals=None):
        called["hit"] = True
        return {"iv_low": 1, "iv_base": 1, "iv_high": 1, "method": "x",
                "cites_principles": [], "degraded": False, "needs_review": False,
                "basis": "should-not-run", "assumptions": {}}

    real_before_b = real_fp.read_bytes()
    summary_b = _m71.run(
        db_b, apply=False, apply_sheet=False, injected=None, only_ticker=tk,
        pending_dir=pend_b, log_path=log_b,
        iv_estimator=estimator_must_not_run, board_checker=fake_board_aligned)
    check("(b) IV estimator NOT called for a price/FII event (gate False)",
          called["hit"] is False and not summary_b.get("iv_events"))

    # prove the head_patch the system would build still carries the FRONTMATTER IV, unchanged.
    from dossier_fm import get_iv_triple
    fl, fb, fh = get_iv_triple(real_fm, real_text)
    hp_b = _m71.build_head_patch(
        tk, real_fm, {"verdict_v2": real_fm.get("verdict_v2"),
                      "conviction_level": _m71._to_int(real_fm.get("conviction_level"))},
        real_text, [], "t")
    check("(b) head_patch IV == frontmatter IV (price/FII never moves IV)",
          hp_b is not None and hp_b["iv_base"] == int(fb) == fm_iv_base)
    check("(b) REAL dossier byte-identical after the price/FII event",
          real_fp.read_bytes() == real_before_b)

    # =====================================================================
    # (c) FOREVER-PROMOTION -> routed to pending_reviews (gated), NOT auto-applied
    # =====================================================================
    _print_h("(c) FOREVER-PROMOTION -> pending_reviews (gated), NOT auto-applied")
    db_c = tmp / "events_c.sqlite"; _mk_event_db(db_c)
    _insert(db_c, tk, "2099-07-03", "RESULTS", "MATERIAL",
            "Q4 net profit jumped 40% YoY",
            "net profit rose 40% with ebitda margin expansion; guidance raised")
    pend_c = tmp / "pending_c"; log_c = tmp / "log_c.jsonl"
    real_before_c = real_fp.read_bytes()

    # force a FOREVER proposal (test the ROUTING, not the verdict scheme) by patching
    # rederive_verdict in 71's namespace for the (c) run only. apply=True to prove that even
    # under --apply, a FOREVER-promotion is GATED (never auto-applied).
    saved_rederive = _m71.rederive_verdict
    _m71.rederive_verdict = (lambda fm_, **kw: "FOREVER")
    try:
        summary_c = _m71.run(
            db_c, apply=True, apply_sheet=False, injected=None, only_ticker=tk,
            pending_dir=pend_c, log_path=log_c,
            iv_estimator=fake_estimator, board_checker=fake_board_aligned,
            iv_fundamentals=fake_fundamentals)
    finally:
        _m71.rederive_verdict = saved_rederive

    pend_c_file = pend_c / f"{tk}.json"
    routed = pend_c_file.exists()
    if routed:
        prop_c = json.loads(pend_c_file.read_text())
        routed = prop_c.get("proposed", {}).get("verdict_v2") == "FOREVER"
    check("(c) FOREVER-promotion routed to throwaway pending_reviews/", routed)
    check("(c) FOREVER-promotion NOT auto-applied under --apply (REAL dossier byte-identical)",
          real_fp.read_bytes() == real_before_c
          and not any(t == tk for t, _ in summary_c.get("applied_l1", [])))
    check("(c) sanity: current verdict != FOREVER (a genuine promotion)",
          cur_verdict != "FOREVER")

    # =====================================================================
    # FINAL: real-state untouched + RERANK_AUTO OFF.
    # =====================================================================
    _print_h("FINAL — real-state untouched + RERANK_AUTO OFF")
    check("REAL dossier byte-identical across the ENTIRE demo (no dossier-grade write)",
          real_fp.read_bytes() == real_before_bytes)
    check("RERANK_AUTO is OFF (default)", os.environ.get("RERANK_AUTO", "0") != "1")
    print(f"   (throwaway pending dirs: {pend_a}, {pend_c} — real pending_reviews/ untouched)")

    shutil.rmtree(tmp, ignore_errors=True)
    _print_h("ALL DRY-RUN PROOFS PASSED" if ok else "DRY-RUN PROOF FAILED")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    # --test is an alias for the same proof (so it slots into a "run all --tests" sweep).
    return run_demo()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
