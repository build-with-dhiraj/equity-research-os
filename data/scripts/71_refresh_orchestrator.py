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
from datetime import date, datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent                       # /Users/pw/invest
STATE_DIR = REPO_ROOT / "data" / "state"
DOSSIER_DIR = REPO_ROOT / "vault" / "research" / "dossiers"
POSITIONS_DIR = REPO_ROOT / "vault" / "positions"
PENDING_DIR = STATE_DIR / "pending_reviews"
REFRESH_LOG = STATE_DIR / "refresh_log.jsonl"
DB_FILE = STATE_DIR / "event_index.sqlite"
STATE_MD = REPO_ROOT / "STATE.md"

sys.path.insert(0, str(SCRIPT_DIR))
from dossier_fm import load_all_dossiers, parse_frontmatter  # noqa: E402
from held_universe import sweep_tickers  # noqa: E402  (snapshot-backed, degrade-safe)

# Severity ordering, mirrors 70_detect_material_events.py.
SEVERITY_RANK = {"INFO": 0, "MATERIAL": 1, "RED": 2}
# Conviction → required MoS (mirrors dossier_fm.REQ_MOS_BY_CONV; used to build head_patch).
REQ_MOS_BY_CONV = {5: 10, 4: 15, 3: 25, 2: 40, 1: 55}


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


def dossier_since(fm: dict, con: sqlite3.Connection, ticker: str) -> str:
    """Recency lower bound = max(graded, last_event_checked) for the ticker.

    Reads the dossier frontmatter (graded / last_event_checked) and the event-index
    `swept` cursor, returning the latest ISO date (date-only)."""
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


def open_material_events(con: sqlite3.Connection, ticker: str, since_iso: str) -> list:
    """MATERIAL/RED events for a ticker since `since_iso`, NOT already routed.

    Idempotency: rows whose applied_state is already 'applied-L1' or 'queued-L2' are
    excluded so re-runs never re-route them."""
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
    con.execute(
        """
        INSERT INTO swept (ticker, last_event_checked) VALUES (?, ?)
        ON CONFLICT(ticker) DO UPDATE SET last_event_checked = excluded.last_event_checked
        """,
        (ticker, today_iso),
    )


def mark_event_state(con: sqlite3.Connection, ev: sqlite3.Row, new_state: str) -> None:
    con.execute(
        "UPDATE events SET applied_state = ? "
        "WHERE ticker = ? AND event_date = ? AND headline = ?",
        (new_state, ev["ticker"], ev["event_date"], ev["headline"]),
    )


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
        "--step", "conviction", "--corpus", "binding",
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
        state_md: Path = STATE_MD, coln_runner=subprocess.run) -> dict:
    today = date.today()
    today_iso = today.isoformat()

    if loop_paused(state_md):
        print("[71_refresh] STATE.md kill-switch ACTIVE (loop-pause-all). No-op, exit 0.")
        return {"paused": True, "stamped": [], "applied_l1": [], "queued_l2": []}

    con = connect(db_path)
    dossiers = load_all_dossiers()
    universe = sweep_tickers()
    if only_ticker:
        universe = {only_ticker.upper()} & universe or {only_ticker.upper()}

    summary = {"paused": False, "mode": "apply" if apply else "dry-run",
               "stamped": [], "applied_l1": [], "queued_l2": [], "skipped": [],
               "coln_refreshed": []}

    for ticker in sorted(universe):
        if ticker not in dossiers:
            summary["skipped"].append((ticker, "no-dossier"))
            continue
        fp, fm, text = dossiers[ticker]
        body = text  # full text; get_iv_triple/extract operate on body-only internally

        since = dossier_since(fm, con, ticker)
        events = open_material_events(con, ticker, since)

        # L0: stamp the cursor for EVERY swept held name (proves "checked").
        stamp_swept(con, ticker, today_iso)
        summary["stamped"].append(ticker)
        stale = days_stale(fm, today)

        if not events:
            log_row({"ts": today_iso, "ticker": ticker, "status": "stamped",
                     "event_date": None, "event_type": None, "severity": None,
                     "source": None, "days_stale": stale, "proposed_delta": None,
                     "mode": summary["mode"]}, log_path)
            continue

        # Process the single most-recent open MATERIAL event (highest precision first).
        ev = max(events, key=lambda r: (r["event_date"], SEVERITY_RANK[r["severity"]]))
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
                continue
            out = write_pending(ticker, ev, decision, head_patch, pending_dir)
            mark_event_state(con, ev, "queued-L2")
            con.commit()
            summary["queued_l2"].append((ticker, str(out)))
            log_row({"ts": today_iso, "ticker": ticker, "status": "queued-L2",
                     "event_date": ev["event_date"], "event_type": ev["event_type"],
                     "severity": ev["severity"], "source": ev["source"],
                     "days_stale": stale, "proposed_delta": delta,
                     "mode": summary["mode"]}, log_path)
            print(f"[L2] {ticker}: verdict/conviction delta → PENDING proposal {out.name} "
                  f"(NOT applied; dossier head & Sheet untouched)")
            continue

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
            continue
        if apply:
            _apply_l1(ticker, fm, body, decision, thesis, ev, apply_sheet)
            mark_event_state(con, ev, "applied-L1")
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

    con.commit()
    con.close()
    return summary


def _apply_l1(ticker: str, fm: dict, body: str, decision: dict, thesis: str,
              ev: sqlite3.Row, apply_sheet: bool) -> None:
    """Apply an L1 head-window edit via apply_head_window_grade (HEAD_LIMIT=4000).

    L1 keeps verdict/conviction unchanged — only the one-line thesis and
    last_event_checked stamp move. Reuses the existing apply path; no logic duplicated."""
    from apply_head_window_grade import apply_grade  # reuse, do not reinvent

    patch = build_head_patch(ticker, fm, decision["proposed"], body,
                             decision["cites_principles"], thesis)
    patch["graded"] = fm.get("graded") or date.today().isoformat()
    patch["last_event_checked"] = date.today().isoformat()
    # strict_slugs=False: L1 cites come from the live brain consult, not a grill JSON.
    apply_grade(patch, dry_run=False, strict_slugs=False)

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

    # ---- publish ONE documented example proposal (the only intentional real-state write;
    # the README references it as the live schema example). The test ticker's live proposal
    # stayed in the throwaway dir, so real pending_reviews/<TICKER>.json is never created. ----
    example = PENDING_DIR / "_EXAMPLE.json"
    if pending_path.exists():
        PENDING_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy(pending_path, example)

    shutil.rmtree(tmp, ignore_errors=True)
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
    ap.add_argument("--test", action="store_true",
                    help="Forced-L2 self-test on a throwaway DB; real state untouched.")
    args = ap.parse_args(argv)

    if args.test:
        return test_mode()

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
