#!/usr/bin/env python3
"""
74_token_guard.py — Phase-5 per-day TOKEN-CEILING guard for the News & Results Refresh Loop.

WHAT THIS IS
  A pure-python budget sentinel that bounds how many LLM/brain-consult tokens the
  scheduled refresh cycle may burn per IST calendar day. It is a *circuit breaker*, not
  a meter: the wrapper (73_refresh_cycle.sh) calls it TWICE per cycle —

    --phase pre  : BEFORE running 71. Reads the per-IST-day accumulator and, if today's
                   spent total has already met/exceeded the ceiling, exits non-zero so the
                   wrapper ABORTS the cycle before any brain consult / head edit happens.
    --phase post : AFTER 71 (+72) ran. Estimates this cycle's brain-consult token cost from
                   the artifacts the loop actually produced (refresh_log.jsonl rows written
                   today + outstanding L2 proposals — each represents one binding-vault
                   consult by 71 and/or 72) and increments today's accumulator.

  NO LIVE TOUCH. This script never calls the brain, never edits a dossier, never touches the
  Sheet. It only reads loop artifacts and read/writes its own accumulator JSON.

WHY ESTIMATE (not measure exactly)
  71 deletes its `_brain_<ticker>.json` consult artifacts in a finally: block, so there is
  no post-hoc per-consult token field to sum. The honest, conservative proxy is the COUNT
  of consults the cycle triggered:
    * 71 calls 32_consult_brain --corpus binding ONCE per held name that has an OPEN
      MATERIAL event (the routed names: applied-L1 / queued-L2 / skipped-no-IV in the log).
    * 72 calls it ONCE per outstanding L2 proposal (citation provenance gate).
  We multiply that count by a deliberately HIGH per-consult token estimate (TOKENS_PER_CONSULT,
  default 8000) so the guard trips EARLY rather than late. Pure L0 "stamped" rows cost no
  consult and are NOT counted. This over-counts on purpose — a budget guard should err toward
  stopping the loop, never toward letting it run away.

ACCUMULATOR  (data/state/token_budget.json)
  { "<IST-date>": {"spent": <int>, "consults": <int>, "cycles": <int>, "updated": <iso>},
    ... }  — keyed by IST calendar date (Asia/Kolkata, UTC+5:30). A new IST day is a fresh
    key, so the ceiling RESETS at IST midnight automatically (rollover = new key = spent 0).

TRIP ARTIFACT  (data/state/token_budget.json.tripped)
  Written when a --phase pre check trips: {date, ceiling, spent, ts}. The wrapper surfaces
  this; remove it / wait for IST rollover to resume.

CLI
  python 74_token_guard.py --phase pre                 # exit 0 under ceiling, non-zero over
  python 74_token_guard.py --phase pre --ceiling 50000
  python 74_token_guard.py --phase post                # increment today's accumulator
  python 74_token_guard.py --test                      # self-contained unit test (temp dir)

ENV
  REFRESH_TOKEN_CEILING   overrides the default 200000 ceiling (flag --ceiling wins over env)
  REFRESH_TOKENS_PER_CONSULT  overrides the per-consult estimate (default 8000)

STANDARD LIBRARY ONLY (json, argparse, datetime, os, pathlib).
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

from thresholds import TOKEN_CEILING_DEFAULT, TOKENS_PER_CONSULT_DEFAULT  # noqa: E402
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
BUDGET_FILE = STATE_DIR / "token_budget.json"
TRIPPED_FILE = STATE_DIR / "token_budget.json.tripped"
REFRESH_LOG = STATE_DIR / "refresh_log.jsonl"
PENDING_DIR = STATE_DIR / "pending_reviews"

DEFAULT_CEILING = 200_000
# Conservative per-consult token estimate. A binding-vault consult pulls ~8 cited
# principles (claim + citation + tags) plus the question prompt and the agent reasoning
# around it; 8000 is deliberately high so the guard trips early, never late.
DEFAULT_TOKENS_PER_CONSULT = 8000

IST = timezone(timedelta(hours=5, minutes=30))  # Asia/Kolkata (no DST)

# refresh_log statuses that imply a brain consult happened for that name this cycle.
# Pure "stamped" (L0, nothing material) costs no consult and is excluded.
CONSULT_STATUSES = {
    "applied-L1", "applied-L1(dry-run)", "queued-L2", "skipped-no-IV",
}


# ---------------------------------------------------------------------------
# IST date + accumulator I/O
# ---------------------------------------------------------------------------
def ist_today(now: datetime | None = None) -> str:
    """Today's IST calendar date as ISO 'YYYY-MM-DD'."""
    now = now or datetime.now(timezone.utc)
    return now.astimezone(IST).date().isoformat()


