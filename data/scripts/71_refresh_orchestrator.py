#!/usr/bin/env python3
"""
71_refresh_orchestrator.py — Phase-4 MAKER for the News & Results Refresh Loop.

WHAT THIS IS
  The routing half of the gated maker/checker loop. For each HELD ticker that has a
  MATERIAL event in the event index (since max(graded, last_event_checked)), it decides
  an autonomy tier and routes the refresh:

    L0  (always)  — stamp `last_event_checked: <today>` for every swept held name
                    (proves "checked, nothing material" vs "never checked"). The event
                    index `swept` table is the cursor of record; on --apply the dossier
                    frontmatter is also stamped via apply_head_window_grade.
    L1  (auto)    — a one-line catalyst / "Why" refresh with NO verdict_v2 /
                    conviction_level / rank change → head-window edit via
                    apply_head_window_grade.py (HEAD_LIMIT=4000). Only with --apply.
                    Sheet "Why" propagation happens ONLY with the explicit --apply-sheet
                    flag (OFF by default; never in tests).
    L2  (GATED)   — ANY verdict_v2 / conviction_level / rank change → DO NOT apply.
                    Write a proposal to data/state/pending_reviews/<TICKER>.json,
                    mark the event row applied_state='queued-L2', and STOP. Never edit
                    the dossier head, never touch the Sheet, NEVER re-rank the LOCKED
                    Action Dashboard.

  MAKER ≠ CHECKER. This script makes/routes decisions. 72_verify_refresh.py independently
  re-derives pass/fail; it shares NO decision code with this file.

SAFETY
  * Kill-switch: an active `loop-pause-all` line in STATE.md → no-op, exit 0.
  * Default mode is DRY-RUN: compute + route + write pending proposals, but make NO
    head-window edits and NO Sheet writes unless --apply / --apply-sheet are passed.
  * Consult budget (PW-20 review fix): one cycle consults at most CYCLE_CONSULT_BUDGET
    events — FRESH events (event_date within FRESH_EVENT_GRACE_DAYS) first, RED-first
    oldest-first across the run; BACKLOG events (older, or NULL-dated) ONLY under env
    DRAIN_GO=1, filling the remaining budget. Un-consulted names still get the L0
    checked stamp; held backlog stays applied_state='new' so 72 reports it honestly.
  * Idempotent: events already in {applied-L1, queued-L2} are skipped; pending proposals
    are not duplicated; re-running advances the cursor without re-applying.
  * Never fabricates an event, grade, or citation. Empty result set = success.

DELTA DECISION (how a tier is chosen)
  Real runs consult the BINDING vault (32_consult_brain.py --corpus binding) for the
  cited principles and reconcile with the event to propose a grade delta. To keep the
  exit-gate regression deterministic and offline, --test (and an injected decision file)
  provide a synthetic decision; that is the ONLY way a decision is fabricated, and it is
  clearly a test fixture, never a real grade.

CLI
  python 71_refresh_orchestrator.py                      # DRY-RUN over the real index
  python 71_refresh_orchestrator.py --apply              # apply L1 head edits (no Sheet)
  python 71_refresh_orchestrator.py --apply --apply-sheet  # + propagate L1 to Sheet "Why"
  python 71_refresh_orchestrator.py --db <path>          # use an alternate event index
  python 71_refresh_orchestrator.py --test               # forced L2 self-test (throwaway)

STANDARD LIBRARY + repo modules only.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent                       # /Users/Dhiraj/dev/invest
STATE_DIR = REPO_ROOT / "data" / "state"
DOSSIER_DIR = REPO_ROOT / "vault" / "research" / "dossiers"
POSITIONS_DIR = REPO_ROOT / "vault" / "positions"
PENDING_DIR = STATE_DIR / "pending_reviews"
REFRESH_LOG = STATE_DIR / "refresh_log.jsonl"
DB_FILE = STATE_DIR / "event_index.sqlite"
STATE_MD = REPO_ROOT / "STATE.md"

sys.path.insert(0, str(SCRIPT_DIR))
from dossier_fm import load_all_dossiers, parse_float, parse_frontmatter  # noqa: E402
from held_universe import sweep_tickers  # noqa: E402  (snapshot-backed, degrade-safe)
# Phase-3 IV-event re-grade: the earning-power discriminator + the price-independent IV
# estimator. The gate is PURE logic (no network); the estimator is injectable in tests.
from coln_iv_event_gate import is_earning_power_event  # noqa: E402  (pure logic)
# PW-21 decision ledger — the append-only regulatory audit trail. Every graded-field change
# this orchestrator APPLIES writes one immutable row (old->new, trigger, actor, code+corpus
# version). A ledger-write failure is loud but NEVER aborts the apply (emit() returns bool).
import decision_ledger  # noqa: E402

# Severity ordering, mirrors 70_detect_material_events.py.
SEVERITY_RANK = {"INFO": 0, "MATERIAL": 1, "RED": 2}
# Conviction → required MoS (mirrors dossier_fm.REQ_MOS_BY_CONV; used to build head_patch).
REQ_MOS_BY_CONV = {5: 10, 4: 15, 3: 25, 2: 40, 1: 55}

# ---------------------------------------------------------------------------
# PW-20: event-lifecycle constants (checked ≠ processed; onboard backfill; drain).
# ---------------------------------------------------------------------------
# ONBOARDING BACKFILL (dossier_since): a freshly-graded name whose dossier `graded` is within
# ONBOARD_RECENT_DAYS and that has NO prior swept `last_event_checked` gets a fetch/triage window
# that starts BACKFILL_DAYS before its grade date, so the pre-onboard filings that justified
# onboarding are visible on the first cycle instead of being cut off at `graded`. This bounds the
# FETCH window only — the regrade queue (open_triage_events) is NOT event_date-gated at all.
ONBOARD_RECENT_DAYS = 7        # "freshly onboarded" = graded within this many days
BACKFILL_DAYS = 90             # first-cycle window starts graded − this many days
# DRAIN (--drain-dry-run): the founder-gated backlog planner. RED first, then MATERIAL, oldest
# event_date first within severity; sliced into ~DRAIN_BUDGET consults/day. The dry-run consults
# NOTHING; an actual drain start is gated behind DRAIN_GO=1 (default OFF).
DRAIN_BUDGET = 25              # ~consults/day the founder-gated drain would spend
# ---------------------------------------------------------------------------
# PW-20 review fix (PR #70): the decoupled triage queue must NOT turn the armed daily cron into
# an un-gated drain (pre-fix, one `71 --apply` pass would have consulted EVERY backlog-bearing
# ticker — ~181 consults ≈ 1.45M tokens in one un-interruptible run). Two constants bound run():
#
# FRESH_EVENT_GRACE_DAYS — an event is FRESH iff its event_date is present AND within this many
# days of today; anything older, or NULL-dated, is BACKLOG. Mirrors 72_verify_refresh.py's
# STALE_NEW_GRACE_DAYS (deliberately DUPLICATED, never imported: maker≠checker — 72 re-derives
# pass/fail sharing zero code with this file). FRESH events are the normal daily path; BACKLOG
# events are consulted ONLY under env DRAIN_GO=1 (the founder-gated drain), otherwise held at
# applied_state='new' — which 72's stale-backlog gate keeps reporting NOT DONE. That is the
# intended honest state until the founder flips the flag.
FRESH_EVENT_GRACE_DAYS = 2
# CYCLE_CONSULT_BUDGET — hard cap on consult-bearing events processed in ONE run() cycle, SHARED
# across the fresh phase and the drain phase. 74_token_guard is a PRE/POST gate only (it blocks
# the NEXT cycle after an overrun; it cannot stop THIS one mid-run), so this in-run cap is what
# actually bounds a single pass: ~8k tokens/consult × 25 ≈ 200k ≈ 74's per-cycle ceiling. Kept
# equal to DRAIN_BUDGET so the dry-run planner's "days to drain" math matches what run() does.
CYCLE_CONSULT_BUDGET = 25


# ---------------------------------------------------------------------------
# Kill-switch
# ---------------------------------------------------------------------------
def loop_paused(state_md: Path = STATE_MD) -> bool:
    """True if STATE.md has an ACTIVE `loop-pause-all` line.

    "Active" = a line whose stripped content is exactly `loop-pause-all`, that is NOT
    inside an HTML comment (`<!-- ... -->`) and NOT inside a fenced code block (``` ).
    This lets the file document the switch (inside comments/fences) without tripping it.
    """
    if not state_md.exists():
        return False
    in_fence = False
    in_comment = False
    for raw in state_md.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        # Track fenced code blocks.
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        # Track (possibly multi-line) HTML comments.
        if "<!--" in line and "-->" not in line:
            in_comment = True
            continue
        if in_comment:
            if "-->" in line:
                in_comment = False
            continue
        # Single-line comment containing the toggle → inactive.
        if "<!--" in line and "-->" in line:
            continue
        if line == "loop-pause-all":
            return True
    return False


# ---------------------------------------------------------------------------
# Sweep universe — resolved by the shared, snapshot-backed held_universe module.
# sweep_tickers() = data/manifests/dashboard_universe.json "resolved" (the FULL Action
# Dashboard, re-derived live each cycle by build_sweep_universe.py) ∪ held_universe.json
# "resolved" (owned names, by 73_refresh_held_universe.py). Imported above as `sweep_tickers`;
# degrades loudly (dashboard → held → legacy) if a snapshot is missing/stale — it never
# silently shrinks the sweep. A newly-onboarded dashboard row auto-joins next cycle.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Event index access (READ; write only applied_state + swept cursor)
# ---------------------------------------------------------------------------
def connect(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    return con


def ensure_processed_column(con: sqlite3.Connection) -> None:
    """Idempotently add the PW-20 `last_event_processed` column to the `swept` table.

    PW-20 introduces a per-ticker PROCESSED watermark that is DISTINCT from the `swept`
    "checked" stamp (`last_event_checked`). The checked stamp advances every cycle (proves
    "we looked"); the processed watermark advances ONLY when an event is actually routed
    (applied-L1 / queued-L2) — so it records "we acted through here", not merely "we looked".

    Guarded so it NEVER raises (review fix 🟡): a db with NO `swept` table at all (a brand-new
    or foreign index that 70 has not initialised yet) is a NO-OP — there is nothing to migrate
    and 70 owns schema creation; ALTERing a missing table would otherwise raise OperationalError
    and brick the whole cycle at run() start. On the throwaway `swept` tables 71/72/83 create
    with only (ticker, last_event_checked), the missing column is added; an existing one is left
    alone. Column names are read positionally (r[1]) so a row_factory-less connection works."""
    has_swept = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='swept'").fetchone()
    if not has_swept:
        return                          # nothing to migrate; never raise (70 owns schema creation)
    cols = {r[1] for r in con.execute("PRAGMA table_info(swept)").fetchall()}
    if "last_event_processed" not in cols:
        con.execute("ALTER TABLE swept ADD COLUMN last_event_processed TIMESTAMP")
        con.commit()


def _onboard_backfill_floor(fm: dict, con: sqlite3.Connection, ticker: str) -> str | None:
    """Return the graded−BACKFILL_DAYS floor for a FRESHLY-ONBOARDED name, else None.

    A name qualifies iff: (a) its dossier `graded` date parses AND is within
    ONBOARD_RECENT_DAYS of today, AND (b) it has NO prior swept `last_event_checked` row
    (never swept before → this is its first cycle). Then the FETCH/triage window starts
    BACKFILL_DAYS before the grade date so the pre-onboard filings that justified onboarding
    are visible on the first cycle instead of being truncated at `graded`.

    Returns an ISO date string (graded − BACKFILL_DAYS) or None when the name is not a
    fresh onboard (so dossier_since falls back to its normal max()-of-candidates)."""
    graded = (fm.get("graded") or "").strip()[:10]
    if not re.match(r"\d{4}-\d{2}-\d{2}", graded):
        return None
    try:
        graded_d = date.fromisoformat(graded)
    except ValueError:
        return None
    # Only "freshly graded" names qualify (an old dossier re-swept must not reopen a 90-day
    # window every time it happens to lack a swept row).
    if (date.today() - graded_d).days > ONBOARD_RECENT_DAYS:
        return None
    row = con.execute(
        "SELECT last_event_checked FROM swept WHERE ticker = ?", (ticker,)
    ).fetchone()
    if row and row["last_event_checked"]:
        return None                       # already swept once → not a first cycle
    return (graded_d - timedelta(days=BACKFILL_DAYS)).isoformat()


def dossier_since(fm: dict, con: sqlite3.Connection, ticker: str) -> str:
    """FETCH-freshness lower bound for the ticker (NOT the regrade-queue gate — PW-20).

    Normal case: max(graded, last_event_checked-fm, swept.last_event_checked) — the latest
    ISO date the loop has already covered. ONBOARDING BACKFILL: a freshly-graded name (graded
    within ONBOARD_RECENT_DAYS) that has NEVER been swept instead starts at graded−BACKFILL_DAYS
    so its pre-onboard filings are visible on the first cycle (see _onboard_backfill_floor).

    IMPORTANT (PW-20): this window bounds what the loop FETCHES/looks at; it NO LONGER gates
    which 'new' events are eligible for triage. The regrade queue is open_triage_events(), which
    keys purely on applied_state='new' AND severity!='INFO' regardless of event_date — so a
    backdated MATERIAL event that predates this window is still caught."""
    backfill = _onboard_backfill_floor(fm, con, ticker)
    if backfill is not None:
        # Fresh onboard, never swept: the −90d backfill floor IS the window (a fresh-onboard
        # dossier has graded ≈ today with no prior coverage, so there is nothing later to beat).
        return backfill
    candidates = []
    for key in ("graded", "last_event_checked"):
        v = (fm.get(key) or "").strip()[:10]
        if re.match(r"\d{4}-\d{2}-\d{2}", v):
            candidates.append(v)
    row = con.execute(
        "SELECT last_event_checked FROM swept WHERE ticker = ?", (ticker,)
    ).fetchone()
    if row and row["last_event_checked"]:
        candidates.append(str(row["last_event_checked"])[:10])
    return max(candidates) if candidates else "0001-01-01"


def open_triage_events(con: sqlite3.Connection, ticker: str) -> list:
    """PW-20 REGRADE QUEUE: every un-routed MATERIAL/RED event for a ticker, ANY date.

    This is the load-bearing decoupling. The OLD open_material_events() gated candidates on
    `event_date >= since`, so once the swept cursor advanced to today, any event older than
    the run day became permanently invisible to triage (the 461-event backlog). The regrade
    queue must be bounded by what has been ROUTED, not by the fetch cursor: an event is a
    triage candidate iff its applied_state is still 'new' AND it is material (severity != INFO),
    regardless of event_date vs the fetch window.

    Idempotency is preserved by keying on applied_state (rows already 'applied-L1'/'queued-L2'
    are excluded), and per-ticker forward progress is recorded by the PROCESSED watermark
    (stamp_processed) — NOT by the swept 'checked' stamp. Ordered RED-first, then oldest
    event_date first (drain order), so the single event picked per cycle is the most severe /
    oldest still open. NULL event_date sorts last within its severity (never fabricated)."""
    return con.execute(
        """
        SELECT * FROM events
        WHERE ticker = ?
          AND severity != 'INFO'
          AND applied_state = 'new'
        ORDER BY
          CASE severity WHEN 'RED' THEN 0 WHEN 'MATERIAL' THEN 1 ELSE 2 END ASC,
          (event_date IS NULL) ASC,
          event_date ASC,
          headline ASC
        """,
        (ticker,),
    ).fetchall()


def _split_fresh_backlog(events: list, today: date) -> tuple[list, list]:
    """Partition one ticker's triage candidates into (fresh, backlog) — PW-20 review fix.

    FRESH = event_date present AND within FRESH_EVENT_GRACE_DAYS of today — the same window 72's
    stale-backlog gate treats as legitimately-pending, so the maker consults exactly the events
    the checker does not yet count as dropped. BACKLOG = older than the grace window, OR
    NULL-dated (undatable → never silently consulted). A FUTURE-dated event (test fixtures use
    2099) is FRESH — the window bounds AGE, not the future. Input order (RED-first, oldest-first
    from open_triage_events) is preserved within both halves, so [0] of each half is that
    ticker's most-urgent candidate."""
    cutoff = (today - timedelta(days=FRESH_EVENT_GRACE_DAYS)).isoformat()
    fresh: list = []
    backlog: list = []
    for ev in events:
        ed = ev["event_date"]
        if ed is not None and str(ed)[:10] >= cutoff:
            fresh.append(ev)
        else:
            backlog.append(ev)
    return fresh, backlog


def open_material_events(con: sqlite3.Connection, ticker: str, since_iso: str) -> list:
    """DEPRECATED by PW-20 (kept for back-compat / external callers).

    The since-window gate this applied is exactly the cursor bug: it hid every event older
    than the fetch cursor from triage. run() now uses open_triage_events() (no date gate).
    Retained only so any out-of-tree caller does not break; NOT used by the orchestrator."""
    return con.execute(
        """
        SELECT * FROM events
        WHERE ticker = ?
          AND severity != 'INFO'
          AND event_date IS NOT NULL
          AND event_date >= ?
          AND applied_state NOT IN ('applied-L1', 'queued-L2')
        ORDER BY event_date DESC, headline ASC
        """,
        (ticker, since_iso),
    ).fetchall()


def stamp_swept(con: sqlite3.Connection, ticker: str, today_iso: str) -> None:
    """Advance the per-ticker 'checked' stamp (proves "we looked this cycle").

    PW-20: this is the CHECKED record only. It advances every cycle for every swept name and
    NO LONGER gates triage (open_triage_events ignores it). Forward progress on actually
    routing an event is recorded separately by stamp_processed()."""
    con.execute(
        """
        INSERT INTO swept (ticker, last_event_checked) VALUES (?, ?)
        ON CONFLICT(ticker) DO UPDATE SET last_event_checked = excluded.last_event_checked
        """,
        (ticker, today_iso),
    )


def stamp_processed(con: sqlite3.Connection, ticker: str, iso: str) -> None:
    """Advance the per-ticker PROCESSED watermark — ONLY when an event was actually routed.

    PW-20: distinct from stamp_swept. Callers invoke this after an event transitions to
    applied-L1 or queued-L2, so the watermark records "we acted through here". It monotonically
    advances (keeps the max of the existing value and `iso`). Degrade-safe: it ensures the
    column exists first, so it is a no-op-safe on a throwaway swept table."""
    ensure_processed_column(con)
    con.execute(
        """
        INSERT INTO swept (ticker, last_event_checked, last_event_processed)
        VALUES (?, ?, ?)
        ON CONFLICT(ticker) DO UPDATE SET
          last_event_processed = MAX(
            COALESCE(swept.last_event_processed, ''), excluded.last_event_processed)
        """,
        (ticker, iso, iso),
    )


def mark_event_state(con: sqlite3.Connection, ev: sqlite3.Row, new_state: str) -> None:
    con.execute(
        "UPDATE events SET applied_state = ? "
        "WHERE ticker = ? AND event_date = ? AND headline = ?",
        (new_state, ev["ticker"], ev["event_date"], ev["headline"]),
    )


# ---------------------------------------------------------------------------
# PW-20: DRAIN mechanics — founder-gated backlog planner + the run() drain phase.
#
# The 461-event backlog cannot be drained in one cycle: each MATERIAL/RED event that needs a
# regrade costs a binding consult. NOTE (review fix): 74_token_guard does NOT bound a running
# cycle — it is a PRE/POST gate that can only block the NEXT cycle after an overrun. The in-run
# bound is CYCLE_CONSULT_BUDGET, enforced by run() itself across its fresh + drain phases. The
# DRAIN works the backlog down over ~19 days, RED-first / oldest-first, ~DRAIN_BUDGET/day.
#
# --drain-dry-run: list the CURRENT backlog in drain order + the day-bucket slicing, consulting
# NOTHING and writing NOTHING (a read-only SELECT against the event index). Founder reviews it,
# then arms the real drain by exporting DRAIN_GO=1 (default OFF). Execution: run()'s BACKLOG
# phase consults backlog events ONLY when drain_go_enabled(), RED-first oldest-first, filling
# whatever consult budget remains after the fresh events. Without the flag, backlog events are
# held at applied_state='new' (72 keeps failing NOT DONE over them — intended and honest).
# ---------------------------------------------------------------------------
def drain_backlog_rows(con: sqlite3.Connection,
                       universe: set[str] | None = None) -> list[sqlite3.Row]:
    """READ-ONLY: the current 'new' MATERIAL/RED backlog in DRAIN order.

    Order = RED before MATERIAL, then oldest event_date first within each severity (NULL dates
    last), then ticker/headline for a stable tie-break. Optionally restrict to `universe` (the
    swept set) so off-universe rows are not planned. Consults nothing, writes nothing."""
    rows = con.execute(
        """
        SELECT ticker, event_date, event_type, severity, source, headline
        FROM events
        WHERE applied_state = 'new' AND severity != 'INFO'
        ORDER BY
          CASE severity WHEN 'RED' THEN 0 WHEN 'MATERIAL' THEN 1 ELSE 2 END ASC,
          (event_date IS NULL) ASC,
          event_date ASC,
          ticker ASC,
          headline ASC
        """
    ).fetchall()
    if universe is not None:
        rows = [r for r in rows if (r["ticker"] or "").upper() in universe]
    return rows


def drain_plan(con: sqlite3.Connection, *, budget: int = DRAIN_BUDGET,
               universe: set[str] | None = None) -> dict:
    """Assemble the drain plan (counts by severity, ordered rows, day-bucket slicing).

    Pure read-model over drain_backlog_rows — NO consult, NO write. `budget` slices the ordered
    backlog into ~budget-sized day buckets (day 1 = the first `budget` rows, etc.)."""
    rows = drain_backlog_rows(con, universe=universe)
    by_sev = {"RED": 0, "MATERIAL": 0}
    for r in rows:
        by_sev[r["severity"]] = by_sev.get(r["severity"], 0) + 1
    n = len(rows)
    days = (n + budget - 1) // budget if budget > 0 else (1 if n else 0)
    return {
        "total": n,
        "by_severity": by_sev,
        "budget_per_day": budget,
        "days_to_drain": days,
        "rows": rows,
        "span": ((rows[0]["event_date"] if rows else None),
                 (rows[-1]["event_date"] if rows else None)),
    }


def print_drain_plan(plan: dict, *, top: int = 10) -> None:
    """Print the drain plan (read-only). Shows counts, the ~budget/day slicing, and the first
    `top` rows in drain order (RED first, oldest first)."""
    print("=" * 78)
    print(f"71_refresh_orchestrator — DRAIN DRY-RUN  ({datetime.now():%Y-%m-%d %H:%M})  "
          f"[read-only; consulted NOTHING]")
    print("=" * 78)
    bysev = plan["by_severity"]
    print(f"backlog (applied_state='new', severity!=INFO): {plan['total']} events  "
          f"(RED={bysev.get('RED', 0)}  MATERIAL={bysev.get('MATERIAL', 0)})")
    lo, hi = plan.get("span", (None, None))
    print(f"event_date span: {lo or '—'} .. {hi or '—'}")
    print(f"drain rate: ~{plan['budget_per_day']} consults/day  →  "
          f"~{plan['days_to_drain']} day(s) to fully drain")
    print("-" * 78)
    print(f"DRAIN ORDER (RED first, then MATERIAL; oldest event_date first) — top {top}:")
    budget = max(1, plan["budget_per_day"])
    for i, r in enumerate(plan["rows"][:top]):
        day = i // budget + 1
        subj = (r["headline"] or "")[:64]
        print(f"  {i+1:>3}. [day {day}] {r['severity']:<8} {r['event_date'] or '????-??-??'}  "
              f"{r['ticker']:<12} {r['event_type']:<10} {subj}")
    if plan["total"] > top:
        print(f"  … and {plan['total'] - top} more (full order available in the query).")
    print("-" * 78)
    print("This is a PLAN ONLY. No consult ran, no state changed. To START the real drain, set "
          "DRAIN_GO=1 (default OFF).")
    print("=" * 78)


def drain_go_enabled() -> bool:
    """True iff the founder has explicitly armed the real drain (env DRAIN_GO=1). Default OFF."""
    import os
    return os.environ.get("DRAIN_GO", "0") == "1"


# ---------------------------------------------------------------------------
# Delta decision
# ---------------------------------------------------------------------------
def decide_delta(ticker: str, fm: dict, ev: sqlite3.Row,
                 injected: dict | None) -> dict:
    """Return a decision dict:
        {tier: "L1"|"L2", proposed: {...}, current: {...}, rationale, cites_principles}

    REAL runs consult 32_consult_brain.py --corpus binding for cited principles and
    reconcile the event with the dossier's current grade. For the deterministic exit
    gate, an `injected` decision (from --test or --inject-decision) is used verbatim —
    this is the only fabricated path and is clearly a fixture.
    """
    current = {
        "verdict_v2": (fm.get("verdict_v2") or fm.get("verdict") or "").upper() or None,
        "conviction_level": _to_int(fm.get("conviction_level")),
        "rank": None,  # rank is dashboard-derived; the loop never reads/writes it.
    }
    if injected is not None:
        proposed = {
            "verdict_v2": (injected.get("verdict_v2") or current["verdict_v2"]),
            "conviction_level": injected.get("conviction_level", current["conviction_level"]),
            "rank": injected.get("rank", current["rank"]),
        }
        tier = _classify_tier(current, proposed)
        return {
            "tier": tier,
            "current": current,
            "proposed": proposed,
            "rationale": injected.get("rationale", ""),
            "cites_principles": injected.get("cites_principles", []),
        }

    # ---- real path: consult the binding vault for citations ----
    cites = _consult_binding_slugs(fm, ev)
    # Default real-run posture: a MATERIAL event with no forced verdict/conviction delta
    # is an L1 one-line refresh. A RED governance event is escalated to an L2 proposal
    # (verdict change) so a human reviews it; never auto-applied.
    proposed = dict(current)
    rationale = (f"{ev['event_type']} ({ev['severity']}) on {ev['event_date']}: "
                 f"{ev['headline']}")
    if ev["severity"] == "RED":
        proposed = {"verdict_v2": "AVOID",
                    "conviction_level": min(current["conviction_level"] or 2, 2),
                    "rank": current["rank"]}
        rationale = "GOVERNANCE-RED escalation → human review. " + rationale
    tier = _classify_tier(current, proposed)
    return {"tier": tier, "current": current, "proposed": proposed,
            "rationale": rationale, "cites_principles": cites}


def _classify_tier(current: dict, proposed: dict) -> str:
    """L2 if ANY of verdict_v2 / conviction_level / rank changes; else L1."""
    for k in ("verdict_v2", "conviction_level", "rank"):
        if proposed.get(k) != current.get(k):
            return "L2"
    return "L1"


def _consult_binding_slugs(fm: dict, ev: sqlite3.Row) -> list[str]:
    """Call 32_consult_brain.py --corpus binding and return real principle slugs.

    On any failure (offline, thin vault) returns [] — never fabricates a slug."""
    company = fm.get("company") or fm.get("ticker") or ""
    model = (fm.get("brain_model") or fm.get("model") or "general").split("(")[0].strip()
    out = STATE_DIR / f"_brain_{fm.get('ticker','x')}.json"
    cmd = [
        sys.executable, str(SCRIPT_DIR / "32_consult_brain.py"),
        "--company", company, "--model", model or "general",
        "--step", "conviction", "--corpus", "binding-desk",
        "--json-out", str(out),
    ]
    try:
        subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True,
                       text=True, timeout=120, check=True)
        data = json.loads(out.read_text())
        slugs = [p.get("slug") for p in data.get("principles", []) if p.get("slug")]
        return [s for s in slugs if s]
    except Exception:
        return []
    finally:
        try:
            out.unlink()
        except OSError:
            pass


def _to_int(v) -> int | None:
    try:
        return int(float(str(v)))
    except (TypeError, ValueError):
        return None


# ===========================================================================
# Phase-3 IV-EVENT RE-GRADE — targeted Stage-3 re-grade when an EARNING-POWER
# event lands. Re-enters the Stage-3 machinery for ONE ticker:
#   binding consult -> 80_estimate_iv (PRICE-FREE) -> conviction gates -> MoS recompute
#   (price ONLY for MoS, NEVER for IV) -> verdict re-derive -> board sanity-check ->
#   routing (FOREVER-promotion -> pending gate; everything else -> auto path).
#
# A price/FII event does NOT enter here (the gate returns False), so IV stays EXACTLY as
# the frontmatter has it — proven in --test. maker≠checker: 72 re-derives independently;
# this branch shares NO decision code with 72.
# ===========================================================================
# Conviction gates (judgment, mirrors the v2 rubric in run_held34_dossier_batch.infer_*):
#   no moat -> conviction 1; weak FCF (<2 positive yrs) or ROIC<12% -> cap at 2;
#   bank with ROE<cost-of-equity -> cap at 2. Conservative when an input is unknown.
ROIC_FLOOR = 12.0            # ROIC/ROCE below this caps conviction at 2 (v2 rubric)
KE_FOR_BANK_CAP = 13.0       # bank ROE below ~Ke (%, conservative) caps conviction at 2


def _fund_record(ticker: str, fm: dict, fundamentals: dict | None) -> dict:
    """Resolve a fundamentals record for the conviction gates (PRICE-FREE fields only).

    Reuses 80_estimate_iv's resolver so the maker reads fundamentals from ONE place. An
    explicit `fundamentals` arg (tests) wins; else the on-disk store + fm fallbacks."""
    try:
        import importlib
        m80 = importlib.import_module("80_estimate_iv")
    except Exception:
        m80 = None
    if m80 is not None and hasattr(m80, "_fund_for"):
        return m80._fund_for(ticker, fm, fundamentals)
    # Degrade: if 80 can't import, use the explicit record or fm fundamentals only.
    rec = dict(fundamentals or {})
    for k in ("roce_pct", "roe_pct", "fcf_positive_years", "moat", "filter_2_moat"):
        if k not in rec and fm.get(k) is not None:
            rec[k] = fm.get(k)
    return rec


def apply_conviction_gates(fm: dict, rec: dict, model: str,
                           base_conv: int) -> tuple[int, list[str]]:
    """Apply the v2 conviction gates to a starting conviction. Returns (conv, notes).

    Conservative: an UNKNOWN input never RAISES conviction; gaps only ever cap it (and are
    documented in `notes`). Caller passes the dossier's current conviction as `base_conv`."""
    conv = max(1, min(int(base_conv or 2), 5))
    notes: list[str] = []

    # moat read: explicit filter_2_moat ('fail'/'partial'/'pass') or a moat tag.
    moat = (str(fm.get("filter_2_moat") or fm.get("moat") or "")).strip().lower()
    if moat in ("fail", "none", "no-moat", "no moat"):
        conv = 1
        notes.append("no-moat -> conviction 1")

    ret = parse_float(rec.get("roce_pct"), None)
    if ret is None:
        ret = parse_float(rec.get("roe_pct"), None)
    if ret is not None and ret < ROIC_FLOOR:
        if conv > 2:
            notes.append(f"ROIC/ROE {ret:.1f}%<{ROIC_FLOOR}% -> cap conviction at 2")
        conv = min(conv, 2)

    fcf_pos = _to_int(rec.get("fcf_positive_years"))
    if fcf_pos is not None and fcf_pos < 2:
        if conv > 2:
            notes.append(f"weak FCF ({fcf_pos} positive yrs) -> cap conviction at 2")
        conv = min(conv, 2)

    if model in ("bank", "insurance"):
        roe = parse_float(rec.get("roe_pct"), None)
        if roe is not None and roe < KE_FOR_BANK_CAP:
            if conv > 2:
                notes.append(f"bank ROE {roe:.1f}%<~Ke {KE_FOR_BANK_CAP}% -> cap at 2")
            conv = min(conv, 2)

    return max(1, conv), notes


def rederive_verdict(fm: dict, *, conv: int, mos: float, req_mos: float,
                     iv_base: float, model: str, rec: dict) -> str:
    """Re-derive the v2 verdict from the new grade. REUSES the existing scheme — does NOT
    invent a new one (mirrors run_held34_dossier_batch.build_grade's verdict logic).

    Posture (conservative, demotion-friendly; promotion to FOREVER is NEVER auto-derived
    here — FOREVER stays a human gate handled in iv_event_regrade's routing):
      * moat fail AND deeply overpriced (MoS < -30) -> AVOID
      * MoS < -50 (wildly overpriced vs the NEW IV) -> AVOID
      * circle fail -> TOO_HARD
      * otherwise KEEP the current verdict tier (we re-price, we don't re-rate up).
    The current verdict is the anchor; IV-event re-grades MOVE the number and may DEMOTE,
    but never auto-promote a tier."""
    current = (fm.get("verdict_v2") or fm.get("verdict") or "WATCH").upper()
    if current not in {"FOREVER", "COMPOUND", "WATCH", "AVOID", "TOO_HARD"}:
        current = "WATCH"
    moat = (str(fm.get("filter_2_moat") or fm.get("moat") or "")).strip().lower()
    circle = (str(fm.get("filter_1_circle") or "")).strip().lower()

    verdict = current
    if circle == "fail":
        return "TOO_HARD"
    if moat in ("fail", "none") and mos < -30:
        verdict = "AVOID"
    elif mos < -50:
        verdict = "AVOID"
    # A genuinely cheap, high-conviction name does NOT get auto-promoted to FOREVER/COMPOUND
    # here; that is the strict human gate. We only ever hold or demote relative to `current`.
    return verdict


def board_sanity_check(ticker: str, verdict_v2: str, *, company: str, brain_model: str,
                       conviction: int, mos_pct: float | None,
                       board_checker=None, panel_runner=None) -> dict:
    """Independent-of-IV board sanity-check on the PROPOSED verdict WORD.

    Maps verdict_v2 -> col-N word, then: if the ticker has a board decision, runs
    coln_board_align.board_aligned; else runs coln_director_panel.run_panel. Returns
    {aligned: bool, reason, basis}. `board_checker`/`panel_runner` are injectable for the
    offline test (defaults call the real helpers). Degrade-safe: any failure -> aligned True
    with a 'could not verify' note (we never BLOCK on a board outage, but we DO block on a
    confirmed contradiction)."""
    try:
        from coln_verdict_word import verdict_word
        word = verdict_word(verdict_v2, status=None, margin_of_safety_pct=mos_pct,
                            required_mos_pct=None)
    except Exception as exc:  # noqa: BLE001
        return {"aligned": True, "reason": f"verdict_word unavailable ({exc})",
                "basis": None}

    # 1. board decision path
    try:
        if board_checker is None:
            import coln_board_align as cba
            board_checker = cba.board_aligned
        bd = board_checker(ticker, word)
        if bd.get("has_decision"):
            return {"aligned": bool(bd.get("aligned")),
                    "reason": bd.get("reason"), "basis": bd.get("board_basis")}
    except Exception as exc:  # noqa: BLE001
        return {"aligned": True, "reason": f"board check unavailable ({exc})",
                "basis": None}

    # 2. no board decision -> 3-director panel
    try:
        if panel_runner is None:
            import coln_director_panel as cdp
            panel_runner = cdp.run_panel
        pr = panel_runner(ticker, word, company=company, brain_model=brain_model,
                          verdict_v2=verdict_v2, conviction=conviction, mos_pct=mos_pct)
        return {"aligned": bool(pr.get("aligned")),
                "reason": pr.get("reason"), "basis": pr.get("board_basis")}
    except Exception as exc:  # noqa: BLE001
        return {"aligned": True, "reason": f"panel unavailable ({exc})", "basis": None}


def iv_event_regrade(ticker: str, fm: dict, body: str, ev,
                     *, estimator=None, board_checker=None, panel_runner=None,
                     fundamentals: dict | None = None) -> dict:
    """Targeted Stage-3 re-grade for an EARNING-POWER event on ONE ticker.

    Returns a decision dict shaped like decide_delta's output PLUS IV fields:
      {tier, current, proposed:{verdict_v2, conviction_level, rank, iv_low, iv_base,
       iv_high}, rationale, cites_principles, needs_review:bool, iv_basis, board}

    Steps:
      1. 80_estimate_iv (PRICE-FREE) -> new (iv_low, iv_base, iv_high) + REAL cited slugs.
         needs_review from 80 (ungrounded / no-IV) is carried; we never fabricate an IV.
      2. conviction gates (apply_conviction_gates).
      3. MoS recompute: mos = (iv_base − cur_price)/iv_base. cur_price is read HERE ONLY for
         MoS (NOT for IV — IV was computed price-free in step 1). buy_below from REQ_MOS.
      4. re-derive verdict (rederive_verdict) — hold-or-demote, never auto-promote a tier.
      5. board sanity-check on the proposed verdict word; a confirmed contradiction ->
         needs_review (do NOT auto-apply a board-contradicting flip).
    `estimator` is injectable (defaults to 80_estimate_iv.estimate_iv) so the test runs
    offline with a fake. No writes happen here — this only DECIDES."""
    company = fm.get("company") or ticker
    # model resolution mirrors 80 (normalize_brain_model); keep a local copy for gates.
    try:
        from dossier_fm import normalize_brain_model
        model = normalize_brain_model(fm, body)
    except Exception:
        model = (fm.get("brain_model") or "general").split("(")[0].strip()

    current = {
        "verdict_v2": (fm.get("verdict_v2") or fm.get("verdict") or "").upper() or None,
        "conviction_level": _to_int(fm.get("conviction_level")),
        "rank": None,
    }

    # ---- 1. price-free IV ----
    if estimator is None:
        import importlib
        m80 = importlib.import_module("80_estimate_iv")
        estimator = m80.estimate_iv
    iv = estimator(ticker, fm, body, fundamentals=fundamentals)
    iv_low = iv.get("iv_low") or 0
    iv_base = iv.get("iv_base") or 0
    iv_high = iv.get("iv_high") or 0
    cites = list(iv.get("cites_principles") or [])
    needs_review = bool(iv.get("needs_review"))
    iv_basis = iv.get("basis") or ""

    # ---- 2. conviction gates ----
    rec = _fund_record(ticker, fm, fundamentals)
    base_conv = current["conviction_level"] or 2
    conv, conv_notes = apply_conviction_gates(fm, rec, model, base_conv)

    # ---- 3. MoS recompute (cur_price ONLY for MoS; IV already price-free) ----
    cur_price = parse_float(fm.get("current_price"), 0) or 0
    req_mos = REQ_MOS_BY_CONV.get(conv, 25)
    if iv_base:
        mos = round((iv_base - cur_price) / iv_base * 100, 1)
        buy_below = int(round(iv_base * (1 - req_mos / 100)))
    else:
        mos = 0.0
        buy_below = 0
        needs_review = True            # no usable IV -> must review, never auto-apply

    # ---- 4. re-derive verdict (hold-or-demote) ----
    new_verdict = rederive_verdict(fm, conv=conv, mos=mos, req_mos=req_mos,
                                   iv_base=iv_base, model=model, rec=rec)

    # ---- 5. board sanity-check on the proposed word ----
    board = board_sanity_check(
        ticker, new_verdict, company=company, brain_model=model, conviction=conv,
        mos_pct=mos, board_checker=board_checker, panel_runner=panel_runner)
    if board.get("aligned") is False:
        needs_review = True            # board contradiction -> human review, never auto-apply

    proposed = {
        "verdict_v2": new_verdict,
        "conviction_level": conv,
        "rank": current["rank"],
        "iv_low": int(iv_low) if iv_low else 0,
        "iv_base": int(iv_base) if iv_base else 0,
        "iv_high": int(iv_high) if iv_high else 0,
        "mos": mos,
        "buy_below": buy_below,
    }
    rationale_bits = [
        f"IV-event re-grade: {ev['event_type']} ({ev['severity']}) {ev['event_date']}: "
        f"{ev['headline']}",
        f"new IV ₹{proposed['iv_base']} (method via 80; price-free)",
    ]
    if conv_notes:
        rationale_bits.append("conviction: " + "; ".join(conv_notes))
    if board.get("reason"):
        rationale_bits.append("board: " + str(board["reason"]))
    rationale = ". ".join(rationale_bits)

    tier = _classify_tier(current, proposed)
    return {
        "tier": tier,
        "current": current,
        "proposed": proposed,
        "rationale": rationale,
        "cites_principles": cites,
        "needs_review": needs_review,
        "iv_basis": iv_basis,
        "board": board,
        "is_iv_event": True,
    }


# ---------------------------------------------------------------------------
# Head patch (the exact grade that WOULD be applied on L2 approval)
# ---------------------------------------------------------------------------
def build_head_patch(ticker: str, fm: dict, proposed: dict, body: str,
                     cites: list[str], thesis: str) -> dict | None:
    """Assemble a full v2 grade dict (apply_head_window_grade-consumable).

    Pulls IV / price from existing frontmatter; recomputes buy_below & required_mos from
    the PROPOSED conviction. This is what a human's single apply run would write — it is
    stored in the proposal, NOT applied here.

    REFUSES (returns None) when no usable intrinsic value exists (iv_base == 0). A
    zero-IV patch would emit iv_base/buy_below/sell_target=0 that slips past the
    mechanical schema gate (validate_grade rejects None/missing, not zeros). Rather than
    propose a bogus all-zero grade, we skip the name; the caller logs that it needs a
    manual dossier. (Defense-in-depth: 72_verify_refresh also FAILs any iv_base==0 patch.)
    """
    from dossier_fm import get_iv_triple, parse_float  # local import: reuse, no dup

    conv = proposed.get("conviction_level") or _to_int(fm.get("conviction_level")) or 2
    # IV PROVENANCE (the load-bearing distinction):
    #   * IV-event re-grade -> proposed carries a NEW price-free IV (iv_base/iv_low/iv_high
    #     from 80_estimate_iv). Use it verbatim so the head_patch carries the NEW number.
    #   * any other event (price/FII/L1/L2) -> proposed carries NO iv_base, so we read the
    #     EXISTING frontmatter IV via get_iv_triple. This is what guarantees a price/FII
    #     event leaves IV EXACTLY as it was (proven in --test).
    if proposed.get("iv_base"):
        iv_base = float(proposed["iv_base"])
        iv_low = float(proposed.get("iv_low") or round(iv_base * 0.8))
        iv_high = float(proposed.get("iv_high") or round(iv_base * 1.25))
    else:
        iv_low, iv_base, iv_high = get_iv_triple(fm, body)
    if not iv_base:
        return None  # no usable IV — cannot propose; caller skips + logs
    cur_price = parse_float(fm.get("current_price"), 0) or 0
    req_mos = REQ_MOS_BY_CONV.get(conv, 25)
    buy_below = int(round(iv_base * (1 - req_mos / 100))) if iv_base else 0
    mos = round((iv_base - cur_price) / iv_base * 100, 1) if iv_base else 0.0
    return {
        "ticker": ticker,
        "company": fm.get("company") or ticker,
        "brain_model": (fm.get("brain_model") or fm.get("model") or "general"),
        "understanding": fm.get("understanding") or "in",
        "conviction_level": conv,
        "verdict": proposed.get("verdict_v2") or (fm.get("verdict") or "WATCH"),
        "iv_low": int(iv_low), "iv_base": int(iv_base), "iv_high": int(iv_high),
        "margin_of_safety_pct": mos,
        "required_mos_pct": req_mos,
        "buy_below": buy_below,
        "sell_target": int(iv_high),
        "current_price": cur_price,
        "clears_bar": mos >= req_mos,
        "cites_principles": cites,
        "one_line_thesis": thesis,
    }


# ---------------------------------------------------------------------------
# Write-back: L1 head edit, L2 proposal, refresh log
# ---------------------------------------------------------------------------
def log_row(row: dict, log_path: Path = REFRESH_LOG) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_pending(ticker: str, ev: sqlite3.Row, decision: dict,
                  head_patch: dict, pending_dir: Path = PENDING_DIR) -> Path:
    pending_dir.mkdir(parents=True, exist_ok=True)
    proposal = {
        "ticker": ticker,
        "detected_at": datetime.now().isoformat(timespec="seconds"),
        "event": {
            "date": ev["event_date"], "type": ev["event_type"],
            "severity": ev["severity"], "source": ev["source"],
            "url": ev["url"], "headline": ev["headline"],
        },
        "current": decision["current"],
        "proposed": decision["proposed"],
        "rationale": decision["rationale"],
        "cites_principles": decision["cites_principles"],
        "status": "PENDING",
        "head_patch": head_patch,
    }
    out = pending_dir / f"{ticker}.json"
    out.write_text(json.dumps(proposal, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def days_stale(fm: dict, today: date) -> int:
    v = (fm.get("last_event_checked") or fm.get("graded") or "")[:10]
    try:
        return (today - date.fromisoformat(v)).days
    except ValueError:
        return -1


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def run(db_path: Path, *, apply: bool, apply_sheet: bool,
        injected: dict | None = None, only_ticker: str | None = None,
        pending_dir: Path = PENDING_DIR, log_path: Path = REFRESH_LOG,
        state_md: Path = STATE_MD, coln_runner=subprocess.run,
        iv_estimator=None, board_checker=None, panel_runner=None,
        iv_fundamentals: dict | None = None, ledger_emit=None) -> dict:
    """Orchestrate one refresh cycle. The Phase-3 IV-event injectables
    (iv_estimator / board_checker / panel_runner / iv_fundamentals) default to the real
    80_estimate_iv + board/panel helpers; the self-test injects fakes so the IV-event
    branch runs offline with NO network and NO real dossier/sheet writes.

    PW-21: `ledger_emit` is the decision-ledger writer used at each graded-field APPLY
    point. It defaults to the real append-only decision_ledger.emit (writes
    data/ledger/decision_ledger.jsonl); the self-test injects a capturing stub so rows can
    be asserted with no real write. It is called ONLY on a real --apply that moves a graded
    field, and a ledger failure is loud but never aborts the apply."""
    today = date.today()
    today_iso = today.isoformat()
    if ledger_emit is None:
        ledger_emit = decision_ledger.emit

    if loop_paused(state_md):
        print("[71_refresh] STATE.md kill-switch ACTIVE (loop-pause-all). No-op, exit 0.")
        return {"paused": True, "stamped": [], "applied_l1": [], "queued_l2": []}

    con = connect(db_path)
    ensure_processed_column(con)   # PW-20: guarantee the processed-watermark column exists
    dossiers = load_all_dossiers()
    universe = sweep_tickers()
    if only_ticker:
        universe = {only_ticker.upper()} & universe or {only_ticker.upper()}

    summary = {"paused": False, "mode": "apply" if apply else "dry-run",
               "stamped": [], "applied_l1": [], "queued_l2": [], "skipped": [],
               "coln_refreshed": [], "consults": 0, "processed": [],
               "budget_deferred": [], "backlog_held": []}

    # =======================================================================
    # PHASE A (PW-20 review fix): sweep + stamp CHECKED + collect triage candidates.
    # Every swept name is stamped exactly as before (checked ≠ processed); the consult-bearing
    # work is deferred to the budgeted phases below so ONE cycle can never consult unbounded.
    # Pre-fix, this loop consulted inline per ticker — with the date-gate decoupled that meant
    # ~181 backlog consults (~1.45M tokens) in a single un-interruptible armed pass. Now: FRESH
    # events (within FRESH_EVENT_GRACE_DAYS) are the normal daily path; BACKLOG events drain
    # only under DRAIN_GO=1; both phases share CYCLE_CONSULT_BUDGET.
    # =======================================================================
    fresh_q: list[tuple] = []       # (ticker, fm, body, stale, ev) — per-ticker FRESH head
    backlog_q: list[tuple] = []     # (ticker, fm, body, stale, ev) — per-ticker BACKLOG head
    for ticker in sorted(universe):
        if ticker not in dossiers:
            summary["skipped"].append((ticker, "no-dossier"))
            continue
        fp, fm, text = dossiers[ticker]
        body = text  # full text; get_iv_triple/extract operate on body-only internally

        # PW-20: `since` is the FETCH-freshness lower bound (for logging / onboarding backfill);
        # it does NOT gate the regrade queue. Triage candidates come from open_triage_events,
        # which keys purely on applied_state='new' AND severity!='INFO' — so a backdated MATERIAL
        # event older than the fetch cursor is still caught (this is the 461-backlog fix).
        since = dossier_since(fm, con, ticker)
        events = open_triage_events(con, ticker)

        # L0: stamp the CHECKED cursor for EVERY swept held name (proves "we looked") — always,
        # whether or not this name's event gets consulted this cycle (review-fix item 4). This is
        # distinct from the PROCESSED watermark (stamped only when an event is actually routed).
        stamp_swept(con, ticker, today_iso)
        summary["stamped"].append(ticker)
        stale = days_stale(fm, today)

        if not events:
            log_row({"ts": today_iso, "ticker": ticker, "status": "stamped",
                     "event_date": None, "event_type": None, "severity": None,
                     "source": None, "days_stale": stale, "proposed_delta": None,
                     "since": since, "mode": summary["mode"]}, log_path)
            continue

        # ONE event per ticker per cycle (pending_reviews/<TICKER>.json is one file per name —
        # two routings in a cycle would clobber the first proposal). A ticker with BOTH fresh
        # and backlog events enters the FRESH queue only (the daily job outranks the drain);
        # its backlog surfaces on a later cycle once no fresh event remains. The [0] heads
        # keep open_triage_events' RED-first / oldest-first per-ticker order.
        fresh, backlog = _split_fresh_backlog(events, today)
        if fresh:
            fresh_q.append((ticker, fm, body, stale, fresh[0]))
        elif backlog:
            backlog_q.append((ticker, fm, body, stale, backlog[0]))
    con.commit()                    # CHECKED stamps are durable before any consult fires

    # Global drain-order key ACROSS tickers (mirrors drain_backlog_rows' ORDER BY: RED first,
    # NULL event_date last, oldest first, ticker tie-break).
    def _queue_key(item: tuple):
        ev = item[4]
        return (0 if ev["severity"] == "RED" else 1,
                ev["event_date"] is None,
                str(ev["event_date"] or ""),
                item[0])
    fresh_q.sort(key=_queue_key)
    backlog_q.sort(key=_queue_key)

    # =======================================================================
    # PHASE B: FRESH events — the normal daily path, budget-capped. Each processed event costs
    # exactly ONE consult in a real run (the IV-event estimator+binding consult, or
    # decide_delta's binding consult), so counting processed events == counting consults; the
    # counter charges BEFORE the consult so a mid-event crash can never under-count. A fresh
    # event deferred by the budget stays 'new'; if deferral persists past the grace window it
    # ages into 72's stale-backlog gate → NOT DONE — the honest signal that fresh inflow
    # exceeds the daily budget.
    # =======================================================================
    for ticker, fm, body, stale, ev in fresh_q:
        if summary["consults"] >= CYCLE_CONSULT_BUDGET:
            summary["budget_deferred"].append((ticker, ev["event_date"], ev["severity"]))
            log_row({"ts": today_iso, "ticker": ticker, "status": "budget-deferred",
                     "event_date": ev["event_date"], "event_type": ev["event_type"],
                     "severity": ev["severity"], "source": ev["source"],
                     "days_stale": stale, "proposed_delta": None,
                     "mode": summary["mode"]}, log_path)
            continue
        summary["consults"] += 1
        summary["processed"].append((ticker, ev["severity"], ev["event_date"], "fresh"))
        _triage_one(ticker, fm, body, stale, ev, con=con, apply=apply,
                    apply_sheet=apply_sheet, injected=injected, pending_dir=pending_dir,
                    log_path=log_path, today_iso=today_iso, summary=summary,
                    coln_runner=coln_runner, iv_estimator=iv_estimator,
                    board_checker=board_checker, panel_runner=panel_runner,
                    iv_fundamentals=iv_fundamentals, ledger_emit=ledger_emit)

    # =======================================================================
    # PHASE C: BACKLOG events — the founder-gated drain. Consulted ONLY under DRAIN_GO=1,
    # RED-first oldest-first, filling whatever budget remains after fresh. Without the flag:
    # NOT consulted, NOT stamped processed, left at applied_state='new' — 72 keeps failing
    # NOT DONE with the backlog count, the intended honest state until the founder arms it.
    # =======================================================================
    if backlog_q and drain_go_enabled():
        for ticker, fm, body, stale, ev in backlog_q:
            if summary["consults"] >= CYCLE_CONSULT_BUDGET:
                summary["budget_deferred"].append((ticker, ev["event_date"], ev["severity"]))
                log_row({"ts": today_iso, "ticker": ticker, "status": "budget-deferred",
                         "event_date": ev["event_date"], "event_type": ev["event_type"],
                         "severity": ev["severity"], "source": ev["source"],
                         "days_stale": stale, "proposed_delta": None,
                         "mode": summary["mode"]}, log_path)
                continue
            summary["consults"] += 1
            summary["processed"].append((ticker, ev["severity"], ev["event_date"], "drain"))
            _triage_one(ticker, fm, body, stale, ev, con=con, apply=apply,
                        apply_sheet=apply_sheet, injected=injected, pending_dir=pending_dir,
                        log_path=log_path, today_iso=today_iso, summary=summary,
                        coln_runner=coln_runner, iv_estimator=iv_estimator,
                        board_checker=board_checker, panel_runner=panel_runner,
                        iv_fundamentals=iv_fundamentals, ledger_emit=ledger_emit)
    elif backlog_q:
        for ticker, fm, body, stale, ev in backlog_q:
            summary["backlog_held"].append((ticker, ev["event_date"], ev["severity"]))
            log_row({"ts": today_iso, "ticker": ticker, "status": "backlog-held",
                     "event_date": ev["event_date"], "event_type": ev["event_type"],
                     "severity": ev["severity"], "source": ev["source"],
                     "days_stale": stale, "proposed_delta": None,
                     "mode": summary["mode"]}, log_path)
        print(f"[71_refresh] {len(backlog_q)} backlog ticker(s) HELD un-consulted "
              f"(DRAIN_GO not set; 72 keeps reporting them until the founder arms the drain).")

    if summary["consults"] or summary["budget_deferred"]:
        print(f"[71_refresh] consults this cycle: {summary['consults']} "
              f"(budget {CYCLE_CONSULT_BUDGET}; deferred {len(summary['budget_deferred'])})")

    con.commit()
    con.close()
    return summary


def _triage_one(ticker: str, fm: dict, body: str, stale: int, ev, *, con, apply: bool,
                apply_sheet: bool, injected: dict | None, pending_dir: Path,
                log_path: Path, today_iso: str, summary: dict, coln_runner,
                iv_estimator=None, board_checker=None, panel_runner=None,
                iv_fundamentals: dict | None = None, ledger_emit=None) -> None:
    """Process ONE selected triage event for one ticker (run()'s old inline loop body, extracted
    verbatim for the PW-20 review fix). In a REAL run this costs exactly ONE consult — either the
    IV-event estimator + binding consult, or decide_delta's binding consult — which is why run()
    charges CYCLE_CONSULT_BUDGET before calling it. Every routing invariant lives here unchanged:
    the IV-event branch, L2 gating to pending_reviews, L1 apply + col-N chain, the FOREVER human
    gate (inside _handle_iv_event), and stamp_processed on actual routing."""
    # ---- Phase-3 IV-EVENT branch (ADDITIVE; fires before the generic delta) ----
    # An EARNING-POWER event re-enters the Stage-3 machinery (binding consult + 80 +
    # conviction gates + board check) and carries the NEW price-free IV. A MATERIAL
    # event that is NOT earning-power (price/FII/etc.) falls through to the EXISTING
    # decide_delta path and leaves IV untouched. The injected-decision test path skips
    # the IV branch (injected decisions are explicit fixtures, never auto-IV).
    is_ep, ep_reason = (False, "")
    if injected is None:
        is_ep, ep_reason = is_earning_power_event(ev)
    if is_ep:
        _handle_iv_event(
            ticker, fm, body, ev, con=con, apply=apply, pending_dir=pending_dir,
            log_path=log_path, today_iso=today_iso, stale=stale, summary=summary,
            ep_reason=ep_reason,
            estimator=iv_estimator, board_checker=board_checker,
            panel_runner=panel_runner, fundamentals=iv_fundamentals,
            ledger_emit=ledger_emit)
        con.commit()
        return

    decision = decide_delta(ticker, fm, ev, injected)
    thesis = (decision["rationale"] or
              f"Refresh: {ev['event_type']} on {ev['event_date']}.")[:240]
    delta = {"verdict_v2": [decision["current"]["verdict_v2"],
                            decision["proposed"]["verdict_v2"]],
             "conviction_level": [decision["current"]["conviction_level"],
                                  decision["proposed"]["conviction_level"]]}

    if decision["tier"] == "L2":
        head_patch = build_head_patch(ticker, fm, decision["proposed"], body,
                                      decision["cites_principles"], thesis)
        if head_patch is None:
            # No usable IV → cannot build a valid proposal. Do NOT emit zeros and do
            # NOT advance the event past 'new'; flag for a manual dossier and move on.
            summary["skipped"].append((ticker, "no-IV"))
            log_row({"ts": today_iso, "ticker": ticker, "status": "skipped-no-IV",
                     "event_date": ev["event_date"], "event_type": ev["event_type"],
                     "severity": ev["severity"], "source": ev["source"],
                     "days_stale": stale, "proposed_delta": delta,
                     "mode": summary["mode"]}, log_path)
            print(f"[SKIP] {ticker}: no usable IV in dossier — cannot propose a grade. "
                  f"Needs a manual dossier/IV before this event can be routed.")
            return
        out = write_pending(ticker, ev, decision, head_patch, pending_dir)
        mark_event_state(con, ev, "queued-L2")
        # PW-20: an event was actually ROUTED → advance the processed watermark (distinct
        # from the checked stamp). Use the event's own date (today when it is undated).
        stamp_processed(con, ticker, ev["event_date"] or today_iso)
        con.commit()
        summary["queued_l2"].append((ticker, str(out)))
        log_row({"ts": today_iso, "ticker": ticker, "status": "queued-L2",
                 "event_date": ev["event_date"], "event_type": ev["event_type"],
                 "severity": ev["severity"], "source": ev["source"],
                 "days_stale": stale, "proposed_delta": delta,
                 "mode": summary["mode"]}, log_path)
        print(f"[L2] {ticker}: verdict/conviction delta → PENDING proposal {out.name} "
              f"(NOT applied; dossier head & Sheet untouched)")
        return

    # ---- L1: one-line refresh, no rank change ----
    # Guard: even an L1 refresh writes a head patch (one-line thesis + stamp); if the
    # dossier has no usable IV the patch would carry zeros, so skip + flag instead.
    if build_head_patch(ticker, fm, decision["proposed"], body,
                        decision["cites_principles"], thesis) is None:
        summary["skipped"].append((ticker, "no-IV"))
        log_row({"ts": today_iso, "ticker": ticker, "status": "skipped-no-IV",
                 "event_date": ev["event_date"], "event_type": ev["event_type"],
                 "severity": ev["severity"], "source": ev["source"],
                 "days_stale": stale, "proposed_delta": None,
                 "mode": summary["mode"]}, log_path)
        print(f"[SKIP] {ticker}: no usable IV in dossier — cannot apply L1 refresh. "
              f"Needs a manual dossier/IV.")
        return
    if apply:
        _apply_l1(ticker, fm, body, decision, thesis, ev, apply_sheet,
                  ledger_emit=ledger_emit)
        mark_event_state(con, ev, "applied-L1")
        # PW-20: routed (applied-L1) → advance the processed watermark.
        stamp_processed(con, ticker, ev["event_date"] or today_iso)
        con.commit()
        status = "applied-L1"
    else:
        status = "applied-L1(dry-run)"
    summary["applied_l1"].append((ticker, status))
    log_row({"ts": today_iso, "ticker": ticker, "status": status,
             "event_date": ev["event_date"], "event_type": ev["event_type"],
             "severity": ev["severity"], "source": ev["source"],
             "days_stale": stale, "proposed_delta": None,
             "mode": summary["mode"]}, log_path)
    print(f"[L1] {ticker}: one-line refresh ({status})")

    # ---- wire the missing link: refresh THIS ticker's col-N 📰 segment ----
    # Fire the 77 re-synth → 79 re-publish chain ONLY on a real apply (a dry-run
    # orchestrator run must NOT spawn a real re-synth/publish). The chain is
    # L1-SAFE: single ticker, never re-ranks, never touches verdict/conviction,
    # writes only col N. A chain failure does NOT revert the already-applied L1
    # edit — it is logged and the orchestrator keeps going (never crashes).
    if apply:
        chain = enqueue_coln_refresh(ticker, apply_sheet=apply_sheet,
                                     runner=coln_runner)
        summary.setdefault("coln_refreshed", []).append((ticker, chain))
        log_row({"ts": today_iso, "ticker": ticker, "status": "coln-refresh",
                 "event_date": ev["event_date"], "event_type": ev["event_type"],
                 "severity": ev["severity"], "source": ev["source"],
                 "days_stale": stale, "proposed_delta": None,
                 "coln_chain": chain, "mode": summary["mode"]}, log_path)
        if chain.get("ok"):
            print(f"[L1→colN] {ticker}: 77 re-synth → 79 re-publish "
                  f"(dry_run={chain.get('dry_run')}, wrote={chain.get('wrote')})")
        else:
            print(f"[L1→colN] {ticker}: chain FAILED at stage "
                  f"{chain.get('stage')} — {chain.get('error')} "
                  f"(L1 edit stands; not reverted)", file=sys.stderr)


def _is_forever_promotion(current: dict, proposed: dict) -> bool:
    """True iff this re-grade PROMOTES a non-FOREVER name to FOREVER. That is the SOLE
    human gate — it always routes to pending_reviews, never auto-applies."""
    cur = (current.get("verdict_v2") or "").upper()
    prop = (proposed.get("verdict_v2") or "").upper()
    return prop == "FOREVER" and cur != "FOREVER"


def _handle_iv_event(ticker: str, fm: dict, body: str, ev, *, con, apply: bool,
                     pending_dir: Path, log_path: Path, today_iso: str, stale: int,
                     summary: dict, ep_reason: str,
                     estimator=None, board_checker=None, panel_runner=None,
                     fundamentals: dict | None = None, ledger_emit=None) -> dict:
    """Route an EARNING-POWER event through the IV re-grade. Writes NO live sheet; the only
    real-state writes are (a) an L2 pending proposal JSON and (b) — ONLY under --apply and
    ONLY when NOT a forever-promotion/needs_review — a head-window re-freeze via
    apply_head_window_grade. The whole-set re-rank + publish is the re-rank guard (82),
    gated by RERANK_AUTO (default OFF) — it is NEVER called from here.

    Returns a small status dict (also reflected in `summary`)."""
    import os

    decision = iv_event_regrade(
        ticker, fm, body, ev, estimator=estimator, board_checker=board_checker,
        panel_runner=panel_runner, fundamentals=fundamentals)
    decision.setdefault("cites_principles", [])
    thesis = (decision["rationale"] or
              f"IV-event re-grade: {ev['event_type']} on {ev['event_date']}.")[:240]
    delta = {"verdict_v2": [decision["current"]["verdict_v2"],
                            decision["proposed"]["verdict_v2"]],
             "conviction_level": [decision["current"]["conviction_level"],
                                  decision["proposed"]["conviction_level"]],
             "iv_base": [parse_float(fm.get("iv_base")) or None,
                         decision["proposed"].get("iv_base")]}

    forever_promo = _is_forever_promotion(decision["current"], decision["proposed"])
    needs_review = bool(decision.get("needs_review"))

    # Build the head_patch carrying the NEW price-free IV (or None if no usable IV).
    head_patch = build_head_patch(ticker, fm, decision["proposed"], body,
                                  decision["cites_principles"], thesis)

    # ---- ROUTE A: needs_review OR forever-promotion -> pending_reviews, queue-L2, STOP. ----
    # (FOREVER promotion is the SOLE human gate; a needs_review IV — ungrounded / no-IV /
    #  board-contradiction — must also never auto-apply.)
    if forever_promo or needs_review:
        reason = ("FOREVER-promotion (human gate)" if forever_promo
                  else "needs_review (ungrounded/no-IV/board-contradiction)")
        if head_patch is None:
            # No usable IV at all: do NOT emit zeros; hold the event as 'new' for a manual
            # dossier and log. (Mirrors the existing no-IV skip posture.)
            summary["skipped"].append((ticker, "iv-event-no-IV"))
            log_row({"ts": today_iso, "ticker": ticker, "status": "iv-event-skipped-no-IV",
                     "event_date": ev["event_date"], "event_type": ev["event_type"],
                     "severity": ev["severity"], "source": ev["source"],
                     "days_stale": stale, "proposed_delta": delta,
                     "iv_event_reason": ep_reason, "route_reason": reason,
                     "mode": summary["mode"]}, log_path)
            print(f"[IV-EVENT][SKIP] {ticker}: {reason} but no usable IV — held for manual "
                  f"dossier (not applied).")
            return {"route": "skipped-no-IV", "reason": reason}
        out = write_pending(ticker, ev, decision, head_patch, pending_dir)
        try:
            mark_event_state(con, ev, "queued-L2")
            # PW-20: IV-event routed to pending (queued-L2) → advance processed watermark.
            stamp_processed(con, ticker, ev["event_date"] or today_iso)
        except Exception:
            pass
        summary["queued_l2"].append((ticker, str(out)))
        summary.setdefault("iv_events", []).append((ticker, "pending", reason))
        log_row({"ts": today_iso, "ticker": ticker, "status": "iv-event-queued-L2",
                 "event_date": ev["event_date"], "event_type": ev["event_type"],
                 "severity": ev["severity"], "source": ev["source"], "days_stale": stale,
                 "proposed_delta": delta, "iv_event_reason": ep_reason,
                 "route_reason": reason, "iv_basis": decision.get("iv_basis"),
                 "board": decision.get("board"), "mode": summary["mode"]}, log_path)
        print(f"[IV-EVENT][L2] {ticker}: {reason} -> PENDING {out.name} "
              f"(NOT applied; IV ₹{decision['proposed'].get('iv_base')}; dossier untouched)")
        return {"route": "pending", "reason": reason, "pending": str(out)}

    # ---- ROUTE B: AUTO path (IV change / conviction change / verdict DEMOTION / within-tier
    #      / MoS recompute). Re-freeze the head ONLY under --apply. The whole-set re-rank +
    #      publish is the re-rank guard (82), gated by RERANK_AUTO (default OFF) — not here. ----
    if head_patch is None:
        summary["skipped"].append((ticker, "iv-event-no-IV"))
        log_row({"ts": today_iso, "ticker": ticker, "status": "iv-event-skipped-no-IV",
                 "event_date": ev["event_date"], "event_type": ev["event_type"],
                 "severity": ev["severity"], "source": ev["source"], "days_stale": stale,
                 "proposed_delta": delta, "iv_event_reason": ep_reason,
                 "mode": summary["mode"]}, log_path)
        print(f"[IV-EVENT][SKIP] {ticker}: auto-path but no usable IV — held for manual "
              f"dossier.")
        return {"route": "skipped-no-IV", "reason": "no-IV"}

    rerank_auto = os.environ.get("RERANK_AUTO", "0") == "1"
    if apply:
        # Re-freeze the dossier head with the NEW IV/conviction/verdict/MoS. This is the
        # auto IV re-grade APPLY — it edits ONLY the head window via the existing apply path
        # (NEVER the sheet, NEVER a re-rank). 82 (gated by RERANK_AUTO) does the publish.
        # PW-21: pass the ledger emitter + event provenance so the re-grade records its
        # graded-field deltas (old fm -> new head_patch) as loop-L2 rows.
        _apply_iv_regrade(ticker, fm, body, decision, thesis, head_patch,
                          ledger_emit=ledger_emit, trigger_event_id=_event_ref(ev))
        try:
            mark_event_state(con, ev, "applied-L1")
            # PW-20: IV-event auto-applied (applied-L1) → advance processed watermark.
            stamp_processed(con, ticker, ev["event_date"] or today_iso)
        except Exception:
            pass
        status = "iv-event-applied"
    else:
        status = "iv-event-applied(dry-run)"
    summary.setdefault("iv_events", []).append((ticker, status, "auto"))
    summary["applied_l1"].append((ticker, status))
    log_row({"ts": today_iso, "ticker": ticker, "status": status,
             "event_date": ev["event_date"], "event_type": ev["event_type"],
             "severity": ev["severity"], "source": ev["source"], "days_stale": stale,
             "proposed_delta": delta, "iv_event_reason": ep_reason,
             "iv_basis": decision.get("iv_basis"), "board": decision.get("board"),
             "rerank_auto": rerank_auto, "mode": summary["mode"]}, log_path)
    print(f"[IV-EVENT][AUTO] {ticker}: re-graded IV ₹{decision['proposed'].get('iv_base')} "
          f"conv {decision['proposed'].get('conviction_level')} "
          f"verdict {decision['proposed'].get('verdict_v2')} ({status}). "
          f"Re-rank gated by RERANK_AUTO={'1' if rerank_auto else '0 (OFF)'}; "
          f"publish NOT called here.")
    return {"route": "auto", "status": status, "rerank_auto": rerank_auto}


# ---------------------------------------------------------------------------
# PW-21 decision-ledger wiring helpers.
#
# The ledger records the graded fields that a head-window APPLY actually moves. We
# read the OLD value from the dossier frontmatter (`fm`, live at the call site,
# BEFORE apply_grade writes) and the NEW value from the head_patch that apply_grade
# is about to write, and emit exactly one row per field that genuinely changed.
# A ledger failure is loud (emit() prints) but never aborts the apply.
# ---------------------------------------------------------------------------

# Map (fm frontmatter key, head_patch key) -> canonical ledger field name. Only the
# graded fields the loop is allowed to move are recorded; head-window snapshot churn
# (thesis, last_event_checked, current_price) is NOT a decision and is not ledgered.
_LEDGER_GRADE_FIELDS = (
    # (ledger_field,   fm_key,                head_patch_key)
    ("verdict_v2",   "verdict_v2",          "verdict"),   # head_patch stores it as `verdict`
    ("conviction",   "conviction_level",    "conviction_level"),
    ("iv_base",      "iv_base",             "iv_base"),
    ("iv_low",       "iv_low",              "iv_low"),
    ("iv_high",      "iv_high",             "iv_high"),
    ("buy_below",    "buy_below",           "buy_below"),
    ("sell_target",  "sell_target",         "sell_target"),
    ("mos",          "margin_of_safety_pct", "margin_of_safety_pct"),
)


def _event_ref(ev) -> str | None:
    """Composite provenance key for the triggering event, joinable back to the
    event_index `events` table (see data/ledger/RESTORE.md). Format:
    "ticker|event_date|event_type|source". Returns None if ev is missing/unusable.
    We deliberately do NOT use the sqlite rowid (SELECT * FROM events never surfaces
    it; adding it would change that query contract) — the composite key is stable."""
    if ev is None:
        return None
    try:
        return "|".join(str(ev[k] if ev[k] is not None else "")
                        for k in ("ticker", "event_date", "event_type", "source"))
    except Exception:
        return None


def _norm_ledger_value(v):
    """Coerce a frontmatter/head_patch value to a stable JSON scalar for old/new
    comparison + recording. Verdicts upper-cased; numerics parsed to int/float; the
    rest left as-is. Keeps old==new comparisons honest across '4' vs 4 etc."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return v
    s = str(v).strip()
    if s == "":
        return None
    # numeric?
    try:
        f = float(s)
        return int(f) if f.is_integer() else f
    except ValueError:
        return s.upper()


def _emit_grade_deltas(ticker: str, fm: dict, head_patch: dict, *, actor: str,
                       trigger_event_id: str | None, ledger_emit) -> int:
    """Emit one ledger row for every graded field whose value changes between the
    dossier's CURRENT frontmatter (`fm`, old) and the `head_patch` being applied
    (new). Returns the number of rows emitted. NEVER raises — ledger_emit is the
    non-aborting emit() by contract, and this whole helper is called inside the
    apply functions AFTER the write has succeeded, wrapped defensively by callers."""
    n = 0
    for ledger_field, fm_key, hp_key in _LEDGER_GRADE_FIELDS:
        if hp_key not in head_patch:
            continue
        old = _norm_ledger_value(fm.get(fm_key))
        new = _norm_ledger_value(head_patch.get(hp_key))
        if old == new:
            continue
        ok = ledger_emit(ticker=ticker, field=ledger_field, old=old, new=new,
                         trigger_event_id=trigger_event_id, actor=actor)
        if ok:
            n += 1
    return n


def _apply_iv_regrade(ticker: str, fm: dict, body: str, decision: dict, thesis: str,
                      head_patch: dict, *, ledger_emit=None,
                      trigger_event_id: str | None = None) -> None:
    """Apply an IV-event re-grade head-window edit via apply_head_window_grade (the existing
    apply path). Unlike _apply_l1 (which keeps verdict/conviction), THIS writes the new
    verdict/conviction/IV/MoS that the IV re-grade produced — but still ONLY the head window
    (frontmatter + one-line thesis), NEVER the sheet and NEVER a re-rank. The whole-set
    re-rank/publish is 82 (RERANK_AUTO-gated).

    PW-21: after the write lands, record one decision-ledger row per graded field that the
    re-grade actually moved (actor=loop-L2 — this IS the L2 re-grade machinery). The ledger
    write is best-effort: a failure is loud but never aborts the already-applied re-grade."""
    from apply_head_window_grade import apply_grade  # reuse; do not reinvent
    cycle = date.today().isoformat()
    patch = dict(head_patch)
    # PW-38: L2 re-grade moves verdict/conviction/IV — bump graded to the cycle date.
    patch["graded"] = cycle
    patch["last_event_checked"] = cycle
    # strict_slugs=False: IV-event cites come from the live binding consult (80), not a grill.
    apply_grade(patch, dry_run=False, strict_slugs=False)

    # ---- PW-21 ledger: record the graded-field deltas this re-grade applied ----
    if ledger_emit is not None:
        try:
            _emit_grade_deltas(ticker, fm, head_patch, actor="loop-L2",
                               trigger_event_id=trigger_event_id, ledger_emit=ledger_emit)
        except Exception as exc:  # noqa: BLE001 — audit is best-effort; never abort the apply
            print(f"[LEDGER][WARN] {ticker}: IV-regrade ledger recording failed: {exc} "
                  f"(re-grade already applied; not reverted)", file=sys.stderr)


def _apply_l1(ticker: str, fm: dict, body: str, decision: dict, thesis: str,
              ev: sqlite3.Row, apply_sheet: bool, *, ledger_emit=None) -> None:
    """Apply an L1 head-window edit via apply_head_window_grade (HEAD_LIMIT=4000).

    L1 keeps verdict/conviction unchanged — only the one-line thesis and
    last_event_checked stamp move. Reuses the existing apply path; no logic duplicated.

    PW-21: an L1 refresh is BY DEFINITION not a graded-field change (verdict/conviction/
    IV are carried unchanged), so the ledger delta-scan normally emits ZERO rows. We still
    run the compare-then-emit (actor=loop-L1) so that if a field ever DID move on an L1 path
    it would be recorded — the ledger is driven by what actually changed, not by the tier
    label. Best-effort: a ledger failure is loud but never aborts the applied edit."""
    from apply_head_window_grade import apply_grade  # reuse, do not reinvent

    patch = build_head_patch(ticker, fm, decision["proposed"], body,
                             decision["cites_principles"], thesis)
    patch["graded"] = fm.get("graded") or date.today().isoformat()
    patch["last_event_checked"] = date.today().isoformat()
    # strict_slugs=False: L1 cites come from the live brain consult, not a grill JSON.
    apply_grade(patch, dry_run=False, strict_slugs=False)

    # ---- PW-21 ledger: record any graded-field delta (expected: none on a pure L1) ----
    if ledger_emit is not None and patch is not None:
        try:
            _emit_grade_deltas(ticker, fm, patch, actor="loop-L1",
                               trigger_event_id=_event_ref(ev), ledger_emit=ledger_emit)
        except Exception as exc:  # noqa: BLE001 — audit is best-effort; never abort the apply
            print(f"[LEDGER][WARN] {ticker}: L1 ledger recording failed: {exc} "
                  f"(L1 edit already applied; not reverted)", file=sys.stderr)

    if apply_sheet:
        # Sheet propagation is GATED behind --apply-sheet and OFF by default.
        # Reuse extract_dashboard_why to build the one-liner; the actual Sheet write
        # is delegated to the repo's sheet tooling (NEVER the LOCKED dashboard).
        print(f"[L1][--apply-sheet] {ticker}: would propagate one-liner to Sheet 'Why'. "
              f"(Sheet write delegated to sheet tooling; LOCKED dashboard untouched.)")


# ---------------------------------------------------------------------------
# L1 → col-N refresh chain (the "missing link"): re-synth THIS ticker (77) then
# re-publish THIS ticker's col-N (79) so the dated 📰 news segment refreshes when a
# MATERIAL event lands. L1-SAFE by construction: it only ever touches the single
# ticker whose L1 edit just landed; it NEVER re-ranks, NEVER touches verdict/
# conviction, and NEVER writes any column but N.
# ---------------------------------------------------------------------------
SYNTH_SCRIPT = SCRIPT_DIR / "77_synthesize_dashboard_why.py"
PUBLISH_COLN_SCRIPT = SCRIPT_DIR / "79_publish_col_n.py"


def enqueue_coln_refresh(ticker: str, *, apply_sheet: bool,
                         repo_root: Path = REPO_ROOT,
                         runner=subprocess.run) -> dict:
    """After an L1 head-window edit lands, refresh THIS one ticker's col-N segment.

    Chain (lean, by DESIGN — see module docstring): 77 re-synth → 79 re-publish.
    We deliberately do NOT insert a 78 verify between them: 79 is self-protecting —
    its classify_record SKIPS any NEEDS_REVIEW / board-unaligned / head_overflow
    record before it ever resolves a row, so 79's built-in skip-gate IS the publish
    guard. (A heavyweight 78 reindex/Recall pass belongs to the batch publish, not
    this per-event chain.)

      1. `python 77_synthesize_dashboard_why.py --ticker <T> --apply --force`
         re-writes the dossier's structured block (now WITH the 📰 segment via
         coln_news_segment) and emits extracted/portfolio/why_synthesis/<T>.json.
         On failure → log + return {"ok": False, "stage": "77", ...} and STOP (79 is
         NOT called). Never raises.
      2. `python 79_publish_col_n.py --only <T>` then re-publishes ONLY that ticker's
         col-N. 79 itself writes the LIVE sheet ONLY when env COL_N_DASHBOARD_WRITE=1.

    LIVE-WRITE GATING (mirrors how _apply_l1 gates sheet propagation behind
    --apply-sheet):
      * apply_sheet=True  → INHERIT the caller's environment (we never set the env
        flag ourselves). So a live col-N write happens iff COL_N_DASHBOARD_WRITE=1 is
        already in the environment; otherwise 79 stays in its own dry-run default.
      * apply_sheet=False → pass `--dry-run` to 79 so it NEVER writes the sheet, even
        if COL_N_DASHBOARD_WRITE=1 happens to be set. The chain must not propagate to
        the Sheet unless the orchestrator was explicitly asked to (--apply-sheet).

    `runner` is injected (defaults to subprocess.run) so the self-test can record the
    commands without spawning a real 77/79 or touching any dossier/sheet. NEVER raises
    — a chain failure leaves the already-applied L1 edit standing and is logged.
    """
    py = sys.executable
    t = ticker.upper()

    # ---- stage 1: 77 re-synth (write the dossier block + emit why_synthesis JSON) ----
    cmd77 = [py, str(SYNTH_SCRIPT), "--ticker", t, "--apply", "--force"]
    try:
        proc77 = runner(cmd77, cwd=str(repo_root), capture_output=True,
                        text=True, timeout=240)
    except Exception as exc:  # noqa: BLE001 — chain must never crash the orchestrator
        return {"ok": False, "stage": "77", "ticker": t,
                "error": f"77 subprocess raised: {exc}"}
    if getattr(proc77, "returncode", 1) != 0:
        return {"ok": False, "stage": "77", "ticker": t,
                "error": (f"77 exited rc={getattr(proc77, 'returncode', '?')}: "
                          f"{(getattr(proc77, 'stderr', '') or '')[-400:]}")}

    # ---- stage 2: 79 re-publish col-N for THIS ticker only ----
    # apply_sheet gates the live path: dry-run forced when not propagating to the Sheet;
    # when propagating, the env (COL_N_DASHBOARD_WRITE) — inherited, never set here —
    # decides whether 79 writes live. We pass NO env override; runner inherits ours.
    dry_run = not apply_sheet
    cmd79 = [py, str(PUBLISH_COLN_SCRIPT), "--only", t]
    if dry_run:
        cmd79.append("--dry-run")
    try:
        proc79 = runner(cmd79, cwd=str(repo_root), capture_output=True,
                        text=True, timeout=240)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "stage": "79", "ticker": t, "dry_run": dry_run,
                "error": f"79 subprocess raised: {exc}"}
    if getattr(proc79, "returncode", 1) != 0:
        return {"ok": False, "stage": "79", "ticker": t, "dry_run": dry_run,
                "error": (f"79 exited rc={getattr(proc79, 'returncode', '?')}: "
                          f"{(getattr(proc79, 'stderr', '') or '')[-400:]}")}

    # Infer whether 79 actually wrote the live sheet from its stdout. 79 prints
    # "LIVE OK:" on a confirmed live write and "DRY-RUN" otherwise; if we forced
    # --dry-run, wrote is always False regardless of stdout.
    out79 = getattr(proc79, "stdout", "") or ""
    wrote = (not dry_run) and ("LIVE OK" in out79 or "LIVE col-N write" in out79)
    return {"ok": True, "stage": "79", "ticker": t, "wrote": wrote,
            "dry_run": dry_run}


# ---------------------------------------------------------------------------
# Forced L2 self-test (throwaway DB + fixture; real state untouched)
# ---------------------------------------------------------------------------
def test_mode() -> int:
    import shutil
    import tempfile

    print("\n" + "=" * 64)
    print("71_refresh_orchestrator.py  --test  (forced L2, throwaway state)")
    print("=" * 64)

    # PW-21: pin the REAL decision-ledger writer to a no-op for the WHOLE self-test so no
    # test path (present or future) can append fixture rows to the real tracked ledger
    # (data/ledger/decision_ledger.jsonl). run() resolves decision_ledger.emit at call time,
    # so pinning the module attribute covers every run(...) below that does not inject its
    # own emitter; the dedicated PW-21 tests inject capturing/raising emitters explicitly
    # (which take precedence). Restored just before return. Mirrors 82's pinning pattern.
    _saved_ledger_emit = decision_ledger.emit
    decision_ledger.emit = (
        lambda ticker, field, old, new, *, trigger_event_id, actor, **kw: True)

    # 1. throwaway copy of the real event index so REAL state is untouched.
    tmp = Path(tempfile.mkdtemp(prefix="refresh71_test_"))
    db = tmp / "event_index.sqlite"
    if DB_FILE.exists():
        shutil.copy(DB_FILE, db)
    else:
        con0 = connect(db)
        con0.executescript(
            "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,"
            "severity TEXT,source TEXT,url TEXT,headline TEXT,description TEXT,"
            "first_seen TIMESTAMP,applied_state TEXT DEFAULT 'new',"
            "UNIQUE(ticker,event_date,headline));"
            "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
        con0.commit(); con0.close()

    # 2. pick a real swept ticker that has a dossier (so byte-identical check is meaningful).
    universe = sorted(sweep_tickers() & set(load_all_dossiers().keys()))
    assert universe, "no swept ticker with a dossier — cannot run forced L2 test"
    tk = universe[0]
    dpath, fm, _text = load_all_dossiers()[tk]
    before_bytes = dpath.read_bytes()

    # 3. inject a synthetic MATERIAL event into the THROWAWAY db only.
    con = connect(db)
    con.execute(
        "INSERT OR IGNORE INTO events(ticker,event_date,event_type,severity,source,url,"
        "headline,description,first_seen,applied_state) VALUES(?,?,?,?,?,?,?,?,?, 'new')",
        (tk, "2099-01-01", "RESULTS", "MATERIAL", "indmoney", None,
         "SYNTHETIC TEST EVENT — forced verdict delta", "test fixture",
         datetime.now().isoformat(timespec="seconds")),
    )
    con.commit(); con.close()

    # 4. forced verdict delta → guaranteed L2.
    cur_verdict = (fm.get("verdict_v2") or fm.get("verdict") or "WATCH").upper()
    forced = "WATCH" if cur_verdict != "WATCH" else "COMPOUND"
    injected = {
        "verdict_v2": forced,
        "conviction_level": (_to_int(fm.get("conviction_level")) or 2),
        "rationale": "SYNTHETIC forced verdict delta for the Phase-4 exit gate.",
        "cites_principles": ["test-synthetic-principle"],
    }

    # Route ALL writes to the throwaway dir so REAL state (pending_reviews/,
    # refresh_log.jsonl) is never touched by the test.
    test_pending = tmp / "pending_reviews"
    test_log = tmp / "refresh_log.jsonl"
    pending_path = test_pending / f"{tk}.json"

    print(f"\n[setup] ticker={tk}  current_verdict={cur_verdict}  forced_verdict={forced}")
    summary = run(db, apply=False, apply_sheet=False, injected=injected, only_ticker=tk,
                  pending_dir=test_pending, log_path=test_log)

    # ---- assertions ----
    ok = True
    # (1) proposal landed PENDING
    if pending_path.exists():
        prop = json.loads(pending_path.read_text())
        cond = (prop["status"] == "PENDING"
                and prop["proposed"]["verdict_v2"] == forced
                and prop["current"]["verdict_v2"] == cur_verdict)
        print(f"[{'PASS' if cond else 'FAIL'}] L2 proposal PENDING with forced delta "
              f"({cur_verdict} → {forced})")
        ok &= cond
    else:
        print("[FAIL] no pending proposal written"); ok = False

    # (2) dossier head byte-identical
    after_bytes = dpath.read_bytes()
    cond = after_bytes == before_bytes
    print(f"[{'PASS' if cond else 'FAIL'}] dossier {tk}.md byte-identical (head untouched)")
    ok &= cond

    # (3) event marked queued-L2 in throwaway db; real db untouched
    con = connect(db)
    st = con.execute("SELECT applied_state FROM events WHERE ticker=? AND event_date=?",
                     (tk, "2099-01-01")).fetchone()
    con.close()
    cond = st and st["applied_state"] == "queued-L2"
    print(f"[{'PASS' if cond else 'FAIL'}] synthetic event marked applied_state=queued-L2")
    ok &= cond

    # (4) kill-switch no-op: an active line pauses; the documented (commented) one does not.
    tmp_state = tmp / "STATE.md"
    tmp_state.write_text("loop-pause-all\n", encoding="utf-8")
    cond = loop_paused(tmp_state) is True and loop_paused(STATE_MD) is False
    print(f"[{'PASS' if cond else 'FAIL'}] kill-switch detects active line, ignores documented one")
    ok &= cond

    # (5) GATING HOLDS UNDER --apply: an L2-tier delta must STILL be queued (NOT applied)
    #     even with apply=True. This proves "auto-everything-EXCEPT-verdict-flips": L2 is
    #     routed to pending and the dossier stays byte-identical regardless of the apply flag.
    #     (Code-level invariant: run()'s L2 branch never calls _apply_l1; _apply_l1 is only
    #      reachable inside the L1 branch under `if apply:`.)
    db2 = tmp / "event_index_apply.sqlite"
    if DB_FILE.exists():
        shutil.copy(DB_FILE, db2)
    else:
        c0 = connect(db2)
        c0.executescript(
            "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,"
            "severity TEXT,source TEXT,url TEXT,headline TEXT,description TEXT,"
            "first_seen TIMESTAMP,applied_state TEXT DEFAULT 'new',"
            "UNIQUE(ticker,event_date,headline));"
            "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
        c0.commit(); c0.close()
    c2 = connect(db2)
    c2.execute(
        "INSERT OR IGNORE INTO events(ticker,event_date,event_type,severity,source,url,"
        "headline,description,first_seen,applied_state) VALUES(?,?,?,?,?,?,?,?,?, 'new')",
        (tk, "2099-02-02", "RESULTS", "MATERIAL", "indmoney", None,
         "SYNTHETIC TEST EVENT — forced verdict delta UNDER --apply", "test fixture",
         datetime.now().isoformat(timespec="seconds")),
    )
    c2.commit(); c2.close()

    before_apply_bytes = dpath.read_bytes()
    test_pending2 = tmp / "pending_reviews_apply"
    test_log2 = tmp / "refresh_log_apply.jsonl"
    pending_path2 = test_pending2 / f"{tk}.json"

    # apply=True — the head-edit gate is OPEN, yet an L2 delta must NOT be applied.
    summary2 = run(db2, apply=True, apply_sheet=False, injected=injected, only_ticker=tk,
                   pending_dir=test_pending2, log_path=test_log2)

    # (5a) proposal landed PENDING even though apply=True.
    cond = pending_path2.exists()
    if cond:
        prop2 = json.loads(pending_path2.read_text())
        cond = (prop2["status"] == "PENDING"
                and prop2["proposed"]["verdict_v2"] == forced)
    print(f"[{'PASS' if cond else 'FAIL'}] L2 under --apply STILL queued PENDING (not applied)")
    ok &= cond

    # (5b) dossier byte-identical despite apply=True (the verdict flip was NOT written).
    cond = dpath.read_bytes() == before_apply_bytes
    print(f"[{'PASS' if cond else 'FAIL'}] dossier {tk}.md byte-identical under --apply (verdict NOT auto-applied)")
    ok &= cond

    # (5c) the L2 event was queued, NOT recorded as applied-L1, in the throwaway db.
    cap = summary2.get("queued_l2", [])
    cond = (any(t == tk for t, _ in cap)
            and not any(t == tk for t, _ in summary2.get("applied_l1", [])))
    print(f"[{'PASS' if cond else 'FAIL'}] summary shows {tk} in queued_l2, NOT applied_l1 (under --apply)")
    ok &= cond

    # =======================================================================
    # NEW: L1 → col-N refresh chain tests (77 re-synth → 79 re-publish).
    # A FAKE runner records the commands so NO real 77/79 subprocess is spawned
    # and NO real dossier/sheet is touched. Covers spec (a)-(e); the existing
    # forced-L2 assertions above (1-5c) remain unchanged and must still pass.
    # =======================================================================
    print("\n" + "-" * 64)
    print("  L1 → col-N refresh chain (77 → 79) — injected fake runner, no real I/O")
    print("-" * 64)

    class _FakeProc:
        """Stand-in for a subprocess.CompletedProcess."""
        def __init__(self, returncode=0, stdout="", stderr=""):
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    class _FakeRunner:
        """Records every command; returns a canned proc keyed by script (77/79)."""
        def __init__(self, rc77=0, rc79=0, out79=""):
            self.calls: list[list[str]] = []
            self._rc77, self._rc79, self._out79 = rc77, rc79, out79

        def __call__(self, cmd, *a, **kw):
            self.calls.append(list(cmd))
            joined = " ".join(str(c) for c in cmd)
            if "77_synthesize_dashboard_why.py" in joined:
                return _FakeProc(returncode=self._rc77, stdout="77 ok")
            if "79_publish_col_n.py" in joined:
                return _FakeProc(returncode=self._rc79, stdout=self._out79)
            return _FakeProc(returncode=0, stdout="")

    def _scripts_of(calls):
        """Map each recorded command to '77' / '79' / '?' in call order."""
        seq = []
        for c in calls:
            j = " ".join(str(x) for x in c)
            seq.append("77" if "77_synthesize_dashboard_why.py" in j
                       else "79" if "79_publish_col_n.py" in j else "?")
        return seq

    # ---- (a) direct unit: chain fires 77 (--ticker T --apply --force) THEN 79 (--only T) ----
    fr = _FakeRunner(out79="DRY-RUN")
    res_a = enqueue_coln_refresh("BEL", apply_sheet=False, runner=fr)
    seq = _scripts_of(fr.calls)
    cmd77 = fr.calls[0] if fr.calls else []
    cmd79 = fr.calls[1] if len(fr.calls) > 1 else []
    cond = (res_a.get("ok") is True and seq == ["77", "79"]
            and "--ticker" in cmd77 and "BEL" in cmd77
            and "--apply" in cmd77 and "--force" in cmd77
            and "--only" in cmd79 and "BEL" in cmd79)
    print(f"[{'PASS' if cond else 'FAIL'}] (a) chain order 77(--ticker BEL --apply --force) "
          f"THEN 79(--only BEL); seq={seq}")
    ok &= cond

    # ---- (b) apply_sheet gating decides --dry-run on the 79 command ----
    fr_dry = _FakeRunner(out79="DRY-RUN")
    enqueue_coln_refresh("BEL", apply_sheet=False, runner=fr_dry)
    cmd79_dry = next((c for c in fr_dry.calls if "79_publish_col_n.py" in " ".join(c)), [])
    cond_dry = "--dry-run" in cmd79_dry
    print(f"[{'PASS' if cond_dry else 'FAIL'}] (b) apply_sheet=False → 79 gets --dry-run "
          f"(chain never writes the sheet)")
    ok &= cond_dry

    fr_live = _FakeRunner(out79="LIVE OK: changedRows=1")
    res_b_live = enqueue_coln_refresh("BEL", apply_sheet=True, runner=fr_live)
    cmd79_live = next((c for c in fr_live.calls if "79_publish_col_n.py" in " ".join(c)), [])
    cond_live = ("--dry-run" not in cmd79_live
                 and res_b_live.get("dry_run") is False)
    print(f"[{'PASS' if cond_live else 'FAIL'}] (b) apply_sheet=True → 79 has NO --dry-run "
          f"(env-gated live path; env never set by the chain)")
    ok &= cond_live

    # ---- (e) if 77 fails, 79 is NOT called; chain returns ok=False; no crash ----
    fr_fail = _FakeRunner(rc77=1)
    res_e = enqueue_coln_refresh("BEL", apply_sheet=False, runner=fr_fail)
    seq_e = _scripts_of(fr_fail.calls)
    cond_e = (res_e.get("ok") is False and res_e.get("stage") == "77"
              and seq_e == ["77"] and "79" not in seq_e)
    print(f"[{'PASS' if cond_e else 'FAIL'}] (e) 77 failure → 79 NOT called, "
          f"chain ok=False stage=77; seq={seq_e}")
    ok &= cond_e

    # ---- (c) a DRY-RUN orchestrator run (apply=False) on an L1-tier event does NOT
    #          fire the chain (fake runner never called). Use a fresh throwaway DB and
    #          an injected L1 decision (NO verdict/conviction delta → tier=L1). ----
    db_l1 = tmp / "event_index_l1_dry.sqlite"
    if DB_FILE.exists():
        shutil.copy(DB_FILE, db_l1)
    else:
        cL = connect(db_l1)
        cL.executescript(
            "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,"
            "severity TEXT,source TEXT,url TEXT,headline TEXT,description TEXT,"
            "first_seen TIMESTAMP,applied_state TEXT DEFAULT 'new',"
            "UNIQUE(ticker,event_date,headline));"
            "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
        cL.commit(); cL.close()
    cL = connect(db_l1)
    cL.execute(
        "INSERT OR IGNORE INTO events(ticker,event_date,event_type,severity,source,url,"
        "headline,description,first_seen,applied_state) VALUES(?,?,?,?,?,?,?,?,?, 'new')",
        (tk, "2099-03-03", "RESULTS", "MATERIAL", "indmoney", None,
         "SYNTHETIC L1 EVENT — no verdict delta", "test fixture",
         datetime.now().isoformat(timespec="seconds")),
    )
    cL.commit(); cL.close()

    # L1 decision: same verdict + same conviction as current → _classify_tier == L1.
    l1_injected = {
        "verdict_v2": cur_verdict,
        "conviction_level": (_to_int(fm.get("conviction_level")) or 2),
        "rationale": "SYNTHETIC L1 one-line refresh (no verdict/conviction change).",
        "cites_principles": ["test-synthetic-principle"],
    }
    before_l1dry_bytes = dpath.read_bytes()
    fr_dryrun = _FakeRunner()
    summary_c = run(db_l1, apply=False, apply_sheet=False, injected=l1_injected,
                    only_ticker=tk, pending_dir=tmp / "pending_l1_dry",
                    log_path=tmp / "refresh_log_l1_dry.jsonl", coln_runner=fr_dryrun)
    cond_c = (fr_dryrun.calls == []
              and any(t == tk for t, _ in summary_c.get("applied_l1", []))
              and not summary_c.get("coln_refreshed")
              and dpath.read_bytes() == before_l1dry_bytes)
    print(f"[{'PASS' if cond_c else 'FAIL'}] (c) dry-run orchestrator on L1 event does "
          f"NOT fire the chain (runner uncalled, dossier byte-identical)")
    ok &= cond_c

    # ---- (d) an L2-tier event does NOT fire the chain (queued to pending, runner
    #          never called). Reuse the forced-delta `injected` (guaranteed L2). ----
    db_l2 = tmp / "event_index_l2_chain.sqlite"
    if DB_FILE.exists():
        shutil.copy(DB_FILE, db_l2)
    else:
        cM = connect(db_l2)
        cM.executescript(
            "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,"
            "severity TEXT,source TEXT,url TEXT,headline TEXT,description TEXT,"
            "first_seen TIMESTAMP,applied_state TEXT DEFAULT 'new',"
            "UNIQUE(ticker,event_date,headline));"
            "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
        cM.commit(); cM.close()
    cM = connect(db_l2)
    cM.execute(
        "INSERT OR IGNORE INTO events(ticker,event_date,event_type,severity,source,url,"
        "headline,description,first_seen,applied_state) VALUES(?,?,?,?,?,?,?,?,?, 'new')",
        (tk, "2099-04-04", "RESULTS", "MATERIAL", "indmoney", None,
         "SYNTHETIC L2 EVENT — forced verdict delta (chain must NOT fire)", "test fixture",
         datetime.now().isoformat(timespec="seconds")),
    )
    cM.commit(); cM.close()

    before_l2_bytes = dpath.read_bytes()
    fr_l2 = _FakeRunner()
    summary_d = run(db_l2, apply=True, apply_sheet=False, injected=injected,
                    only_ticker=tk, pending_dir=tmp / "pending_l2_chain",
                    log_path=tmp / "refresh_log_l2_chain.jsonl", coln_runner=fr_l2)
    cond_d = (fr_l2.calls == []
              and any(t == tk for t, _ in summary_d.get("queued_l2", []))
              and not summary_d.get("coln_refreshed")
              and dpath.read_bytes() == before_l2_bytes)
    print(f"[{'PASS' if cond_d else 'FAIL'}] (d) L2-tier event under --apply does NOT "
          f"fire the chain (queued-L2, runner uncalled, dossier byte-identical)")
    ok &= cond_d

    # =======================================================================
    # NEW: Phase-3 IV-EVENT re-grade tests (3c). Injected FAKE estimator + FAKE board so
    # there is NO network and NO real dossier/sheet write. All writes go to throwaway dirs.
    # Covers spec (a) earning-power event -> IV re-grade carries NEW IV, board-checked,
    # routed, dossier byte-identical in dry-run; (b) price/FII event -> gate False -> IV
    # UNCHANGED (head_patch IV == frontmatter IV); (c) FOREVER-promotion -> pending, NOT
    # auto-applied, dossier byte-identical. The forced-L2 + chain assertions above stay green.
    # =======================================================================
    print("\n" + "-" * 64)
    print("  Phase-3 IV-EVENT re-grade (3c) — injected fake estimator + board, no real I/O")
    print("-" * 64)

    # A grounded fake estimator returns a NEW price-free IV + REAL-looking slugs. It ignores
    # any price in fm (proving price-independence at the integration layer too).
    NEW_IV = {"iv_low": 300, "iv_base": 380, "iv_high": 470}

    def fake_estimator_grounded(tk, fm_, body_, *, fundamentals=None):
        return {**NEW_IV, "method": "multistage-dcf-longrunway",
                "cites_principles": ["intrinsic-value-is-discounted-future-cash",
                                     "focus-on-owners-earnings"],
                "degraded": False, "needs_review": False,
                "basis": "fake grounded", "assumptions": {}}

    # board checker that ALIGNS (no contradiction) -> auto path allowed.
    def fake_board_aligned(tk, word, board=None):
        return {"has_decision": True, "aligned": True, "directive": "KEEP",
                "reason": f"fake board KEEP; word {word} ok", "board_basis": "fake"}

    # board checker that CONTRADICTS -> needs_review -> pending.
    def fake_board_contradicts(tk, word, board=None):
        return {"has_decision": True, "aligned": False, "directive": "EXIT",
                "reason": f"fake board EXIT but word {word} contradicts",
                "board_basis": "fake"}

    def _fresh_db(path):
        if DB_FILE.exists():
            shutil.copy(DB_FILE, path)
        else:
            c0 = connect(path)
            c0.executescript(
                "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,"
                "severity TEXT,source TEXT,url TEXT,headline TEXT,description TEXT,"
                "first_seen TIMESTAMP,applied_state TEXT DEFAULT 'new',"
                "UNIQUE(ticker,event_date,headline));"
                "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
            c0.commit(); c0.close()

    def _insert_event(path, date_, etype, sev, headline, desc):
        c = connect(path)
        c.execute(
            "INSERT OR IGNORE INTO events(ticker,event_date,event_type,severity,source,url,"
            "headline,description,first_seen,applied_state) VALUES(?,?,?,?,?,?,?,?,?, 'new')",
            (tk, date_, etype, sev, "indmoney", None, headline, desc,
             datetime.now().isoformat(timespec="seconds")))
        c.commit(); c.close()

    fm_iv_base_before = parse_float(fm.get("iv_base"))

    # ---- (a) EARNING-POWER event -> IV re-grade with the NEW IV, board-checked, routed ----
    db_a = tmp / "iv_event_a.sqlite"
    _fresh_db(db_a)
    _insert_event(db_a, "2099-05-05", "DEAL", "MATERIAL",
                  "Company bags order worth Rs 5000 crore",
                  "multi-year supply agreement; order book expands materially")
    before_a = dpath.read_bytes()
    pend_a = tmp / "pending_iv_a"
    summary_a = run(db_a, apply=False, apply_sheet=False, injected=None, only_ticker=tk,
                    pending_dir=pend_a, log_path=tmp / "log_iv_a.jsonl",
                    iv_estimator=fake_estimator_grounded,
                    board_checker=fake_board_aligned,
                    iv_fundamentals={"eps": 25.0, "roce_pct": 22.0, "roe_pct": 20.0})
    iv_events_a = summary_a.get("iv_events", [])
    # earning-power event was recognised + routed (auto in dry-run, since board aligns &
    # the fake estimator is grounded with a usable IV and it's not a forever-promotion).
    routed_a = any(t == tk for t, *_ in iv_events_a)
    cond = routed_a and any("auto" in str(x) for x in iv_events_a)
    print(f"[{'PASS' if cond else 'FAIL'}] (a) earning-power event recognised + auto-routed "
          f"(iv_events={iv_events_a})")
    ok &= cond
    # dossier byte-identical in DRY-RUN (no apply).
    cond = dpath.read_bytes() == before_a
    print(f"[{'PASS' if cond else 'FAIL'}] (a) dossier {tk}.md byte-identical in dry-run "
          f"(IV re-grade computed, not written)")
    ok &= cond
    # head_patch carries the NEW IV (assert via build_head_patch on the regrade decision).
    ev_a = {"ticker": tk, "event_date": "2099-05-05", "event_type": "DEAL",
            "severity": "MATERIAL", "source": "indmoney", "url": None,
            "headline": "Company bags order worth Rs 5000 crore",
            "description": "multi-year supply agreement; order book expands"}
    dec_a = iv_event_regrade(tk, fm, _text, ev_a,
                             estimator=fake_estimator_grounded,
                             board_checker=fake_board_aligned,
                             fundamentals={"eps": 25.0, "roce_pct": 22.0, "roe_pct": 20.0})
    hp_a = build_head_patch(tk, fm, dec_a["proposed"], _text,
                            dec_a["cites_principles"], "t")
    cond = hp_a is not None and hp_a["iv_base"] == NEW_IV["iv_base"]
    print(f"[{'PASS' if cond else 'FAIL'}] (a) head_patch carries the NEW IV "
          f"(iv_base={hp_a['iv_base'] if hp_a else None}, expected {NEW_IV['iv_base']})")
    ok &= cond
    # cites are REAL slugs from the (fake) consult, not fabricated by the branch.
    cond = dec_a["cites_principles"] == ["intrinsic-value-is-discounted-future-cash",
                                         "focus-on-owners-earnings"]
    print(f"[{'PASS' if cond else 'FAIL'}] (a) re-grade cites the estimator's real slugs "
          f"(no fabrication)")
    ok &= cond

    # ---- (a') board CONTRADICTION -> needs_review -> pending (NOT auto-applied) ----
    db_ap = tmp / "iv_event_ap.sqlite"
    _fresh_db(db_ap)
    _insert_event(db_ap, "2099-05-06", "DEAL", "MATERIAL",
                  "Company bags order worth Rs 5000 crore",
                  "multi-year supply agreement; order book expands materially")
    before_ap = dpath.read_bytes()
    pend_ap = tmp / "pending_iv_ap"
    summary_ap = run(db_ap, apply=True, apply_sheet=False, injected=None, only_ticker=tk,
                     pending_dir=pend_ap, log_path=tmp / "log_iv_ap.jsonl",
                     iv_estimator=fake_estimator_grounded,
                     board_checker=fake_board_contradicts,
                     iv_fundamentals={"eps": 25.0, "roce_pct": 22.0, "roe_pct": 20.0})
    cond = ((pend_ap / f"{tk}.json").exists()
            and dpath.read_bytes() == before_ap   # byte-identical even under --apply
            and any(t == tk for t, _ in summary_ap.get("queued_l2", [])))
    print(f"[{'PASS' if cond else 'FAIL'}] (a') board CONTRADICTION under --apply -> pending, "
          f"dossier byte-identical (NOT auto-applied)")
    ok &= cond

    # ---- (b) PRICE/FII event -> gate False -> existing path -> IV UNCHANGED ----
    db_b = tmp / "iv_event_b.sqlite"
    _fresh_db(db_b)
    _insert_event(db_b, "2099-05-07", "FILING", "MATERIAL",
                  "FII stake rises in the company",
                  "FII stake increased to 14% and mutual fund stake up this quarter")
    before_b = dpath.read_bytes()
    pend_b = tmp / "pending_iv_b"
    # An estimator that would CHANGE the IV if (wrongly) called — proves it is NOT called for
    # a price/FII event (gate returns False so the IV branch never runs).
    called = {"hit": False}

    def estimator_should_not_be_called(tk_, fm_, body_, *, fundamentals=None):
        called["hit"] = True
        return {"iv_low": 1, "iv_base": 1, "iv_high": 1, "method": "x",
                "cites_principles": [], "degraded": False, "needs_review": False,
                "basis": "should-not-run", "assumptions": {}}

    summary_b = run(db_b, apply=False, apply_sheet=False, injected=None, only_ticker=tk,
                    pending_dir=pend_b, log_path=tmp / "log_iv_b.jsonl",
                    iv_estimator=estimator_should_not_be_called,
                    board_checker=fake_board_aligned)
    cond = called["hit"] is False and not summary_b.get("iv_events")
    print(f"[{'PASS' if cond else 'FAIL'}] (b) price/FII event -> IV estimator NOT called "
          f"(gate False; no iv_events)")
    ok &= cond
    # the head_patch the EXISTING path would build carries the FRONTMATTER IV, unchanged.
    from dossier_fm import get_iv_triple as _git
    fl, fb, fh = _git(fm, _text)
    hp_b = build_head_patch(tk, fm, {"verdict_v2": fm.get("verdict_v2"),
                                     "conviction_level": _to_int(fm.get("conviction_level"))},
                            _text, [], "t")
    cond = (hp_b is None) or (hp_b["iv_base"] == int(fb))
    print(f"[{'PASS' if cond else 'FAIL'}] (b) head_patch IV == frontmatter IV "
          f"(price/FII never moves IV; fm_iv_base={int(fb) if fb else None})")
    ok &= cond
    cond = dpath.read_bytes() == before_b
    print(f"[{'PASS' if cond else 'FAIL'}] (b) dossier {tk}.md byte-identical after price/FII event")
    ok &= cond

    # ---- (c) FOREVER-PROMOTION -> pending_reviews, NOT auto-applied, byte-identical ----
    db_c = tmp / "iv_event_c.sqlite"
    _fresh_db(db_c)
    _insert_event(db_c, "2099-05-08", "RESULTS", "MATERIAL",
                  "Q4 net profit jumped 40% YoY",
                  "net profit rose 40% with ebitda margin expansion; guidance raised")
    before_c = dpath.read_bytes()
    pend_c = tmp / "pending_iv_c"

    # estimator that returns a grounded NEW IV; the board aligns; but the regrade is forced to
    # propose FOREVER via a fake estimator-independent verdict override path: we inject a board
    # that aligns and an estimator that's grounded, and we DIRECTLY exercise the routing by
    # making rederive return FOREVER through a monkeypatched verdict. Cleanest: call
    # iv_event_regrade then assert _is_forever_promotion routing in _handle_iv_event via a
    # promotion-forcing estimator wrapper that also flips the proposed verdict.
    def fake_estimator_promote(tk_, fm_, body_, *, fundamentals=None):
        return fake_estimator_grounded(tk_, fm_, body_, fundamentals=fundamentals)

    # Force a FOREVER proposal by patching rederive_verdict in THIS module's namespace for the
    # duration of the (c) run (the routing — not the verdict scheme — is what we test here).
    _saved_rederive = globals()["rederive_verdict"]
    globals()["rederive_verdict"] = (lambda fm_, **kw: "FOREVER")
    try:
        summary_c2 = run(db_c, apply=True, apply_sheet=False, injected=None, only_ticker=tk,
                         pending_dir=pend_c, log_path=tmp / "log_iv_c.jsonl",
                         iv_estimator=fake_estimator_promote,
                         board_checker=fake_board_aligned,
                         iv_fundamentals={"eps": 25.0, "roce_pct": 22.0, "roe_pct": 20.0})
    finally:
        globals()["rederive_verdict"] = _saved_rederive

    pend_c_file = pend_c / f"{tk}.json"
    cond = pend_c_file.exists()
    if cond:
        prop_c = json.loads(pend_c_file.read_text())
        cond = prop_c.get("proposed", {}).get("verdict_v2") == "FOREVER"
    print(f"[{'PASS' if cond else 'FAIL'}] (c) FOREVER-promotion -> routed to pending_reviews")
    ok &= cond
    # NOT auto-applied even under --apply: dossier byte-identical, not in applied_l1.
    cond = (dpath.read_bytes() == before_c
            and not any(t == tk for t, _ in summary_c2.get("applied_l1", [])))
    print(f"[{'PASS' if cond else 'FAIL'}] (c) FOREVER-promotion NOT auto-applied under "
          f"--apply (dossier byte-identical, not in applied_l1)")
    ok &= cond
    # current was NOT FOREVER (so this really is a promotion the gate must catch).
    cur_verdict_c = (fm.get("verdict_v2") or fm.get("verdict") or "WATCH").upper()
    cond = cur_verdict_c != "FOREVER"
    print(f"[{'PASS' if cond else 'FAIL'}] (c) sanity: current verdict {cur_verdict_c} != "
          f"FOREVER (a genuine promotion)")
    ok &= cond

    # ---- conviction-gate unit: no-moat -> 1; weak FCF/ROIC -> cap 2; bank ROE<Ke -> cap 2 ----
    c1, _ = apply_conviction_gates({"filter_2_moat": "fail"}, {"roce_pct": 30}, "general", 4)
    c2, _ = apply_conviction_gates({}, {"roce_pct": 8}, "general", 5)
    c3, _ = apply_conviction_gates({}, {"fcf_positive_years": 0, "roce_pct": 25}, "general", 5)
    c4, _ = apply_conviction_gates({}, {"roe_pct": 9}, "bank", 4)
    c5, _ = apply_conviction_gates({}, {"roce_pct": 28, "fcf_positive_years": 4}, "general", 4)
    cond = (c1 == 1 and c2 == 2 and c3 == 2 and c4 == 2 and c5 == 4)
    print(f"[{'PASS' if cond else 'FAIL'}] conviction gates: no-moat->1({c1}), "
          f"ROIC<12->2({c2}), weakFCF->2({c3}), bankROE<Ke->2({c4}), healthy keeps 4({c5})")
    ok &= cond

    # =======================================================================
    # PW-21 — DECISION LEDGER wiring. Asserts that a graded-field APPLY records exactly the
    # right append-only rows (old->new, trigger, actor, code/corpus stamps), that a pure L1
    # (no graded delta) records NOTHING, that the event-provenance key is well-formed, and —
    # critically — that a ledger-write FAILURE is loud but NEVER aborts the applied change.
    # All offline: a CAPTURING ledger_emit + apply_grade monkeypatched to a no-op so NO real
    # dossier is written (dossier stays byte-identical) and NO real ledger file is touched.
    # =======================================================================
    print("\n" + "-" * 64)
    print("  PW-21 — decision-ledger: graded-field delta rows, L1 no-op, fail-safe")
    print("-" * 64)

    # A capturing emitter with the SAME signature as decision_ledger.emit. Returns True so the
    # helper's success-count is meaningful; records every call for assertion.
    def _mk_capturing_emit(sink: list):
        def _emit(*, ticker, field, old, new, trigger_event_id, actor):
            sink.append({"ticker": ticker, "field": field, "old": old, "new": new,
                         "trigger_event_id": trigger_event_id, "actor": actor})
            return True
        return _emit

    # ---- (L1) _emit_grade_deltas emits NOTHING when no graded field moves ----
    fm_stub = {"ticker": tk, "verdict_v2": "WATCH", "conviction_level": "3",
               "iv_base": "380", "iv_low": "300", "iv_high": "470",
               "buy_below": "285", "sell_target": "470", "margin_of_safety_pct": "10.0"}
    hp_same = {"verdict": "WATCH", "conviction_level": 3, "iv_base": 380, "iv_low": 300,
               "iv_high": 470, "buy_below": 285, "sell_target": 470,
               "margin_of_safety_pct": 10.0}
    sink_l1: list = []
    n_l1 = _emit_grade_deltas(tk, fm_stub, hp_same, actor="loop-L1",
                              trigger_event_id="X|2099-01-01|RESULTS|indmoney",
                              ledger_emit=_mk_capturing_emit(sink_l1))
    cond = n_l1 == 0 and sink_l1 == []
    print(f"[{'PASS' if cond else 'FAIL'}] (L1) no graded delta -> ZERO ledger rows "
          f"(emitted={n_l1})")
    ok &= cond

    # ---- (L2) _emit_grade_deltas emits ONE row per CHANGED graded field, old<-fm new<-patch ----
    hp_regrade = {"verdict": "COMPOUND", "conviction_level": 4, "iv_base": 420, "iv_low": 300,
                  "iv_high": 470, "buy_below": 315, "sell_target": 470,
                  "margin_of_safety_pct": 18.0}
    sink_l2: list = []
    n_l2 = _emit_grade_deltas(tk, fm_stub, hp_regrade, actor="loop-L2",
                              trigger_event_id="X|2099-05-05|DEAL|indmoney",
                              ledger_emit=_mk_capturing_emit(sink_l2))
    changed_fields = {r["field"] for r in sink_l2}
    # verdict_v2 WATCH->COMPOUND, conviction 3->4, iv_base 380->420, buy_below 285->315,
    # mos 10.0->18.0 change; iv_low/iv_high/sell_target unchanged -> NOT recorded.
    expect_fields = {"verdict_v2", "conviction", "iv_base", "buy_below", "mos"}
    cond = n_l2 == 5 and changed_fields == expect_fields
    print(f"[{'PASS' if cond else 'FAIL'}] (L2) one row per CHANGED field only "
          f"(fields={sorted(changed_fields)})")
    ok &= cond
    # verify old/new/actor/trigger on the verdict row specifically
    vrow = next((r for r in sink_l2 if r["field"] == "verdict_v2"), None)
    cond = (vrow is not None and vrow["old"] == "WATCH" and vrow["new"] == "COMPOUND"
            and vrow["actor"] == "loop-L2"
            and vrow["trigger_event_id"] == "X|2099-05-05|DEAL|indmoney")
    print(f"[{'PASS' if cond else 'FAIL'}] (L2) verdict row carries old=WATCH new=COMPOUND "
          f"actor=loop-L2 + event provenance")
    ok &= cond
    # numeric normalization: '3'(str fm) vs 4(int patch) compares as 3!=4, records int old
    crow = next((r for r in sink_l2 if r["field"] == "conviction"), None)
    cond = crow is not None and crow["old"] == 3 and crow["new"] == 4
    print(f"[{'PASS' if cond else 'FAIL'}] (L2) conviction row normalizes '3'->3 (int), new=4 "
          f"(no false '3'!=3 churn)")
    ok &= cond

    # ---- (prov) _event_ref builds the joinable composite key from a real event row ----
    _fresh_db(tmp / "iv_event_prov.sqlite")
    _insert_event(tmp / "iv_event_prov.sqlite", "2099-06-06", "RESULTS", "MATERIAL",
                  "prov headline", "prov desc")
    _cprov = connect(tmp / "iv_event_prov.sqlite")
    _evrow = _cprov.execute(
        "SELECT * FROM events WHERE ticker=? AND event_date='2099-06-06'", (tk,)).fetchone()
    _cprov.close()
    ref = _event_ref(_evrow)
    cond = ref == f"{tk}|2099-06-06|RESULTS|indmoney"
    print(f"[{'PASS' if cond else 'FAIL'}] (prov) _event_ref -> joinable key '{ref}'")
    ok &= cond
    cond = _event_ref(None) is None
    print(f"[{'PASS' if cond else 'FAIL'}] (prov) _event_ref(None) -> None (no fabrication)")
    ok &= cond

    # ---- (int) FULL run(apply=True) auto IV-regrade with apply_grade STUBBED (no real write) +
    #      a capturing emitter -> the expected loop-L2 rows land; dossier byte-identical. ----
    import apply_head_window_grade as _ahwg
    _saved_apply = _ahwg.apply_grade
    applied_patches: list = []

    def _stub_apply_grade(grade, *, dry_run=False, strict_slugs=True):
        applied_patches.append(dict(grade))
        return dpath  # pretend we wrote; touch NOTHING on disk

    db_led = tmp / "iv_event_ledger.sqlite"
    _fresh_db(db_led)
    _insert_event(db_led, "2099-07-07", "DEAL", "MATERIAL",
                  "Company bags order worth Rs 8000 crore",
                  "large multi-year supply agreement; earning power steps up")
    before_led = dpath.read_bytes()
    sink_int: list = []
    _ahwg.apply_grade = _stub_apply_grade
    try:
        summary_led = run(db_led, apply=True, apply_sheet=False, injected=None, only_ticker=tk,
                          pending_dir=tmp / "pending_iv_ledger",
                          log_path=tmp / "log_iv_ledger.jsonl",
                          iv_estimator=fake_estimator_grounded,
                          board_checker=fake_board_aligned,
                          iv_fundamentals={"eps": 25.0, "roce_pct": 22.0, "roe_pct": 20.0},
                          ledger_emit=_mk_capturing_emit(sink_int))
    finally:
        _ahwg.apply_grade = _saved_apply
    # the auto path DID apply (patch captured) and DID emit loop-L2 ledger rows
    cond = (len(applied_patches) >= 1
            and any(t == tk for t, *_ in summary_led.get("iv_events", []))
            and len(sink_int) >= 1
            and all(r["actor"] == "loop-L2" for r in sink_int)
            and all(r["trigger_event_id"] == f"{tk}|2099-07-07|DEAL|indmoney"
                    for r in sink_int))
    print(f"[{'PASS' if cond else 'FAIL'}] (int) run(apply) auto-regrade emits loop-L2 rows "
          f"with event provenance ({len(sink_int)} row(s), fields="
          f"{sorted({r['field'] for r in sink_int})})")
    ok &= cond
    # every emitted field is a legal ledger field (schema sanity on the integration path)
    cond = all(r["field"] in decision_ledger.FIELD_ENUM for r in sink_int)
    print(f"[{'PASS' if cond else 'FAIL'}] (int) all emitted fields are valid ledger fields")
    ok &= cond
    # dossier untouched (apply_grade stubbed) — the ledger test writes NO real state
    cond = dpath.read_bytes() == before_led
    print(f"[{'PASS' if cond else 'FAIL'}] (int) dossier {tk}.md byte-identical "
          f"(apply_grade stubbed; ledger test writes no real dossier)")
    ok &= cond

    # ---- (PW-38) L2 re-grade bumps graded to cycle date ----
    _cycle_t = date.today().isoformat()
    cond = (len(applied_patches) >= 1
            and applied_patches[-1].get("graded") == _cycle_t)
    print(f"[{'PASS' if cond else 'FAIL'}] (PW-38) IV re-grade apply patch graded={_cycle_t} "
          f"(was {applied_patches[-1].get('graded') if applied_patches else '?'})")
    ok &= cond
    cond = all(k not in (applied_patches[-1] if applied_patches else {})
               for k in ("intrinsic_value_low", "intrinsic_value_high", "sell"))
    print(f"[{'PASS' if cond else 'FAIL'}] (PW-38) apply patch carries no legacy IV keys")
    ok &= cond

    # ---- (fail) a ledger-write FAILURE is loud but NEVER aborts the applied re-grade ----
    def _raising_emit(*, ticker, field, old, new, trigger_event_id, actor):
        raise RuntimeError("simulated ledger I/O failure")

    applied_patches.clear()
    db_fail = tmp / "iv_event_ledger_fail.sqlite"
    _fresh_db(db_fail)
    _insert_event(db_fail, "2099-08-08", "DEAL", "MATERIAL",
                  "Company bags order worth Rs 9000 crore",
                  "earning power steps up; ledger emitter will raise")
    before_fail = dpath.read_bytes()
    _ahwg.apply_grade = _stub_apply_grade
    crashed = False
    try:
        summary_fail = run(db_fail, apply=True, apply_sheet=False, injected=None,
                           only_ticker=tk, pending_dir=tmp / "pending_iv_fail",
                           log_path=tmp / "log_iv_fail.jsonl",
                           iv_estimator=fake_estimator_grounded,
                           board_checker=fake_board_aligned,
                           iv_fundamentals={"eps": 25.0, "roce_pct": 22.0, "roe_pct": 20.0},
                           ledger_emit=_raising_emit)
    except Exception:
        crashed = True
    finally:
        _ahwg.apply_grade = _saved_apply
    # the run did NOT crash, and the re-grade STILL applied (patch captured) despite the
    # ledger raising on every emit — the audit failure is contained, the apply proceeds.
    cond = (not crashed and len(applied_patches) >= 1
            and any(t == tk for t, *_ in summary_fail.get("iv_events", [])))
    print(f"[{'PASS' if cond else 'FAIL'}] (fail) ledger emitter raising does NOT abort the "
          f"applied re-grade (run ok, patch applied)")
    ok &= cond
    cond = dpath.read_bytes() == before_fail
    print(f"[{'PASS' if cond else 'FAIL'}] (fail) dossier still byte-identical on the "
          f"ledger-failure path (apply_grade stubbed)")
    ok &= cond

    # =======================================================================
    # PW-20 — event-lifecycle repair: checked ≠ processed, onboarding backfill, drain planner,
    # and the REVIEW-FIX consult budget (fresh-first, backlog behind DRAIN_GO). All offline:
    # explicit EMPTY-SCHEMA throwaway DBs (never a copy of the live index, so these pass
    # identically whether or not data/state/event_index.sqlite exists), injected decisions,
    # monkeypatched universe, captured stdout. NO consult, NO real drain, NO dossier/sheet write.
    # =======================================================================
    print("\n" + "-" * 64)
    print("  PW-20 — checked≠processed / consult budget / DRAIN_GO / backfill / drain (offline)")
    print("-" * 64)
    import os as _os

    def _empty_db(path):
        c0 = connect(path)
        c0.executescript(
            "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,"
            "severity TEXT,source TEXT,url TEXT,headline TEXT,description TEXT,"
            "first_seen TIMESTAMP,applied_state TEXT DEFAULT 'new',"
            "UNIQUE(ticker,event_date,headline));"
            "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
        c0.commit(); c0.close()

    def _ins_event(path, tkr, date_, etype, sev, headline):
        c = connect(path)
        c.execute(
            "INSERT OR IGNORE INTO events(ticker,event_date,event_type,severity,source,url,"
            "headline,description,first_seen,applied_state) VALUES(?,?,?,?,?,?,?,?,?, 'new')",
            (tkr, date_, etype, sev, "indmoney", None, headline, "test fixture",
             datetime.now().isoformat(timespec="seconds")))
        c.commit(); c.close()

    def _drain_env(value):
        """Force DRAIN_GO to `value` (None = unset); returns the saved prior value."""
        saved = _os.environ.pop("DRAIN_GO", None)
        if value is not None:
            _os.environ["DRAIN_GO"] = value
        return saved

    def _drain_restore(saved):
        _os.environ.pop("DRAIN_GO", None)
        if saved is not None:
            _os.environ["DRAIN_GO"] = saved

    today_iso_t = date.today().isoformat()
    d1_t = (date.today() - timedelta(days=1)).isoformat()    # 1 day old  -> FRESH (≤ grace)
    d5_t = (date.today() - timedelta(days=5)).isoformat()    # 5 days old -> BACKLOG
    d10_t = (date.today() - timedelta(days=10)).isoformat()
    d40_t = (date.today() - timedelta(days=40)).isoformat()

    # ---- (a) BACKDATED SELECTION (unit): a 5-day-old MATERIAL event, applied_state='new',
    #          with the swept CURSOR ALREADY AT TODAY, IS returned by open_triage_events —
    #          the load-bearing decoupling (pre-PW-20 the since-window hid it forever) — and
    #          _split_fresh_backlog classifies it BACKLOG (older than the grace window). ----
    db_bd = tmp / "pw20_backdated.sqlite"
    _empty_db(db_bd)
    cbd = connect(db_bd)
    # cursor already advanced to today (the exact condition that used to drop the event).
    cbd.execute("INSERT INTO swept(ticker,last_event_checked) VALUES(?,?)", (tk, today_iso_t))
    cbd.commit(); cbd.close()
    _ins_event(db_bd, tk, d5_t, "RESULTS", "MATERIAL",
               "BACKDATED MATERIAL 5d old (cursor already at today)")
    cbd = connect(db_bd)
    sel = open_triage_events(cbd, tk)
    cbd.close()
    cond = (len(sel) == 1 and sel[0]["event_date"] == d5_t
            and sel[0]["applied_state"] == "new")
    print(f"[{'PASS' if cond else 'FAIL'}] (a) backdated 'new' MATERIAL (cursor@today) IS "
          f"selected by open_triage_events (date-gate decoupled)")
    ok &= cond
    fr_ev, bk_ev = _split_fresh_backlog(sel, date.today())
    cond = fr_ev == [] and len(bk_ev) == 1
    print(f"[{'PASS' if cond else 'FAIL'}] (a) 5d-old event splits to BACKLOG "
          f"(fresh={len(fr_ev)}, backlog={len(bk_ev)})")
    ok &= cond

    # ---- (b) REVIEW-FIX: backlog-only + DRAIN_GO UNSET => ZERO consults; the event stays
    #          'new' (NOT routed, NOT stamped processed); the swept CHECKED stamp still
    #          advances (review-fix item 4). 72 keeps counting it — intended honest state. ----
    saved_go = _drain_env(None)
    try:
        pend_b = tmp / "pending_pw20_held"
        summ_b = run(db_bd, apply=False, apply_sheet=False, injected=injected,
                     only_ticker=tk, pending_dir=pend_b,
                     log_path=tmp / "log_pw20_held.jsonl")
    finally:
        _drain_restore(saved_go)
    cbd = connect(db_bd)
    st_b = cbd.execute("SELECT applied_state FROM events WHERE ticker=? AND event_date=?",
                       (tk, d5_t)).fetchone()
    wm_b = cbd.execute("SELECT last_event_checked, last_event_processed FROM swept "
                       "WHERE ticker=?", (tk,)).fetchone()
    cbd.close()
    cond = (summ_b.get("consults") == 0
            and st_b and st_b["applied_state"] == "new"
            and not (pend_b / f"{tk}.json").exists()
            and any(t == tk for t, *_ in summ_b.get("backlog_held", []))
            and wm_b and str(wm_b["last_event_checked"])[:10] == today_iso_t
            and not wm_b["last_event_processed"])
    print(f"[{'PASS' if cond else 'FAIL'}] (b) backlog + DRAIN_GO unset => ZERO consults, event "
          f"stays 'new', swept CHECKED still stamped today, processed watermark empty")
    ok &= cond

    # ---- (a') REVIEW-FIX: DRAIN_GO=1 => the SAME backlog event IS consulted (1 consult,
    #           phase=drain) + routed queued-L2; dossier byte-identical in dry-run. ----
    before_bd = dpath.read_bytes()
    pend_bd = tmp / "pending_pw20_backdated"
    saved_go = _drain_env("1")
    try:
        summ_bd = run(db_bd, apply=False, apply_sheet=False, injected=injected,
                      only_ticker=tk, pending_dir=pend_bd,
                      log_path=tmp / "log_pw20_bd.jsonl")
    finally:
        _drain_restore(saved_go)
    cbd = connect(db_bd)
    st_bd = cbd.execute("SELECT applied_state FROM events WHERE ticker=? AND event_date=?",
                        (tk, d5_t)).fetchone()
    wm = cbd.execute("SELECT last_event_checked, last_event_processed FROM swept "
                     "WHERE ticker=?", (tk,)).fetchone()
    cbd.close()
    cond = (st_bd and st_bd["applied_state"] == "queued-L2"
            and summ_bd.get("consults") == 1
            and any(t == tk for t, _ in summ_bd.get("queued_l2", []))
            and any(p[3] == "drain" for p in summ_bd.get("processed", []))
            and dpath.read_bytes() == before_bd)
    print(f"[{'PASS' if cond else 'FAIL'}] (a') DRAIN_GO=1 => backlog event consulted (1 consult, "
          f"phase=drain) + routed queued-L2 (dossier byte-identical in dry-run)")
    ok &= cond

    # ---- (a2) PROCESSED WATERMARK distinct from the CHECKED stamp: the drain routing above
    #           advanced last_event_processed to the EVENT's date; last_event_checked stays
    #           the sweep stamp (today). ----
    cond = (wm is not None and str(wm["last_event_processed"])[:10] == d5_t
            and str(wm["last_event_checked"])[:10] == today_iso_t)
    print(f"[{'PASS' if cond else 'FAIL'}] (a2) processed watermark={str(wm['last_event_processed'])[:10] if wm else None} "
          f"(event date) ≠ checked stamp={str(wm['last_event_checked'])[:10] if wm else None} (today)")
    ok &= cond

    # ---- (d') REVIEW-FIX: a FRESH (1d-old, ≤ grace) MATERIAL event IS consulted WITHOUT
    #           DRAIN_GO — the ticket's original acceptance criterion survives the budget. ----
    db_fr = tmp / "pw20_fresh.sqlite"
    _empty_db(db_fr)
    _ins_event(db_fr, tk, d1_t, "RESULTS", "MATERIAL", "FRESH MATERIAL 1d old")
    pend_fr = tmp / "pending_pw20_fresh"
    saved_go = _drain_env(None)
    try:
        summ_fr = run(db_fr, apply=False, apply_sheet=False, injected=injected,
                      only_ticker=tk, pending_dir=pend_fr,
                      log_path=tmp / "log_pw20_fresh.jsonl")
    finally:
        _drain_restore(saved_go)
    cfr = connect(db_fr)
    st_fr = cfr.execute("SELECT applied_state FROM events WHERE ticker=? AND event_date=?",
                        (tk, d1_t)).fetchone()
    cfr.close()
    cond = (summ_fr.get("consults") == 1
            and any(p[3] == "fresh" for p in summ_fr.get("processed", []))
            and st_fr and st_fr["applied_state"] == "queued-L2"
            and summ_fr.get("backlog_held") == [])
    print(f"[{'PASS' if cond else 'FAIL'}] (d') fresh (1d ≤ {FRESH_EVENT_GRACE_DAYS}d grace) "
          f"MATERIAL consulted WITHOUT DRAIN_GO (phase=fresh, routed queued-L2)")
    ok &= cond

    # ---- (bud) REVIEW-FIX: the consult budget caps ONE cycle. 30 synthetic tickers with
    #            FRESH events (>= budget+5) => exactly CYCLE_CONSULT_BUDGET consulted, the
    #            rest budget-deferred, ALL still stamped checked. Universe + dossiers are
    #            monkeypatched module globals (the 72-suite pattern); consult path is the
    #            injected decision (no brain anywhere). ----
    n_syn = CYCLE_CONSULT_BUDGET + 5
    syn_doss = {}
    for i in range(n_syn):
        tkr = f"SYN{i:02d}"
        syn_fm = {"ticker": tkr, "company": f"Synthetic {i} Ltd", "verdict_v2": "WATCH",
                  "conviction_level": "3", "iv_low": "200", "iv_base": "260",
                  "iv_high": "340", "current_price": "240", "graded": today_iso_t}
        syn_doss[tkr] = (tmp / f"{tkr}.md", syn_fm,
                         f"---\nticker: {tkr}\n---\n\n## One-line thesis\nx\n")
    db_bud = tmp / "pw20_budget.sqlite"
    _empty_db(db_bud)
    for i in range(n_syn):
        _ins_event(db_bud, f"SYN{i:02d}", d1_t, "RESULTS", "MATERIAL",
                   f"fresh synthetic event {i}")
    _saved_lad, _saved_st = globals()["load_all_dossiers"], globals()["sweep_tickers"]
    saved_go = _drain_env(None)
    try:
        globals()["load_all_dossiers"] = lambda *a, **k: syn_doss
        globals()["sweep_tickers"] = lambda *a, **k: set(syn_doss.keys())
        summ_bud = run(db_bud, apply=False, apply_sheet=False, injected=injected,
                       pending_dir=tmp / "pending_pw20_budget",
                       log_path=tmp / "log_pw20_budget.jsonl")
    finally:
        globals()["load_all_dossiers"], globals()["sweep_tickers"] = _saved_lad, _saved_st
        _drain_restore(saved_go)
    cond = (summ_bud.get("consults") == CYCLE_CONSULT_BUDGET
            and len(summ_bud.get("budget_deferred", [])) == n_syn - CYCLE_CONSULT_BUDGET
            and len(summ_bud.get("stamped", [])) == n_syn)
    print(f"[{'PASS' if cond else 'FAIL'}] (bud) {n_syn} fresh events vs budget "
          f"{CYCLE_CONSULT_BUDGET} => consults={summ_bud.get('consults')}, deferred="
          f"{len(summ_bud.get('budget_deferred', []))}, all {n_syn} stamped checked")
    ok &= cond

    # ---- (c') REVIEW-FIX: the DRAIN. 30 synthetic BACKLOG tickers (5 RED@10d + 25
    #            MATERIAL@40d). Flag OFF => ZERO consults, all 30 held. Flag ON => exactly
    #            the budget consulted in DRAIN order (all 5 REDs first), rest deferred. ----
    db_drn = tmp / "pw20_drain_run.sqlite"
    _empty_db(db_drn)
    for i in range(5):
        _ins_event(db_drn, f"SYN{i:02d}", d10_t, "GOVERNANCE", "RED", f"backlog RED {i}")
    for i in range(5, n_syn):
        _ins_event(db_drn, f"SYN{i:02d}", d40_t, "RESULTS", "MATERIAL",
                   f"backlog MATERIAL {i}")
    _saved_lad, _saved_st = globals()["load_all_dossiers"], globals()["sweep_tickers"]
    saved_go = _drain_env(None)
    try:
        globals()["load_all_dossiers"] = lambda *a, **k: syn_doss
        globals()["sweep_tickers"] = lambda *a, **k: set(syn_doss.keys())
        summ_off = run(db_drn, apply=False, apply_sheet=False, injected=injected,
                       pending_dir=tmp / "pending_pw20_drain_off",
                       log_path=tmp / "log_pw20_drain_off.jsonl")
    finally:
        globals()["load_all_dossiers"], globals()["sweep_tickers"] = _saved_lad, _saved_st
        _drain_restore(saved_go)
    cond = (summ_off.get("consults") == 0
            and len(summ_off.get("backlog_held", [])) == n_syn
            and len(summ_off.get("stamped", [])) == n_syn)
    print(f"[{'PASS' if cond else 'FAIL'}] (c') flag OFF: 0 consults, {n_syn} backlog held, "
          f"all stamped checked")
    ok &= cond
    _saved_lad, _saved_st = globals()["load_all_dossiers"], globals()["sweep_tickers"]
    saved_go = _drain_env("1")
    try:
        globals()["load_all_dossiers"] = lambda *a, **k: syn_doss
        globals()["sweep_tickers"] = lambda *a, **k: set(syn_doss.keys())
        summ_on = run(db_drn, apply=False, apply_sheet=False, injected=injected,
                      pending_dir=tmp / "pending_pw20_drain_on",
                      log_path=tmp / "log_pw20_drain_on.jsonl")
    finally:
        globals()["load_all_dossiers"], globals()["sweep_tickers"] = _saved_lad, _saved_st
        _drain_restore(saved_go)
    procd = summ_on.get("processed", [])
    cond = (summ_on.get("consults") == CYCLE_CONSULT_BUDGET
            and len(procd) == CYCLE_CONSULT_BUDGET
            and all(p[1] == "RED" for p in procd[:5])
            and all(p[3] == "drain" for p in procd)
            and len(summ_on.get("budget_deferred", [])) == n_syn - CYCLE_CONSULT_BUDGET)
    print(f"[{'PASS' if cond else 'FAIL'}] (c') DRAIN_GO=1: consults={summ_on.get('consults')} "
          f"in DRAIN order (first5={[p[1] for p in procd[:5]]}), deferred="
          f"{len(summ_on.get('budget_deferred', []))}")
    ok &= cond

    # ---- (e) REVIEW-FIX 🟡: ensure_processed_column NEVER raises — a db with NO swept table
    #          (a brand-new/foreign index 70 has not initialised) is a NO-OP instead of an
    #          OperationalError that would brick the whole cycle at run() start. ----
    db_nosw = tmp / "pw20_noswept.sqlite"
    cns = sqlite3.connect(str(db_nosw))       # raw connection: NO row_factory, NO swept table
    cns.execute("CREATE TABLE events(ticker TEXT)")
    cns.commit()
    try:
        ensure_processed_column(cns)
        cond = True
    except Exception as exc:  # noqa: BLE001
        cond = False
        print(f"        raised: {exc}")
    cns.close()
    print(f"[{'PASS' if cond else 'FAIL'}] (e) ensure_processed_column on a NO-swept-table db "
          f"does NOT raise (no-op)")
    ok &= cond

    # ---- (c) ONBOARDING BACKFILL: a freshly-graded name (graded==today) that has NEVER been
    #          swept gets its window backfilled to graded−90d, so its pre-onboard filings are
    #          visible on the first cycle. An OLD dossier (graded long ago) or an already-swept
    #          one does NOT get the backfill. Pure-function test on dossier_since. ----
    db_ob = tmp / "pw20_onboard.sqlite"
    _empty_db(db_ob)
    cob = connect(db_ob)   # empty swept table → the onboard is "never swept"
    fresh_fm = {"ticker": "NEWCO", "graded": today_iso_t}
    since_fresh = dossier_since(fresh_fm, cob, "NEWCO")
    expected_floor = (date.today() - timedelta(days=BACKFILL_DAYS)).isoformat()
    cond = since_fresh == expected_floor
    print(f"[{'PASS' if cond else 'FAIL'}] (c) fresh-onboard (graded today, never swept) window "
          f"= graded−{BACKFILL_DAYS}d ({since_fresh}, expected {expected_floor})")
    ok &= cond
    # an OLD dossier (graded 40d ago, > ONBOARD_RECENT_DAYS) does NOT get the backfill: window is
    # just its graded date (normal max()-of-candidates behavior), NOT graded−90d.
    old_fm = {"ticker": "OLDCO", "graded": d40_t}
    since_old = dossier_since(old_fm, cob, "OLDCO")
    cond = (since_old == d40_t)
    print(f"[{'PASS' if cond else 'FAIL'}] (c) old dossier (graded {d40_t}, >{ONBOARD_RECENT_DAYS}d) "
          f"gets NO backfill (window={since_old}, not graded−90d)")
    ok &= cond
    # a freshly-graded name that HAS already been swept (has a last_event_checked row) does NOT
    # re-open the 90d window — its window is the swept stamp (later than graded−90d).
    cob.execute("INSERT INTO swept(ticker,last_event_checked) VALUES(?,?)", ("SWEPTCO", today_iso_t))
    cob.commit()
    swept_fm = {"ticker": "SWEPTCO", "graded": today_iso_t}
    since_swept = dossier_since(swept_fm, cob, "SWEPTCO")
    cob.close()
    cond = (since_swept == today_iso_t)   # swept stamp (today) beats graded−90d
    print(f"[{'PASS' if cond else 'FAIL'}] (c) freshly-graded but ALREADY-swept name gets NO "
          f"backfill (window={since_swept} = swept stamp, not graded−90d)")
    ok &= cond

    # ---- (d) DRAIN DRY-RUN: the planner lists the backlog RED-first then oldest-first, slices
    #          by the ~25/day budget, and CONSULTS NOTHING. Build a throwaway backlog and assert
    #          the plan order + that the print path writes NO state and spawns NO subprocess.
    #          drain_go_enabled() defaults OFF. ----
    db_dr = tmp / "pw20_drain.sqlite"
    _empty_db(db_dr)
    for tk_, dt_, ty_, sv_, hl_ in [
        ("REDCO", d40_t, "GOVERNANCE", "RED", "RED governance event (oldest RED)"),
        ("REDCO2", d5_t, "GOVERNANCE", "RED", "RED event (newer RED)"),
        ("MATCO", d40_t, "RESULTS", "MATERIAL", "MATERIAL oldest"),
        ("MATCO2", d5_t, "RESULTS", "MATERIAL", "MATERIAL newer"),
        ("INFOCO", d40_t, "FILING", "INFO", "INFO never appears in the drain"),
    ]:
        _ins_event(db_dr, tk_, dt_, ty_, sv_, hl_)
    cdr = connect(db_dr)
    plan = drain_plan(cdr, budget=DRAIN_BUDGET)
    cdr.close()
    order = [(r["severity"], r["ticker"]) for r in plan["rows"]]
    # expected: both REDs first (oldest→newest), then both MATERIALs (oldest→newest); INFO absent.
    expected_order = [("RED", "REDCO"), ("RED", "REDCO2"),
                      ("MATERIAL", "MATCO"), ("MATERIAL", "MATCO2")]
    cond = (order == expected_order and plan["total"] == 4
            and plan["by_severity"] == {"RED": 2, "MATERIAL": 2})
    print(f"[{'PASS' if cond else 'FAIL'}] (d) drain_plan RED-first then oldest-first, INFO "
          f"excluded (order={order})")
    ok &= cond
    # print_drain_plan runs read-only and consults NOTHING: patch subprocess.run in THIS module's
    # namespace to a tripwire that fails the test if the drain path spawns anything.
    import io
    from contextlib import redirect_stdout
    _spawned = {"hit": False}
    _saved_run = globals().get("subprocess")
    class _NoSpawn:
        def run(self, *a, **k):
            _spawned["hit"] = True
            raise AssertionError("drain dry-run spawned a subprocess (must consult NOTHING)")
        def __getattr__(self, n):
            return getattr(_saved_run, n)
    globals()["subprocess"] = _NoSpawn()
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            print_drain_plan(plan)
    finally:
        globals()["subprocess"] = _saved_run
    out = buf.getvalue()
    cond = (_spawned["hit"] is False and "DRAIN DRY-RUN" in out
            and "consulted NOTHING" in out and "REDCO" in out
            and "DRAIN_GO=1" in out)
    print(f"[{'PASS' if cond else 'FAIL'}] (d) print_drain_plan is read-only (no subprocess "
          f"spawned; header says consulted NOTHING; RED listed first)")
    ok &= cond
    # drain_go_enabled() default OFF (env not set) — the polite refusal path.
    import os as _os
    _saved_go = _os.environ.pop("DRAIN_GO", None)
    try:
        cond = drain_go_enabled() is False
    finally:
        if _saved_go is not None:
            _os.environ["DRAIN_GO"] = _saved_go
    print(f"[{'PASS' if cond else 'FAIL'}] (d) drain_go_enabled() defaults OFF (DRAIN_GO unset)")
    ok &= cond
    # DRAIN_GO=1 arms it (but the executor is still NOT run here — PW-20 ships planner + gate only).
    _saved_go2 = _os.environ.get("DRAIN_GO")
    _os.environ["DRAIN_GO"] = "1"
    try:
        cond = drain_go_enabled() is True
    finally:
        if _saved_go2 is None:
            _os.environ.pop("DRAIN_GO", None)
        else:
            _os.environ["DRAIN_GO"] = _saved_go2
    print(f"[{'PASS' if cond else 'FAIL'}] (d) drain_go_enabled() True only when DRAIN_GO=1")
    ok &= cond

    # ---- publish ONE documented example proposal (the only intentional real-state write;
    # the README references it as the live schema example). The test ticker's live proposal
    # stayed in the throwaway dir, so real pending_reviews/<TICKER>.json is never created. ----
    example = PENDING_DIR / "_EXAMPLE.json"
    if pending_path.exists():
        PENDING_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy(pending_path, example)

    shutil.rmtree(tmp, ignore_errors=True)

    # PW-21: restore the real ledger writer pinned at the top of test_mode.
    decision_ledger.emit = _saved_ledger_emit

    print("\n" + "=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print(f"documented example proposal → {example}")
    print("=" * 64 + "\n")
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Phase-4 refresh orchestrator (MAKER).")
    ap.add_argument("--apply", action="store_true",
                    help="Apply L1 head-window edits (default: DRY-RUN, no edits).")
    ap.add_argument("--apply-sheet", action="store_true",
                    help="Also propagate L1 one-liners to the Sheet 'Why' (OFF by default; "
                         "never touches the LOCKED Action Dashboard).")
    ap.add_argument("--db", default=str(DB_FILE), help=f"event index (default {DB_FILE})")
    ap.add_argument("--ticker", default=None, help="Restrict the run to one held ticker.")
    ap.add_argument("--pending-dir", default=str(PENDING_DIR),
                    help="Where L2 proposals are written (override for isolated tests).")
    ap.add_argument("--log", default=str(REFRESH_LOG),
                    help="refresh_log.jsonl path (override for isolated tests).")
    ap.add_argument("--state-md", default=str(STATE_MD),
                    help="Kill-switch file (override for isolated tests).")
    ap.add_argument("--inject-decision", default=None,
                    help="Path to a JSON decision fixture (testing only; fabricated path).")
    ap.add_argument("--drain-dry-run", action="store_true",
                    help="PW-20: print the current 'new' MATERIAL/RED backlog in DRAIN order "
                         "(RED first, oldest first) + the ~25-consults/day slicing, then exit. "
                         "READ-ONLY — consults NOTHING, writes NOTHING. The real drain is gated "
                         "behind env DRAIN_GO=1 (default OFF).")
    ap.add_argument("--test", action="store_true",
                    help="Forced-L2 self-test on a throwaway DB; real state untouched.")
    args = ap.parse_args(argv)

    if args.test:
        return test_mode()

    # PW-20: founder-gated drain. The dry-run plan is always available (read-only). An ACTUAL
    # drain start requires DRAIN_GO=1; without it we print the plan and refuse to start, politely.
    if args.drain_dry_run:
        con = connect(Path(args.db))
        ensure_processed_column(con)   # harmless; keeps a fresh DB consistent
        try:
            universe = sweep_tickers()
        except Exception:
            universe = None
        plan = drain_plan(con, universe=universe)
        con.close()
        print_drain_plan(plan)
        if not drain_go_enabled():
            print("[drain] DRAIN_GO is not set — this was a DRY-RUN only. No consult ran and no "
                  "state changed. Export DRAIN_GO=1 to arm the drain: subsequent 71 runs will "
                  f"then consult backlog events RED-first, oldest-first, ≤{CYCLE_CONSULT_BUDGET} "
                  "consults/cycle (after fresh events).")
        else:
            print("[drain] DRAIN_GO=1 is armed. The NEXT 71 run's backlog phase will consult "
                  f"backlog events RED-first, oldest-first, ≤{CYCLE_CONSULT_BUDGET}/cycle after "
                  "fresh events. This dry-run itself still consulted NOTHING.")
        return 0

    injected = None
    if args.inject_decision:
        injected = json.loads(Path(args.inject_decision).read_text())

    summary = run(Path(args.db), apply=args.apply, apply_sheet=args.apply_sheet,
                  injected=injected, only_ticker=args.ticker,
                  pending_dir=Path(args.pending_dir), log_path=Path(args.log),
                  state_md=Path(args.state_md))
    if summary.get("paused"):
        return 0
    print("\n" + "=" * 64)
    print(f"71_refresh_orchestrator — {summary['mode']}  "
          f"({datetime.now():%Y-%m-%d %H:%M})")
    print("=" * 64)
    print(f"stamped(L0)={len(summary['stamped'])}  "
          f"applied-L1={len(summary['applied_l1'])}  "
          f"queued-L2={len(summary['queued_l2'])}  skipped={len(summary['skipped'])}")
    for tk, out in summary["queued_l2"]:
        print(f"  ⏳ L2 PENDING  {tk} → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