def load_budget(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        # Corrupt accumulator: treat as empty (fail-OPEN on read is fine; the post phase
        # will rewrite a clean file). The pre phase then sees 0 spent — acceptable, because
        # a corrupt budget should not permanently wedge the loop.
        return {}


def write_budget(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def spent_today(budget: dict, day: str) -> int:
    rec = budget.get(day) or {}
    try:
        return int(rec.get("spent", 0))
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------------------
# Cycle cost estimate (post phase)
# ---------------------------------------------------------------------------
def count_cycle_consults(day: str, log_path: Path, pending_dir: Path) -> int:
    """Conservative consult count for the cycle that just ran.

    = (# refresh_log rows for today whose status implies a consult)
      + (# outstanding L2 proposals — each verified by a 72 citation consult).
    Stamped-only (L0) rows are excluded. De-dupes nothing on purpose; over-counting is the
    safe direction for a budget guard."""
    consults = 0
    if log_path.exists():
        for raw in log_path.read_text(encoding="utf-8").splitlines():
            raw = raw.strip()
            if not raw:
                continue
            try:
                row = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if str(row.get("ts", ""))[:10] != day:
                continue
            if row.get("status") in CONSULT_STATUSES:
                consults += 1
    # Outstanding L2 proposals → 72 re-consults each for citation provenance.
    if pending_dir.exists():
        for fp in pending_dir.glob("*.json"):
            if fp.name.startswith("_"):       # _EXAMPLE.json etc. are docs, not live queue
                continue
            consults += 1
    return consults


# ---------------------------------------------------------------------------
# Phases
# ---------------------------------------------------------------------------
def phase_pre(ceiling: int, *, budget_file: Path, tripped_file: Path,
              now: datetime | None = None) -> int:
    day = ist_today(now)
    budget = load_budget(budget_file)
    spent = spent_today(budget, day)
    if spent >= ceiling:
        trip = {"date": day, "ceiling": ceiling, "spent": spent,
                "ts": datetime.now(IST).isoformat(timespec="seconds")}
        tripped_file.parent.mkdir(parents=True, exist_ok=True)
        tripped_file.write_text(json.dumps(trip, indent=2), encoding="utf-8")
        print(f"[74_token_guard] TRIPPED — IST {day}: spent {spent} ≥ ceiling {ceiling}. "
              f"Aborting cycle BEFORE any brain consult / head edit. "
              f"Wrote {tripped_file.name}.")
        return 1
    print(f"[74_token_guard] pre OK — IST {day}: spent {spent} < ceiling {ceiling} "
          f"(headroom {ceiling - spent}).")
    return 0


def phase_post(ceiling: int, per_consult: int, *, budget_file: Path,
               log_path: Path, pending_dir: Path,
               now: datetime | None = None) -> int:
    day = ist_today(now)
    budget = load_budget(budget_file)
    consults = count_cycle_consults(day, log_path, pending_dir)
    added = consults * per_consult
    rec = budget.get(day) or {"spent": 0, "consults": 0, "cycles": 0}
    rec["spent"] = int(rec.get("spent", 0)) + added
    rec["consults"] = int(rec.get("consults", 0)) + consults
    rec["cycles"] = int(rec.get("cycles", 0)) + 1
    rec["updated"] = datetime.now(IST).isoformat(timespec="seconds")
    budget[day] = rec
    write_budget(budget_file, budget)
    over = " (OVER ceiling — next pre will trip)" if rec["spent"] >= ceiling else ""
    print(f"[74_token_guard] post — IST {day}: +{consults} consults × {per_consult} "
          f"= +{added} tok → spent {rec['spent']}/{ceiling}{over}.")
    return 0


# ---------------------------------------------------------------------------
# Self-test (temp dir; real accumulator untouched)
# ---------------------------------------------------------------------------
def test_mode() -> int:
    import shutil
    import tempfile

    print("\n" + "=" * 64)
    print("74_token_guard.py  --test  (temp accumulator; real state untouched)")
    print("=" * 64)
    tmp = Path(tempfile.mkdtemp(prefix="guard74_test_"))
    bf = tmp / "token_budget.json"
    tf = tmp / "token_budget.json.tripped"
    log = tmp / "refresh_log.jsonl"
    pend = tmp / "pending_reviews"
    pend.mkdir()
    per_consult = 8000
    ceiling = 50_000
    ok = True

    fixed_now = datetime(2026, 6, 23, 6, 0, tzinfo=timezone.utc)  # 11:30 IST, 2026-06-23
    day = ist_today(fixed_now)

    # (1) under-ceiling pre ⇒ exit 0 (empty accumulator).
    rc = phase_pre(ceiling, budget_file=bf, tripped_file=tf, now=fixed_now)
    cond = rc == 0 and not tf.exists()
    print(f"[{'PASS' if cond else 'FAIL'}] under-ceiling pre ⇒ exit 0, no trip file")
    ok &= cond

    # (2) post increments: write 3 consult-status rows + 1 stamped row + 1 pending proposal.
    rows = [
        {"ts": day, "ticker": "AAA", "status": "applied-L1"},
        {"ts": day, "ticker": "BBB", "status": "queued-L2"},
        {"ts": day, "ticker": "CCC", "status": "skipped-no-IV"},
        {"ts": day, "ticker": "DDD", "status": "stamped"},          # NOT counted
        {"ts": "2000-01-01", "ticker": "OLD", "status": "applied-L1"},  # other day, NOT counted
    ]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    (pend / "BBB.json").write_text(json.dumps({"ticker": "BBB", "status": "PENDING"}))
    (pend / "_EXAMPLE.json").write_text(json.dumps({"ticker": "X"}))   # doc, NOT counted
    phase_post(ceiling, per_consult, budget_file=bf, log_path=log, pending_dir=pend,
               now=fixed_now)
    spent = spent_today(load_budget(bf), day)
    consults = load_budget(bf)[day]["consults"]
    expected_consults = 3 + 1   # 3 consult-status rows + 1 pending proposal
    cond = consults == expected_consults and spent == expected_consults * per_consult
    print(f"[{'PASS' if cond else 'FAIL'}] post increments: {consults} consults "
          f"(expected {expected_consults}), spent={spent}")
    ok &= cond

    # (3) push spent over the ceiling, then pre ⇒ non-zero + trip file.
    # one more post adds another 4 consults * 8000 = 32000 → 64000 ≥ 50000.
    phase_post(ceiling, per_consult, budget_file=bf, log_path=log, pending_dir=pend,
               now=fixed_now)
    rc = phase_pre(ceiling, budget_file=bf, tripped_file=tf, now=fixed_now)
    cond = rc != 0 and tf.exists()
    if tf.exists():
        trip = json.loads(tf.read_text())
        cond &= trip["date"] == day and trip["ceiling"] == ceiling and trip["spent"] >= ceiling
    print(f"[{'PASS' if cond else 'FAIL'}] over-ceiling pre ⇒ non-zero exit + trip file written")
    ok &= cond

    # (4) IST date rollover resets: a later IST day has its own key, spent 0 ⇒ pre exit 0.
    tf.unlink(missing_ok=True)
    next_day_now = fixed_now + timedelta(days=1)
    next_day = ist_today(next_day_now)
    cond_key = next_day != day
    rc = phase_pre(ceiling, budget_file=bf, tripped_file=tf, now=next_day_now)
    cond = cond_key and rc == 0 and spent_today(load_budget(bf), next_day) == 0
    print(f"[{'PASS' if cond else 'FAIL'}] IST rollover ({day} → {next_day}) resets ⇒ pre exit 0")
    ok &= cond

    # (5) IST boundary sanity: 18:35 UTC = 00:05 IST next day (UTC+5:30 rollover).
    pre_mid = datetime(2026, 6, 23, 18, 34, tzinfo=timezone.utc)   # 00:04 IST 24th? check
    # 18:34 UTC + 5:30 = 24:04 → 2026-06-24 00:04 IST
    cond = ist_today(pre_mid) == "2026-06-24" and \
        ist_today(datetime(2026, 6, 23, 18, 29, tzinfo=timezone.utc)) == "2026-06-23"
    print(f"[{'PASS' if cond else 'FAIL'}] IST boundary math (UTC+5:30) correct")
    ok &= cond

    shutil.rmtree(tmp, ignore_errors=True)
    print("\n" + "=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64 + "\n")
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Phase-5 per-IST-day token-ceiling guard.")
    ap.add_argument("--phase", choices=["pre", "post"],
                    help="pre = check before 71 (abort if over); post = increment after.")
    ap.add_argument("--ceiling", type=int, default=None,
                    help=f"per-day token ceiling (default env REFRESH_TOKEN_CEILING "
                         f"or {DEFAULT_CEILING}).")
    ap.add_argument("--per-consult", type=int, default=None,
                    help=f"token estimate per brain consult (default env "
                         f"REFRESH_TOKENS_PER_CONSULT or {DEFAULT_TOKENS_PER_CONSULT}).")
    ap.add_argument("--test", action="store_true", help="self-contained unit test (temp dir).")
    args = ap.parse_args(argv)

    if args.test:
        return test_mode()

    if not args.phase:
        ap.error("--phase pre|post is required (unless --test)")

    ceiling = (args.ceiling if args.ceiling is not None
               else int(os.environ.get("REFRESH_TOKEN_CEILING", DEFAULT_CEILING)))
    per_consult = (args.per_consult if args.per_consult is not None
                   else int(os.environ.get("REFRESH_TOKENS_PER_CONSULT",
                                           DEFAULT_TOKENS_PER_CONSULT)))

    if args.phase == "pre":
        return phase_pre(ceiling, budget_file=BUDGET_FILE, tripped_file=TRIPPED_FILE)
    return phase_post(ceiling, per_consult, budget_file=BUDGET_FILE,
                      log_path=REFRESH_LOG, pending_dir=PENDING_DIR)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
