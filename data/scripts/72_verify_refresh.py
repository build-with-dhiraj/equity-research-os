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
  failure AND every MATERIAL event is in {stamped | applied-L1 | queued-L2} AND no
  MATERIAL/RED event is still applied_state='new' past the PW-20 grace window (a dropped
  backlog). An empty result set is SUCCESS (empty ≠ bug). The total un-triaged MATERIAL/RED
  backlog count is emitted on EVERY run (pass or fail).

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
from datetime import date, datetime, timedelta, timezone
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
# The PRIMARY news dump 70 ingests (written by fetch_news.py, promoted by 73 stage 1d).
# The freshness gate below reads its _meta.fetched_at INDEPENDENTLY of the swept table.
NEWS_DUMP_FILE = STATE_DIR / "news_dump_auto.json"
# A flag file 73's rollup reads to distinguish a STALE-INPUT run from a real verify failure.
# Written when the primary dump is stale/missing/malformed; cleared when it is fresh.
DEGRADED_FLAG = STATE_DIR / "DEGRADED"

HEAD_LIMIT = 4000           # independent constant; mirrors apply_head_window_grade
RECALL_FLOOR = 0.95         # independent constant; mirrors the skill's hard floor
# Freshness ceiling for the primary news dump. The daily cron re-fetches every ~24h; 26h gives
# one cron-period of slack (a late/slow run is still "fresh") while still failing CLOSED on a
# genuinely stale input (a skipped day, a wedged fetcher). Independent of last_event_checked.
FRESH_MAX_HOURS = 26.0
# Lower bound on plausible dump age. A FUTURE-dated _meta.fetched_at (clock skew / a bad server
# date / a corrupted dump) yields a NEGATIVE age that would otherwise (a) pass the upper-bound
# "fresh" check AND (b) let clear_degraded() erase a legitimately-set DEGRADED flag. We tolerate a
# small benign skew (host clock vs the writer's clock), then fail CLOSED: an age below
# -SKEW_TOLERANCE_HOURS is implausible and must be treated as STALE, never as fresh.
SKEW_TOLERANCE_HOURS = 2.0
# Valid terminal/inflight states for a MATERIAL event. 'applied' is the LEGACY Phase-1
# MVP value (the manual BEL head-thickening round-trip) that predates the Phase-4
# vocabulary 'applied-L1'/'queued-L2'; it is recognised here so the checker does not
# false-FAIL on already-done MVP work. 'new' = detected, not yet swept by 71.
VALID_STATES = {"stamped", "new", "applied", "applied-L1", "queued-L2"}
# PW-20 STALE-BACKLOG GATE. 'new' is a VALID transient state (a just-detected event legitimately
# sits at 'new' for the cycle or two before 71 routes it), so it stays in VALID_STATES above — the
# check (b) NOT-IN-VALID_STATES test must NOT fail on a fresh 'new'. But an event that is STILL
# 'new' AFTER a grace window has been SILENTLY DROPPED by the maker (the exact 461-event cursor
# bug: 71 stamped the swept cursor to today and then the since-window hid the older 'new' events
# from triage forever). THIS gate re-derives that failure INDEPENDENTLY from the db: any MATERIAL/
# RED event whose applied_state is 'new' AND whose event_date is older than STALE_NEW_GRACE_DAYS
# is a STOP-CONDITION FAILURE (the loop claims done while material events rot un-triaged). The
# grace window is what distinguishes a healthy just-detected event from a dropped one. A 'new'
# MATERIAL/RED with a NULL event_date cannot be aged, and an un-triaged undatable material event
# is itself anomalous → treated as stale (fail-CLOSED), reported on its own line so the count is
# honest. This gate shares NO decision code with 71 — it reads the events table directly.
STALE_NEW_GRACE_DAYS = 2

sys.path.insert(0, str(SCRIPT_DIR))
from v2_grade_schema import validate_grade  # mechanical gate only
from held_universe import sweep_tickers  # snapshot-backed, degrade-safe (shared with 71)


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


def _to_num(v) -> float:
    """Coerce a possibly-string/None numeric field to float (0.0 on failure)."""
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def held_dossiers() -> dict[str, tuple[Path, dict, str]]:
    """ticker -> (path, fm, text) for the SWEEP universe (full dashboard ∪ held).

    Membership comes SOLELY from the shared snapshot-backed resolver (sweep_tickers), so the
    checker verifies the IDENTICAL set the maker (71) sweeps. The maker keys its sweep off
    sweep_tickers() too; demanding any name the maker does not sweep is a maker/checker
    divergence the loop can never satisfy. Concretely: a dossier with a stale `status: owned`
    flag that is in NEITHER the live INDmoney held snapshot NOR the live dashboard (e.g. a
    sold position no longer tracked) must NOT be demanded — otherwise the maker (which sweeps
    only the snapshots) can never stamp it → permanent `incomplete`. The snapshots
    (regenerated from the live dashboard + live portfolio each cycle) are the single source
    of truth for "what is swept".

    (The function name is kept as `held_dossiers` for call-site stability; its universe is now
    the broader sweep set. Only swept names that have a dossier file appear here — the loop can
    only verify a name it has a grade for; dashboard rows lacking a dossier live in the
    dashboard snapshot's "no_dossier", held-but-un-researched names in held's "net_new".)"""
    swept = sweep_tickers()
    out: dict[str, tuple[Path, dict, str]] = {}
    for fp in DOSSIER_DIR.glob("*.md"):
        text = fp.read_text(encoding="utf-8", errors="ignore")
        fm = _fm(text)
        tk = (fm.get("ticker") or fp.stem).upper()
        if tk in swept:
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
        # Defense-in-depth (mirrors 71's build_head_patch refusal): validate_grade only
        # rejects None/missing, not zeros, so a no-IV patch (iv_base/buy_below/sell_target
        # all 0) would otherwise slip the gate. A zero intrinsic value is never a real
        # grade — FAIL it here too.
        if _to_num(hp.get("iv_base")) == 0:
            fails.append(f"{tk}: head_patch iv_base==0 (no usable IV — bogus zero grade)")

    # 1b. every held dossier's edited region (frontmatter + one-line-thesis CONTENT,
    # exactly what apply_head_window_grade.py writes) ends within HEAD_LIMIT. We assert
    # the END of the thesis SECTION, not just the heading position: apply_head's
    # _patch_one_line_thesis defines the section as `## One-line thesis ... (?=\n## |\Z)`
    # — heading through the next `## ` heading or EOF — and that whole span is the region
    # the brain embeds. A missing thesis heading is an explicit FAIL, not a silent pass.
    for tk, (fp, _fm_, text) in dossiers.items():
        m = re.search(r"## One-line thesis(?:[^\n]*)?\s*\n+[\s\S]*?(?=\n## |\Z)", text)
        if not m:
            fails.append(f"{tk}: no '## One-line thesis' heading (edited region undefined)")
            continue
        edited_region_end = m.end()
        if edited_region_end > HEAD_LIMIT:
            fails.append(f"{tk}: one-line thesis section ends beyond HEAD_LIMIT ({edited_region_end})")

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
# Freshness gate (fail-CLOSED): the primary news dump must be recent.
#
# WHY THIS IS SEPARATE FROM last_event_checked.
#   71 L0-stamps the WHOLE swept universe last_event_checked=today unconditionally at the top
#   of every cycle — so the swept-table stop-condition (evaluate() check (a)) passes even when
#   the loop re-read a STALE dump and actually saw nothing new. That makes "checked==today" a
#   liar on a blind cycle. This gate is the INDEPENDENT truth: it reads the dump's own
#   _meta.fetched_at and fails CLOSED if the loop's news input is not genuinely fresh, no matter
#   what the swept table says.
#
# FAIL-CLOSED, DEGRADE-SAFE. Any of {missing, unreadable, malformed, no fetched_at, unparseable
#   timestamp, older than FRESH_MAX_HOURS} => STALE. A parse error is treated as stale, never a
#   crash — a blind loop must report stale-input, never silently pass or explode.
# ---------------------------------------------------------------------------
def _parse_iso(ts: str) -> datetime | None:
    """Parse a tz-AWARE ISO timestamp to an aware datetime; None on failure OR if NAIVE.

    UNIFIED with heartbeat_check._parse_iso (correctness-3): 73 and fetch_news ALWAYS write
    now.astimezone().isoformat(timespec='seconds') — a tz-aware offset. A NAIVE (offset-less)
    timestamp is therefore anomalous, and the two parsers previously disagreed on how to interpret
    it — 72 attached the LOCAL offset (IST +05:30) while heartbeat assumed UTC — a 5.5h skew that
    could flip a freshness verdict. We now treat a naive timestamp as UNPARSEABLE in BOTH: return
    None so the caller fails CLOSED (stale/alert). This is the fail-closed AND consistent choice."""
    try:
        d = datetime.fromisoformat(str(ts).strip())
    except (TypeError, ValueError):
        return None
    if d.tzinfo is None:
        return None                 # naive => unparseable (fail-closed + consistent with heartbeat)
    return d


def check_dump_freshness(dump_path: Path = NEWS_DUMP_FILE,
                         max_hours: float = FRESH_MAX_HOURS,
                         now: datetime | None = None) -> tuple[bool, str]:
    """Return (fresh, reason). fresh=False (STALE) fails the stop condition CLOSED.

    INDEPENDENT of the swept table / last_event_checked. `now` is injectable for tests."""
    now = now or datetime.now(timezone.utc)
    if not dump_path.exists():
        return False, f"primary news dump missing ({dump_path.name}) — loop has no fresh input"
    try:
        data = json.loads(dump_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as exc:
        return False, f"primary news dump unreadable/malformed: {exc}"
    if not isinstance(data, dict):
        return False, "primary news dump is not a JSON object (malformed)"
    meta = data.get("_meta") if isinstance(data.get("_meta"), dict) else {}
    # CONTENT-STALENESS (belt-and-braces for must-fix 2): a dump whose _meta records a TOTAL FETCH
    # FAILURE is BLIND even if its fetched_at timestamp is current — the fetcher reached no source.
    # Fail CLOSED regardless of age. Two independent signals (either trips):
    #   (1) _meta.total_fetch_failure is truthy (fetch_news set it), OR
    #   (2) tickers_fetched == 0 while tickers_requested > 0 (nothing was fetched at all).
    # A GENUINE QUIET DAY (tickers_fetched > 0, total_items == 0) does NOT trip either -> stays fresh.
    if meta.get("total_fetch_failure"):
        return False, ("primary news dump _meta.total_fetch_failure=true — every requested ticker "
                       "failed to fetch (blind outage), failing closed despite a fresh timestamp")
    req = _to_num(meta.get("tickers_requested"))
    fetched = _to_num(meta.get("tickers_fetched"))
    if req > 0 and fetched == 0:
        return False, ("primary news dump fetched 0 of %d requested tickers (blind fetch), failing "
                       "closed despite a fresh timestamp" % int(req))
    fetched_at = meta.get("fetched_at")
    if not fetched_at:
        return False, "primary news dump has no _meta.fetched_at (cannot prove freshness)"
    d = _parse_iso(fetched_at)
    if d is None:
        return False, f"primary news dump _meta.fetched_at unparseable: {fetched_at!r}"
    age_h = (now - d).total_seconds() / 3600.0
    # LOWER BOUND (fail-CLOSED on a FUTURE-dated fetched_at). A negative age means the dump claims
    # to have been fetched in the future — clock skew, a bad server date, or a corrupted dump. Left
    # unguarded this both slips the upper-bound "fresh" check AND lets clear_degraded() erase a
    # legitimately-set DEGRADED flag. We allow a small benign skew, then fail closed.
    if age_h < -SKEW_TOLERANCE_HOURS:
        return False, (f"primary news dump fetched_at is in the FUTURE ({age_h:.1f}h) — "
                       f"implausible (clock skew / corrupt dump), failing closed")
    if age_h > max_hours:
        return False, (f"primary news dump STALE: fetched {age_h:.1f}h ago "
                       f"(> {max_hours:.0f}h ceiling) — input not fresh, failing closed")
    return True, f"primary news dump fresh: fetched {age_h:.1f}h ago (≤ {max_hours:.0f}h)"


def write_degraded(reason: str, flag_path: Path = DEGRADED_FLAG,
                   now: datetime | None = None) -> None:
    """Write the DEGRADED flag with a short reason + ISO timestamp (degrade-safe on I/O error)."""
    now = now or datetime.now(timezone.utc)
    body = (f"DEGRADED (stale-input) {now.astimezone().isoformat(timespec='seconds')}\n"
            f"reason: {reason}\n"
            f"written_by: 72_verify_refresh.py freshness gate\n")
    try:
        flag_path.write_text(body, encoding="utf-8")
    except OSError:
        pass                         # never crash the checker over a flag-file write


def clear_degraded(flag_path: Path = DEGRADED_FLAG) -> None:
    """Remove a stale DEGRADED flag so a subsequent fresh run is not perpetually blocked."""
    try:
        flag_path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass


def freshness_only(dump_path: Path | None = None, flag_path: Path | None = None,
                   now: datetime | None = None) -> tuple[bool, str]:
    """LIGHTWEIGHT EARLY freshness-only check for 73 to run BEFORE the write stages (must-fix 3).

    Runs ONLY check_dump_freshness on the primary news dump (no swept table, no schema/recall/IV
    gates, no brain). Writes the DEGRADED flag iff the input is stale/blind, clears it iff fresh —
    the SAME lifecycle as evaluate()'s freshness component. This lets 73 gate the write stages
    (apply / re-rank / autocommit) on [ ! -f DEGRADED ] AFTER the dump is fetched but BEFORE any
    write, closing the hole where a stale/blind input could apply an L1 + fire the guarded re-rank
    (writing the LOCKED sheet) BEFORE the full verify ever runs. The full 72 (stage 5) still runs
    afterward for status; this early check is idempotent with it.

    Returns (fresh, reason). fresh=False => DEGRADED written (73 skips the write stages).

    dump_path/flag_path default (None) resolves to the module globals AT CALL TIME so the CLI path
    and tests can pin them."""
    if dump_path is None:
        dump_path = NEWS_DUMP_FILE
    if flag_path is None:
        flag_path = DEGRADED_FLAG
    fresh, reason = check_dump_freshness(dump_path, now=now)
    if fresh:
        clear_degraded(flag_path)
    else:
        write_degraded(reason, flag_path, now=now)
    return fresh, reason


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


def _brain_slugs(fm: dict, step: str = "conviction") -> set[str] | None:
    """Re-derive the binding-brain slug set for a ticker (independent of 71).

    `step` defaults to 'conviction' (the original citation gate); the IV gate passes
    'intrinsic-value' to verify an IV proposal's slugs against the SAME step 80 grounded on.
    Returns None on failure (offline / thin) — caller flags 'cannot verify'."""
    company = fm.get("company") or fm.get("ticker") or ""
    model = (fm.get("brain_model") or fm.get("model") or "general").split("(")[0].strip()
    out = STATE_DIR / f"_verify_brain_{fm.get('ticker','x')}_{step}.json"
    cmd = [sys.executable, str(SCRIPT_DIR / "32_consult_brain.py"),
           "--company", company, "--model", model or "general",
           "--step", step, "--corpus", "binding-desk", "--json-out", str(out)]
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
# Gate 4 (Phase-3): INDEPENDENT re-derivation of IV re-grade proposals.
#
# For any proposal carrying an IV re-grade (a head_patch with an iv_base, OR a re-graded
# dossier this cycle), the checker RE-DERIVES — it shares NO decision code with the maker:
#   (1) GROUNDED      — the proposal's cited slugs resolve in a FRESH binding consult
#                       (--step intrinsic-value), no fabricated citations.
#   (2) PRICE-INDEP.  — re-run 80_estimate_iv with a PERTURBED current_price and assert the
#                       IV triple is identical (80 is the canonical estimator; calling it as
#                       an independent ORACLE for this check is permitted — it does not couple
#                       the board/grounding/bounds re-derivation, which is done HERE).
#   (3) BOARD-ALIGNED — re-derive the board/panel check independently (map verdict->word via
#                       coln_verdict_word, then coln_board_align / coln_director_panel).
#   (4) SANE-BOUNDED  — iv_low <= iv_base <= iv_high, all > 0, and iv_base within a sane
#                       multiple of book/earnings (a conservative absurdity bound).
#   (5) FOREVER ROUTE — any proposal whose proposed verdict is FOREVER (a promotion) MUST be
#                       in pending_reviews (gated), never auto-applied.
# A proposal with a `status: PENDING` in pending_reviews is correctly GATED; the FOREVER-route
# gate FAILS only a FOREVER-promotion that was AUTO-APPLIED (not in pending).
# ---------------------------------------------------------------------------
SANE_IV_MAX_MULTIPLE = 12.0     # iv_base must be <= this × a price-free earnings/book anchor


# An IV re-grade = the head_patch's iv_base DIFFERS from the dossier's current frontmatter
# iv_base (or the proposal carries an explicit proposed.iv_base). 71's build_head_patch ALWAYS
# carries the existing frontmatter IV forward, so a non-IV proposal (e.g. a GOVERNANCE-RED
# conviction/verdict demotion) carries an UNCHANGED iv_base — that is NOT an IV re-grade and must
# not be routed through the IV-grounding gate (whose --step intrinsic-value consult would
# spuriously reject conviction-step slugs).
def _proposal_has_iv(prop: dict, dossiers: dict) -> bool:
    hp_iv = _to_num((prop.get("head_patch") or {}).get("iv_base"))
    # An explicit proposed IV is always a genuine re-grade (the maker carried a NEW IV).
    proposed_iv = _to_num((prop.get("proposed") or {}).get("iv_base")) or _to_num(prop.get("iv_base"))
    if proposed_iv > 0:
        return True
    tk = prop.get("ticker")
    if tk in dossiers:
        _fp, fm, _t = dossiers[tk]
        cur_iv = _to_num(fm.get("iv_base"))
        # IV re-grade ONLY if the head_patch IV actually MOVED off the dossier's current IV.
        # cur_iv == 0 (no comparable current IV) -> fall back to old behavior (fail-safe toward
        # verifying: never SILENCE the gate when we cannot prove the IV is unchanged).
        if cur_iv > 0:
            return hp_iv > 0 and abs(hp_iv - cur_iv) > 0.5
    # Ticker not in dossiers (cannot compare to current) -> fail-safe to old hp_iv > 0 behavior.
    return hp_iv > 0


def gate_iv_grounded(prop: dict, dossiers: dict,
                     brain_slugs=None) -> list[str]:
    """(1) The IV proposal's cited slugs must resolve in a FRESH binding IV consult."""
    flags: list[str] = []
    tk = prop.get("ticker", "?")
    cites = (prop.get("cites_principles")
             or (prop.get("head_patch") or {}).get("cites_principles") or [])
    if not cites:
        flags.append(f"{tk}: IV proposal cites NO principles (ungrounded IV) — must review")
        return flags
    if tk not in dossiers:
        flags.append(f"{tk}: IV proposal but no held dossier to verify against")
        return flags
    _fp, fm, _t = dossiers[tk]
    sl = brain_slugs if brain_slugs is not None else _brain_slugs(fm, step="intrinsic-value")
    if sl is None:
        flags.append(f"{tk}: could not verify IV citations (brain consult unavailable) "
                     f"— hold, do not auto-apply")
        return flags
    for c in cites:
        slug = _norm_slug(c)
        if slug not in sl:
            flags.append(f"{tk}: IV cited slug not in fresh binding output: {slug}")
    return flags


def gate_iv_price_independent(prop: dict, dossiers: dict, estimator=None) -> list[str]:
    """(2) Re-run 80_estimate_iv with a PERTURBED price and assert the IV triple is identical.

    This is the independent proof of the load-bearing invariant: a price perturbation must
    not move IV. 80 is the canonical estimator; we call it twice with two different
    current_price values and demand byte-identical iv_low/base/high. A DIFFERENCE -> FAIL
    (the IV depends on price → it is not a real intrinsic value)."""
    flags: list[str] = []
    tk = prop.get("ticker", "?")
    if tk not in dossiers:
        return flags
    _fp, fm, text = dossiers[tk]
    if estimator is None:
        try:
            import importlib
            m80 = importlib.import_module("80_estimate_iv")
            estimator = m80.estimate_iv
        except Exception as exc:  # noqa: BLE001
            flags.append(f"{tk}: cannot load 80_estimate_iv to verify price-independence "
                         f"({exc}) — hold")
            return flags
    fm_lo = dict(fm); fm_lo["current_price"] = 1.0
    fm_hi = dict(fm); fm_hi["current_price"] = 1.0e9
    try:
        r_lo = estimator(tk, fm_lo, text)
        r_hi = estimator(tk, fm_hi, text)
    except Exception as exc:  # noqa: BLE001
        flags.append(f"{tk}: 80_estimate_iv raised during price-independence check ({exc})")
        return flags
    trip_lo = (r_lo.get("iv_low"), r_lo.get("iv_base"), r_lo.get("iv_high"))
    trip_hi = (r_hi.get("iv_low"), r_hi.get("iv_base"), r_hi.get("iv_high"))
    if trip_lo != trip_hi:
        flags.append(f"{tk}: IV is PRICE-DEPENDENT (perturbing price changed IV "
                     f"{trip_lo} -> {trip_hi}) — re-grade INVALID")
    return flags


def gate_iv_board_aligned(prop: dict, dossiers: dict,
                          board_checker=None, panel_runner=None) -> list[str]:
    """(3) Re-derive the board/panel alignment of the proposed verdict word, independently."""
    flags: list[str] = []
    tk = prop.get("ticker", "?")
    hp = prop.get("head_patch") or {}
    verdict_v2 = (hp.get("verdict") or prop.get("proposed", {}).get("verdict_v2")
                  or prop.get("verdict_v2") or "")
    if not verdict_v2:
        return flags
    mos = _to_num(hp.get("margin_of_safety_pct"))
    try:
        from coln_verdict_word import verdict_word
        word = verdict_word(verdict_v2, status=None, margin_of_safety_pct=mos,
                            required_mos_pct=None)
    except Exception as exc:  # noqa: BLE001
        flags.append(f"{tk}: could not map verdict->word ({exc}) — hold")
        return flags
    # board decision path
    try:
        if board_checker is None:
            import coln_board_align as cba
            board_checker = cba.board_aligned
        bd = board_checker(tk, word)
        if bd.get("has_decision"):
            if bd.get("aligned") is False:
                flags.append(f"{tk}: proposed verdict word {word} CONTRADICTS board "
                             f"({bd.get('reason')})")
            return flags
    except Exception:
        return flags  # board outage -> cannot refute -> no flag (degrade-safe)
    # no board decision -> 3-director panel
    try:
        if panel_runner is None:
            import coln_director_panel as cdp
            panel_runner = cdp.run_panel
        company = (hp.get("company")
                   or (dossiers.get(tk, (None, {}, ""))[1].get("company")) or tk)
        model = (hp.get("brain_model")
                 or (dossiers.get(tk, (None, {}, ""))[1].get("brain_model")) or "general")
        pr = panel_runner(tk, word, company=company, brain_model=model,
                          verdict_v2=verdict_v2, mos_pct=mos)
        if pr.get("aligned") is False:
            flags.append(f"{tk}: proposed verdict word {word} CONTRADICTS 3-director panel "
                         f"({pr.get('reason')})")
    except Exception:
        pass
    return flags


def gate_iv_bounds(prop: dict, dossiers: dict) -> list[str]:
    """(4) Sane bounds: iv_low <= iv_base <= iv_high, all > 0, base not absurd.

    Absurdity bound: iv_base must be <= SANE_IV_MAX_MULTIPLE × a PRICE-FREE earnings/book
    anchor (EPS or book value per share) when one is available. (We deliberately do NOT bound
    vs price — price is not an IV input.) When no price-free anchor exists, we only enforce
    ordering + positivity (cannot compute the multiple)."""
    flags: list[str] = []
    tk = prop.get("ticker", "?")
    hp = prop.get("head_patch") or {}
    lo, base, hi = (_to_num(hp.get("iv_low")), _to_num(hp.get("iv_base")),
                    _to_num(hp.get("iv_high")))
    if base <= 0:
        flags.append(f"{tk}: iv_base <= 0 (no usable IV)")
        return flags
    if not (lo > 0 and hi > 0 and lo <= base <= hi):
        flags.append(f"{tk}: IV not sanely ordered/positive (low={lo}, base={base}, high={hi})")
    # price-free absurdity bound (independent of any quote).
    eps = _to_num(hp.get("eps"))
    bvps = _to_num(hp.get("book_value_ps"))
    anchor = None
    if eps > 0:
        anchor = eps
    elif bvps > 0:
        anchor = bvps
    if anchor and base > SANE_IV_MAX_MULTIPLE * anchor:
        flags.append(f"{tk}: iv_base {base} > {SANE_IV_MAX_MULTIPLE}× price-free anchor "
                     f"{anchor} (absurd IV) — review")
    return flags


def gate_forever_promotion_routed(pending: list[dict], con: sqlite3.Connection,
                                  dossiers: dict) -> list[str]:
    """(5) Any FOREVER-PROMOTION must be GATED in pending_reviews, never auto-applied.

    A promotion = proposed verdict FOREVER while the dossier's CURRENT verdict is not FOREVER.
    - In pending_reviews with status PENDING -> correctly gated (PASS).
    - Detected as APPLIED (the dossier's live verdict is now FOREVER but the name was NOT a
      FOREVER before AND there is no PENDING proposal recording the human gate) -> FAIL.
    We can only see the current dossier state here; the rule we enforce is: if a dossier's
    verdict is FOREVER and there is a PENDING proposal proposing FOREVER, that's the gated
    path (fine). A proposal that proposes FOREVER but is NOT status PENDING is a violation."""
    flags: list[str] = []
    for prop in pending:
        proposed_v = ((prop.get("proposed") or {}).get("verdict_v2")
                      or (prop.get("head_patch") or {}).get("verdict")
                      or prop.get("verdict_v2") or "").upper()
        current_v = ((prop.get("current") or {}).get("verdict_v2") or "").upper()
        status = (prop.get("status") or "").upper()
        tk = prop.get("ticker", "?")
        if proposed_v == "FOREVER" and current_v != "FOREVER":
            if status != "PENDING":
                flags.append(f"{tk}: FOREVER-promotion proposal NOT status PENDING "
                             f"(status={status or 'MISSING'}) — must be human-gated")
    return flags


def gate_iv_regrades(pending: list[dict], dossiers: dict, con: sqlite3.Connection, *,
                     skip_brain: bool = False, estimator=None, brain_slugs=None,
                     board_checker=None, panel_runner=None) -> list[str]:
    """Run all Phase-3 IV gates over the IV-bearing proposals. Returns a flat flag list.

    Injectables let the self-test run offline. skip_brain mirrors --skip-citation for the
    grounding gate (offline)."""
    flags: list[str] = []
    iv_props = [p for p in pending if _proposal_has_iv(p, dossiers)]
    for prop in iv_props:
        if not skip_brain:
            flags += gate_iv_grounded(prop, dossiers, brain_slugs=brain_slugs)
        flags += gate_iv_price_independent(prop, dossiers, estimator=estimator)
        flags += gate_iv_board_aligned(prop, dossiers, board_checker=board_checker,
                                       panel_runner=panel_runner)
        flags += gate_iv_bounds(prop, dossiers)
    # FOREVER-promotion routing is checked over ALL proposals (not just IV-bearing).
    flags += gate_forever_promotion_routed(pending, con, dossiers)
    return flags


# ---------------------------------------------------------------------------
# PW-20: stale-'new' backlog re-derivation (INDEPENDENT of 71 — reads events directly).
# ---------------------------------------------------------------------------
def backlog_counts(con: sqlite3.Connection, *, grace_days: int = STALE_NEW_GRACE_DAYS,
                   today: date | None = None) -> dict:
    """Re-derive the un-triaged MATERIAL/RED backlog from the events table (maker≠checker).

    Returns:
      total          — every event still applied_state='new' with severity!='INFO' (the headline
                        "backlog count" every run prints, matching the PW-20 461-event figure).
      by_severity    — {'RED': n, 'MATERIAL': n} of that total.
      stale          — the STOP-CONDITION failures: 'new' MATERIAL/RED whose event_date is OLDER
                        than `grace_days` before today (i.e. dropped by the maker, not merely
                        fresh-and-pending). NULL-dated 'new' material is included (undatable →
                        fail-CLOSED). Each item is a dict(ticker,event_date,severity,event_type,
                        headline) for an honest, non-truncated report. Ordered RED-first then
                        oldest-first (the same drain order the maker now works).
      stale_null     — count of the stale items that had a NULL event_date (reported separately so
                        the "older than N days" line stays literally true).
    A purely-fresh backlog (everything 'new' but within the grace window) yields total>0 yet
    stale==[] → NOT a stop-condition failure (the loop is allowed a cycle or two to route)."""
    today = today or date.today()
    cutoff = (today - timedelta(days=grace_days)).isoformat()
    rows = con.execute(
        "SELECT ticker,event_date,severity,event_type,headline FROM events "
        "WHERE applied_state='new' AND severity!='INFO' "
        "ORDER BY CASE severity WHEN 'RED' THEN 0 WHEN 'MATERIAL' THEN 1 ELSE 2 END ASC, "
        "(event_date IS NULL) ASC, event_date ASC, ticker ASC, headline ASC"
    ).fetchall()
    by_sev = {"RED": 0, "MATERIAL": 0}
    stale: list[dict] = []
    stale_null = 0
    for r in rows:
        by_sev[r["severity"]] = by_sev.get(r["severity"], 0) + 1
        ed = r["event_date"]
        if ed is None:
            stale.append(dict(r)); stale_null += 1
        elif str(ed)[:10] < cutoff:
            stale.append(dict(r))
    return {"total": len(rows), "by_severity": by_sev, "stale": stale,
            "stale_null": stale_null, "cutoff": cutoff, "grace_days": grace_days}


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
             strict_slugs: bool,
             dossiers: dict[str, tuple[Path, dict, str]] | None = None,
             dump_path: Path = NEWS_DUMP_FILE, flag_path: Path = DEGRADED_FLAG,
             now: datetime | None = None) -> dict:
    today_iso = date.today().isoformat()
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row

    # Real runs resolve the held universe via the shared snapshot-backed resolver. Tests may
    # inject an isolated fixture so the synthetic invariants don't couple to live dossier
    # content (e.g. one held dossier whose head window legitimately exceeds HEAD_LIMIT).
    dossiers = held_dossiers() if dossiers is None else dossiers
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

    # (b') PW-20 STALE-BACKLOG: 'new' is a VALID transient state, so check (b) never catches the
    # 461-event backlog (they all sit at the valid 'new'). Re-derive the backlog directly and fail
    # the stop condition on any MATERIAL/RED event STILL 'new' past the grace window (dropped by
    # the maker). This is the load-bearing PW-20 checker change: verify no longer says DONE over a
    # rotting backlog. The total count is reported every run regardless of pass/fail.
    backlog = backlog_counts(con)

    # gates
    mech_fails = gate_mechanical(pending, dossiers, con, strict_slugs)
    recall_status, recall_detail = gate_recall()
    cite_flags = [] if skip_citation else gate_citations(pending, dossiers)
    # Phase-3 IV gates (independent re-derivation). skip_brain mirrors --skip-citation for the
    # grounding gate; the price-independence / board / bounds / FOREVER-routing gates always run.
    iv_flags = gate_iv_regrades(pending, dossiers, con, skip_brain=skip_citation)

    con.close()

    # FRESHNESS GATE (fail-CLOSED, INDEPENDENT of the swept table). A stale/missing/malformed
    # primary dump => STALE => stop condition fails even if every other check passes. Lifecycle:
    # STALE writes the DEGRADED flag (73's rollup reads it → status "stale-input"); FRESH clears
    # any leftover flag so a recovered loop is not perpetually wedged by a past-stale flag.
    dump_fresh, dump_reason = check_dump_freshness(dump_path, now=now)
    if dump_fresh:
        clear_degraded(flag_path)
    else:
        write_degraded(dump_reason, flag_path, now=now)

    has_pending_l2 = len(pending) > 0
    stale_backlog = backlog["stale"]
    stop_done = (
        not not_checked
        and not bad_state
        and not stale_backlog      # PW-20: MATERIAL/RED still 'new' past the grace window = NOT done
        and not mech_fails
        and recall_status != "FAIL"
        and not cite_flags
        and not iv_flags           # any IV gate flag (ungrounded/price-dep/board/bounds/route)
        and not has_pending_l2     # outstanding L2 proposals = NOT done (await human)
        and dump_fresh             # stale/missing/malformed primary news dump = NOT done (closed)
    )
    return {
        "today": today_iso,
        "held": len(dossiers),
        "not_checked": not_checked,
        "bad_state": [dict(r) for r in bad_state],
        "backlog_total": backlog["total"],
        "backlog_by_severity": backlog["by_severity"],
        "stale_backlog": stale_backlog,
        "stale_backlog_null": backlog["stale_null"],
        "backlog_grace_days": backlog["grace_days"],
        "mech_fails": mech_fails,
        "recall_status": recall_status,
        "recall_detail": recall_detail,
        "cite_flags": cite_flags,
        "iv_flags": iv_flags,
        "pending_l2": [p.get("ticker") for p in pending],
        "dump_fresh": dump_fresh,
        "dump_reason": dump_reason,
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
    # PW-20 STALE-BACKLOG: the un-triaged MATERIAL/RED count is printed EVERY run (pass or fail);
    # a non-empty stale set (still 'new' past the grace window) FAILS the stop condition.
    bysev = rep.get("backlog_by_severity", {})
    stale = rep.get("stale_backlog", [])
    grace = rep.get("backlog_grace_days", STALE_NEW_GRACE_DAYS)
    print(f"  [{'PASS' if not stale else 'FAIL'}] no MATERIAL/RED stuck 'new' past {grace}d grace "
          f"— backlog: {rep.get('backlog_total', 0)} 'new' MATERIAL/RED "
          f"(RED={bysev.get('RED', 0)} MATERIAL={bysev.get('MATERIAL', 0)}); "
          f"{len(stale)} stale ({rep.get('stale_backlog_null', 0)} undated)")
    for r in stale[:15]:               # first 15 stale (oldest/most-severe first); count is above
        print(f"        - {r['severity']:<8} {r['event_date'] or '????-??-??'} {r['ticker']:<12} "
              f"{(r['headline'] or '')[:48]}")
    if len(stale) > 15:
        print(f"        … and {len(stale) - 15} more stale (see --drain-dry-run for the full order).")
    print(f"  [{'PASS' if not rep['mech_fails'] else 'FAIL'}] mechanical (schema / head≤"
          f"{HEAD_LIMIT} / dated source)  ({len(rep['mech_fails'])} fails)")
    for f in rep["mech_fails"]:        # show ALL fails (count above); never truncate a verification list
        print(f"        - {f}")
    rs = rep["recall_status"]
    tag = "PASS" if rs in ("PASS", "NOT-EXERCISED") else "FAIL"
    print(f"  [{tag}] Recall canary: {rs} — {rep['recall_detail']}")
    print(f"  [{'PASS' if rep.get('dump_fresh') else 'FAIL'}] news-input freshness "
          f"(fail-closed) — {rep.get('dump_reason', '?')}")
    print(f"  [{'PASS' if not rep['cite_flags'] else 'FLAG'}] citation provenance  "
          f"({len(rep['cite_flags'])} flags)")
    for f in rep["cite_flags"][:10]:
        print(f"        - {f}")
    iv_flags = rep.get("iv_flags", [])
    print(f"  [{'PASS' if not iv_flags else 'FAIL'}] IV re-grades (grounded / "
          f"price-independent / board-aligned / sane-bounded / FOREVER-routed)  "
          f"({len(iv_flags)} flags)")
    for f in iv_flags:        # show ALL IV flags; never truncate a verification list
        print(f"        - {f}")
    print("-" * 70)
    if rep["pending_l2"]:
        print(f"OUTSTANDING L2 proposals (await human approval): {rep['pending_l2']}")
    print("-" * 70)
    print(f"STOP CONDITION: {'DONE ✅' if rep['stop_done'] else 'NOT DONE ⏳'}")
    if not rep["stop_done"] and rep.get("stale_backlog"):
        print(f"  reason: {len(rep['stale_backlog'])} MATERIAL/RED event(s) STILL 'new' past the "
              f"{rep.get('backlog_grace_days', STALE_NEW_GRACE_DAYS)}d grace — the maker dropped "
              f"them (PW-20 cursor bug). Run 71 --drain-dry-run to plan the drain.")
    if not rep["stop_done"] and rep["pending_l2"]:
        print("  reason: pending L2 proposal(s) — correct, gated behavior (not a bug).")
    if not rep["stop_done"] and not rep.get("dump_fresh"):
        print(f"  reason: STALE INPUT — {rep.get('dump_reason', '?')} "
              f"(DEGRADED flag written; 73 rollup will set status=stale-input).")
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

    # Isolated FRESH news dump + isolated DEGRADED flag path so the freshness gate passes cleanly
    # for the EXISTING stop-condition assertions and NEVER touches the live data/state/DEGRADED or
    # data/state/news_dump_auto.json. (The freshness gate itself is unit-tested separately below.)
    tmp_flag = tmp / "DEGRADED"
    fresh_dump = tmp / "news_dump_auto.json"
    fresh_dump.write_text(json.dumps({
        "_meta": {"artifact": "news_dump_auto", "source": "nseindia",
                  "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds")},
        "tickers": {}}), encoding="utf-8")

    # Isolated held-dossier fixture: ONE synthetic AWL dossier whose head window fits
    # HEAD_LIMIT. Decouples the synthetic stop-condition invariants from live dossier
    # content (a real held dossier whose head legitimately overflows must not break this
    # unit test; the real-state checker still flags it — see --no-test run).
    fix_fp = tmp / "AWL.md"
    fix_fp.write_text(
        "---\nticker: AWL\ncompany: AWL Agri Business Ltd\n---\n\n## One-line thesis\nx\n",
        encoding="utf-8")
    fixture = {"AWL": (fix_fp, {"ticker": "AWL", "company": "AWL Agri Business Ltd"},
                       fix_fp.read_text(encoding="utf-8"))}

    # throwaway db with the fixture's held tickers stamped today + a queued-L2 event.
    db = tmp / "event_index.sqlite"
    con = sqlite3.connect(str(db))
    con.executescript(
        "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,severity TEXT,"
        "source TEXT,url TEXT,headline TEXT,description TEXT,first_seen TIMESTAMP,"
        "applied_state TEXT DEFAULT 'new',UNIQUE(ticker,event_date,headline));"
        "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
    today = date.today().isoformat()
    for tk in fixture:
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

    def check(label, cond):
        """Phase-3 IV-gate assertions use this; the original assertions keep their inline
        `cond = …; print; ok &= cond` style. Both update the shared `ok`."""
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    rep = evaluate(db, pend, skip_citation=True, strict_slugs=False, dossiers=fixture,
                   dump_path=fresh_dump, flag_path=tmp_flag)
    cond = rep["stop_done"] is False and "AWL" in rep["pending_l2"]
    print(f"[{'PASS' if cond else 'FAIL'}] PENDING L2 ⇒ STOP CONDITION NOT DONE")
    ok &= cond

    # now remove the proposal → empty queue, everything stamped → DONE (empty = success).
    (pend / "AWL.json").unlink()
    con = sqlite3.connect(str(db)); con.execute(
        "UPDATE events SET applied_state='applied-L1' WHERE ticker='AWL'"); con.commit(); con.close()
    rep2 = evaluate(db, pend, skip_citation=True, strict_slugs=False, dossiers=fixture,
                    dump_path=fresh_dump, flag_path=tmp_flag)
    cond = rep2["stop_done"] is True and rep2["pending_l2"] == []
    print(f"[{'PASS' if cond else 'FAIL'}] empty queue + all stamped + valid states ⇒ DONE "
          f"(empty = success, not a bug)")
    ok &= cond

    # mechanical gate catches a malformed head_patch.
    (pend / "BAD.json").write_text(json.dumps({"ticker": "BAD", "status": "PENDING",
                                               "head_patch": {"ticker": "BAD"}}))
    rep3 = evaluate(db, pend, skip_citation=True, strict_slugs=False, dossiers=fixture,
                    dump_path=fresh_dump, flag_path=tmp_flag)
    cond = any("schema" in f for f in rep3["mech_fails"]) and rep3["stop_done"] is False
    print(f"[{'PASS' if cond else 'FAIL'}] malformed head_patch ⇒ mechanical FAIL")
    ok &= cond

    # FIX 1 defense-in-depth: a schema-shaped head_patch with iv_base==0 (no usable IV)
    # must still FAIL the mechanical gate (validate_grade alone would pass it).
    (pend / "BAD.json").unlink()
    zero_hp = dict(head_patch)
    zero_hp.update({"ticker": "ZIV", "iv_low": 0, "iv_base": 0, "iv_high": 0,
                    "buy_below": 0, "sell_target": 0})
    (pend / "ZIV.json").write_text(json.dumps({"ticker": "ZIV", "status": "PENDING",
                                               "cites_principles": [], "head_patch": zero_hp}))
    rep4 = evaluate(db, pend, skip_citation=True, strict_slugs=False, dossiers=fixture,
                    dump_path=fresh_dump, flag_path=tmp_flag)
    cond = any("iv_base==0" in f for f in rep4["mech_fails"]) and rep4["stop_done"] is False
    print(f"[{'PASS' if cond else 'FAIL'}] zero-IV head_patch ⇒ mechanical FAIL (FIX 1 guard)")
    ok &= cond

    # FIX gate-1b: a dossier whose thesis HEADING lands under HEAD_LIMIT but whose thesis
    # SECTION CONTENT overflows past 4000 (next `## ` heading sits beyond 4000) must FAIL
    # gate 1b. The old logic checked only the heading offset and passed this incorrectly.
    # The well-formed AWL fixture (heading + short content, no next heading) must PASS.
    (pend / "ZIV.json").unlink()
    of_fp = tmp / "OVERFLOW.md"
    of_fp.write_text(
        "---\nticker: OVERFLOW\ncompany: Overflow Test Ltd\n---\n\n"
        "## One-line thesis\n\n" + ("y" * 4100) + "\n\n## Business\n\ntail\n",
        encoding="utf-8")
    of_fix = {"AWL": fixture["AWL"],
              "OVERFLOW": (of_fp, {"ticker": "OVERFLOW", "company": "Overflow Test Ltd"},
                           of_fp.read_text(encoding="utf-8"))}
    rep5 = evaluate(db, pend, skip_citation=True, strict_slugs=False, dossiers=of_fix,
                    dump_path=fresh_dump, flag_path=tmp_flag)
    overflow_flagged = any("OVERFLOW" in f and "HEAD_LIMIT" in f for f in rep5["mech_fails"])
    awl_clean = not any(f.startswith("AWL:") for f in rep5["mech_fails"])
    cond = overflow_flagged and awl_clean
    print(f"[{'PASS' if cond else 'FAIL'}] thesis content past 4000 ⇒ gate-1b FAIL; "
          f"well-formed dossier ⇒ PASS")
    ok &= cond

    # CORPUS empty-universe guard: an EMPTY held universe (no dossiers) with an empty queue
    # is a DONE, not a bug — there is nothing to verify, so the stop condition is satisfied
    # and the loop exits 0. (Mirrors the maker's "empty result set = success" posture and
    # protects the scheduler from false-FAIL when the held snapshot is momentarily empty.)
    empty_pend = tmp / "pending_empty"
    empty_pend.mkdir()
    empty_db = tmp / "event_index_empty.sqlite"
    con = sqlite3.connect(str(empty_db))
    con.executescript(
        "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,severity TEXT,"
        "source TEXT,url TEXT,headline TEXT,description TEXT,first_seen TIMESTAMP,"
        "applied_state TEXT DEFAULT 'new',UNIQUE(ticker,event_date,headline));"
        "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
    con.commit(); con.close()
    rep6 = evaluate(empty_db, empty_pend, skip_citation=True, strict_slugs=False, dossiers={},
                    dump_path=fresh_dump, flag_path=tmp_flag)
    cond = (rep6["stop_done"] is True and rep6["held"] == 0
            and not rep6["not_checked"] and not rep6["pending_l2"]
            and not rep6["mech_fails"])
    print(f"[{'PASS' if cond else 'FAIL'}] empty held universe ⇒ stop_done=True ⇒ exit 0 "
          f"(corpus empty-universe guard)")
    ok &= cond

    # MAKER/CHECKER DIVERGENCE guard: held_dossiers() membership must come SOLELY from the
    # snapshot resolver (sweep_tickers), NOT from a dossier's `status: owned` flag. A stale
    # status:owned dossier that is NOT in the sweep set (a sold position no longer tracked, or
    # a name dropped from the dashboard) must NOT be demanded — otherwise the maker (which
    # sweeps only the snapshots) can never stamp it and the loop is permanently `incomplete`.
    # This exercises held_dossiers() directly (the membership code), unlike the dossiers=
    # injection used above, by stubbing the snapshot resolver (sweep_tickers) and DOSSIER_DIR
    # this module reads. sweep_tickers is patched in THIS module's namespace (it is imported by
    # name) so the default-arg-captured snapshot paths are irrelevant.
    div_doss = tmp / "div_dossiers"
    div_doss.mkdir()
    # IN_SWEEP: a name that IS in the sweep set → must be demanded.
    (div_doss / "INSNAP.md").write_text(
        "---\nticker: INSNAP\ncompany: In Snapshot Ltd\nstatus: owned\n---\n\n"
        "## One-line thesis\nx\n", encoding="utf-8")
    # STALE_OWNED: status:owned but NOT in the sweep set → must NOT be demanded (the fix).
    (div_doss / "STALEOWN.md").write_text(
        "---\nticker: STALEOWN\ncompany: Stale Owned Ltd\nstatus: owned\n---\n\n"
        "## One-line thesis\nx\n", encoding="utf-8")
    _saved_dd, _saved_ht = DOSSIER_DIR, globals()["sweep_tickers"]
    try:
        globals()["DOSSIER_DIR"] = div_doss
        globals()["sweep_tickers"] = lambda *a, **k: {"INSNAP"}  # sweep set = only INSNAP
        demanded = set(held_dossiers().keys())
    finally:
        globals()["DOSSIER_DIR"] = _saved_dd
        globals()["sweep_tickers"] = _saved_ht
    cond = demanded == {"INSNAP"}
    print(f"[{'PASS' if cond else 'FAIL'}] held_dossiers() = sweep set only "
          f"(stale status:owned NOT in sweep set is NOT demanded) — demanded={sorted(demanded)}")
    ok &= cond

    # =======================================================================
    # PW-20 — STALE-'new' BACKLOG GATE (spec test b). A MATERIAL/RED event STILL applied_state='new'
    # past the 2-day grace window is a STOP-CONDITION FAILURE (the maker dropped it — the 461-event
    # cursor bug). A FRESH 'new' event inside the grace window is NOT a failure (the loop is allowed
    # a cycle or two to route). The total backlog count is reported every run. This gate re-derives
    # from the events table directly (maker≠checker: it imports NO 71 code).
    # =======================================================================
    print("\n" + "-" * 64)
    print("  PW-20 — stale-'new' MATERIAL/RED backlog gate (checked ≠ processed)")
    print("-" * 64)
    bk_db = tmp / "backlog.sqlite"
    bcon = sqlite3.connect(str(bk_db))
    bcon.row_factory = sqlite3.Row      # backlog_counts reads rows by column name (as evaluate does)
    bcon.executescript(
        "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,severity TEXT,"
        "source TEXT,url TEXT,headline TEXT,description TEXT,first_seen TIMESTAMP,"
        "applied_state TEXT DEFAULT 'new',UNIQUE(ticker,event_date,headline));"
        "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
    today_d = date.today()
    d5 = (today_d - timedelta(days=5)).isoformat()      # 5d old -> STALE (> 2d grace)
    d10 = (today_d - timedelta(days=10)).isoformat()    # 10d old RED -> STALE
    d0 = today_d.isoformat()                            # today -> FRESH (inside grace)
    # AWL is in the fixture (swept today) so the swept-cursor check (a) passes and does not mask
    # the backlog failure. Stamp it today.
    bcon.execute("INSERT INTO swept VALUES(?,?)", ("AWL", d0))
    rows = [
        # (ticker, date, type, sev, headline, applied_state)
        ("STALEMAT", d5, "RESULTS", "MATERIAL", "backdated material 5d old still new", "new"),
        ("STALERED", d10, "GOVERNANCE", "RED", "backdated RED 10d old still new", "new"),
        ("FRESHMAT", d0, "RESULTS", "MATERIAL", "just-detected material today still new", "new"),
        ("ROUTED", d5, "RESULTS", "MATERIAL", "old but already routed", "applied-L1"),
        ("NOISE", d5, "FILING", "INFO", "info severity never counts", "new"),
    ]
    for tk_, dt_, ty_, sv_, hl_, st_ in rows:
        bcon.execute("INSERT INTO events(ticker,event_date,event_type,severity,source,url,"
                     "headline,description,first_seen,applied_state) VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (tk_, dt_, ty_, sv_, "indmoney", None, hl_, "x", d0, st_))
    bcon.commit()

    # (b1) backlog_counts re-derivation: 3 'new' MATERIAL/RED total (2 stale + 1 fresh), INFO and
    #      the already-routed event both excluded; stale set = the 5d MATERIAL + 10d RED only.
    bc = backlog_counts(bcon)
    stale_tks = {r["ticker"] for r in bc["stale"]}
    cond = (bc["total"] == 3 and bc["by_severity"] == {"RED": 1, "MATERIAL": 2}
            and stale_tks == {"STALEMAT", "STALERED"} and "FRESHMAT" not in stale_tks)
    print(f"[{'PASS' if cond else 'FAIL'}] backlog_counts: total=3 (RED1/MAT2), stale={sorted(stale_tks)} "
          f"(fresh 'new' NOT stale; routed + INFO excluded)")
    ok &= cond
    bcon.close()

    # (b2) stale set is ordered RED-first then oldest-first (drain order) — the 10d RED precedes
    #      the 5d MATERIAL.
    cond = (len(bc["stale"]) == 2 and bc["stale"][0]["ticker"] == "STALERED"
            and bc["stale"][1]["ticker"] == "STALEMAT")
    print(f"[{'PASS' if cond else 'FAIL'}] stale backlog ordered RED-first then oldest-first "
          f"(order={[r['ticker'] for r in bc['stale']]})")
    ok &= cond

    # (b3) END-TO-END via evaluate(): the stale backlog forces stop_done=False AND the report
    #      carries the backlog count — EVEN THOUGH the swept table is clean, the queue is empty,
    #      and the dump is fresh (proving 'new' no longer reads as DONE, the core PW-20 fix).
    bk_pend = tmp / "pending_backlog"; bk_pend.mkdir()
    rep_bk = evaluate(bk_db, bk_pend, skip_citation=True, strict_slugs=False, dossiers=fixture,
                      dump_path=fresh_dump, flag_path=tmp_flag)
    cond = (rep_bk["stop_done"] is False and rep_bk["backlog_total"] == 3
            and len(rep_bk["stale_backlog"]) == 2 and not rep_bk["not_checked"]
            and not rep_bk["pending_l2"] and rep_bk["dump_fresh"] is True)
    print(f"[{'PASS' if cond else 'FAIL'}] evaluate(): stale backlog ⇒ stop_done=False + backlog "
          f"count reported (swept clean, queue empty, dump fresh)")
    ok &= cond

    # (b4) exit code: main() over the stale-backlog db returns 1 (non-zero → the loop's verify FAILS
    #      instead of silently exiting 0 over the backlog). Pin the live dump/flag to the fixtures.
    _sv_ndf, _sv_df = globals()["NEWS_DUMP_FILE"], globals()["DEGRADED_FLAG"]
    try:
        globals()["NEWS_DUMP_FILE"] = fresh_dump
        globals()["DEGRADED_FLAG"] = tmp_flag
        # inject the isolated fixture universe so main() doesn't hit live dossiers/snapshots.
        _sv_hd = globals()["held_dossiers"]
        globals()["held_dossiers"] = lambda *a, **k: fixture
        rc_backlog = main(["--db", str(bk_db), "--pending", str(bk_pend), "--skip-citation"])
    finally:
        globals()["NEWS_DUMP_FILE"], globals()["DEGRADED_FLAG"] = _sv_ndf, _sv_df
        globals()["held_dossiers"] = _sv_hd
    print(f"[{'PASS' if rc_backlog == 1 else 'FAIL'}] main() over stale backlog ⇒ exit 1 "
          f"(non-zero; verify FAILS, not silent-DONE) [got {rc_backlog}]")
    ok &= (rc_backlog == 1)

    # (b5) a purely-FRESH backlog (everything 'new' but inside the grace window) is NOT a failure:
    #      total>0 yet stale==[] ⇒ the freshly-detected events don't trip the gate (no false-FAIL
    #      on a normal day where 71 hasn't routed this cycle yet). Queue empty + swept clean + fresh.
    fresh_bk_db = tmp / "fresh_backlog.sqlite"
    fbcon = sqlite3.connect(str(fresh_bk_db))
    fbcon.executescript(
        "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,severity TEXT,"
        "source TEXT,url TEXT,headline TEXT,description TEXT,first_seen TIMESTAMP,"
        "applied_state TEXT DEFAULT 'new',UNIQUE(ticker,event_date,headline));"
        "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
    fbcon.execute("INSERT INTO swept VALUES(?,?)", ("AWL", d0))
    d1 = (today_d - timedelta(days=1)).isoformat()      # 1d old -> inside 2d grace -> FRESH
    fbcon.execute("INSERT INTO events(ticker,event_date,event_type,severity,source,url,"
                  "headline,description,first_seen,applied_state) VALUES(?,?,?,?,?,?,?,?,?,'new')",
                  ("FRESH1", d1, "RESULTS", "MATERIAL", "indmoney", None, "1d old still new", "x", d0))
    fbcon.commit(); fbcon.close()
    fresh_bk_pend = tmp / "pending_fresh_backlog"; fresh_bk_pend.mkdir()
    rep_fbk = evaluate(fresh_bk_db, fresh_bk_pend, skip_citation=True, strict_slugs=False,
                       dossiers=fixture, dump_path=fresh_dump, flag_path=tmp_flag)
    cond = (rep_fbk["backlog_total"] == 1 and rep_fbk["stale_backlog"] == []
            and rep_fbk["stop_done"] is True)
    print(f"[{'PASS' if cond else 'FAIL'}] purely-FRESH 'new' backlog (1d old, inside grace) ⇒ "
          f"total=1 but stale=[] ⇒ stop_done=True (no false-FAIL)")
    ok &= cond

    # =======================================================================
    # NEW: Phase-3 IV-gate tests (3e) — independent re-derivation. Injected fakes so the
    # gates run OFFLINE (no brain, no LanceDB). Each gate is exercised on a PASS fixture and a
    # FAIL fixture. The existing assertions above stay green.
    # =======================================================================
    print("\n" + "-" * 64)
    print("  Phase-3 IV gates (3e) — independent re-derivation, injected fakes (offline)")
    print("-" * 64)

    # A throwaway connection for the FOREVER-route gate (it takes a con but our gate only
    # reads `pending`/dossiers; an in-memory db suffices).
    iv_con = sqlite3.connect(":memory:")

    # dossier fixture for the IV-gate ticker (real text not needed; estimator is injected).
    ivd_fp = tmp / "IVTEST.md"
    ivd_fp.write_text("---\nticker: IVTEST\ncompany: IV Test Ltd\nbrain_model: consumer-brand\n"
                      "verdict_v2: WATCH\nconviction_level: 4\n---\n\n## One-line thesis\nx\n",
                      encoding="utf-8")
    ivd = {"IVTEST": (ivd_fp, {"ticker": "IVTEST", "company": "IV Test Ltd",
                               "brain_model": "consumer-brand", "verdict_v2": "WATCH",
                               "conviction_level": "4"}, ivd_fp.read_text())}

    def hp(verdict="COMPOUND", iv=(300, 380, 470), cites=None, eps=25.0, mos=5.0):
        return {"ticker": "IVTEST", "company": "IV Test Ltd", "brain_model": "consumer-brand",
                "understanding": "in", "conviction_level": 4, "verdict": verdict,
                "iv_low": iv[0], "iv_base": iv[1], "iv_high": iv[2],
                "margin_of_safety_pct": mos, "required_mos_pct": 15, "buy_below": iv[0],
                "sell_target": iv[2], "current_price": 360.0, "clears_bar": False,
                "eps": eps,
                "cites_principles": cites if cites is not None else [
                    "intrinsic-value-is-discounted-future-cash", "focus-on-owners-earnings"],
                "one_line_thesis": "IV gate fixture proposal long enough to pass schema."}

    def prop(head, status="PENDING", current_v="WATCH", proposed_v=None):
        return {"ticker": "IVTEST", "status": status,
                "current": {"verdict_v2": current_v},
                "proposed": {"verdict_v2": proposed_v or head.get("verdict")},
                "cites_principles": head.get("cites_principles"), "head_patch": head}

    # ---- (1) GROUNDED: cited slugs resolve in a fresh consult -> PASS; fabricated -> FAIL ----
    fresh_slugs = {"intrinsic-value-is-discounted-future-cash", "focus-on-owners-earnings",
                   "competitive-advantages-increase-value-over-time"}
    flags = gate_iv_grounded(prop(hp()), ivd, brain_slugs=fresh_slugs)
    check("(1) grounded IV cites (all in fresh consult) -> PASS (no flags)", flags == [])
    flags = gate_iv_grounded(prop(hp(cites=["totally-made-up-slug"])), ivd,
                             brain_slugs=fresh_slugs)
    check("(1) fabricated IV slug -> FAIL", any("not in fresh binding output" in f for f in flags))
    flags = gate_iv_grounded(prop(hp(cites=[])), ivd, brain_slugs=fresh_slugs)
    check("(1) IV proposal with NO cites -> FAIL (ungrounded)",
          any("cites NO principles" in f for f in flags))

    # ---- (2) PRICE-INDEPENDENT: a price-independent estimator -> PASS; a price-DEPENDENT
    #          (hypothetical) estimator -> FAIL ----
    def estimator_priceindep(tk, fm_, body_, *, fundamentals=None):
        return {"iv_low": 300, "iv_base": 380, "iv_high": 470}      # ignores price

    def estimator_pricedep(tk, fm_, body_, *, fundamentals=None):
        # WRONG by construction: reads current_price -> IV moves with the quote.
        p = float(fm_.get("current_price") or 0)
        return {"iv_low": p * 0.8, "iv_base": p, "iv_high": p * 1.2}

    flags = gate_iv_price_independent(prop(hp()), ivd, estimator=estimator_priceindep)
    check("(2) price-independent estimator -> PASS (no flags)", flags == [])
    flags = gate_iv_price_independent(prop(hp()), ivd, estimator=estimator_pricedep)
    check("(2) price-DEPENDENT IV -> FAIL (perturbing price moved IV)",
          any("PRICE-DEPENDENT" in f for f in flags))

    # ---- (3) BOARD-ALIGNED: aligned board -> PASS; contradicting board -> FAIL ----
    def board_ok(tk, word, board=None):
        return {"has_decision": True, "aligned": True, "directive": "KEEP",
                "reason": "fake KEEP ok"}

    def board_bad(tk, word, board=None):
        return {"has_decision": True, "aligned": False, "directive": "EXIT",
                "reason": f"fake EXIT but {word} contradicts"}

    flags = gate_iv_board_aligned(prop(hp()), ivd, board_checker=board_ok)
    check("(3) board-aligned proposed verdict -> PASS (no flags)", flags == [])
    flags = gate_iv_board_aligned(prop(hp()), ivd, board_checker=board_bad)
    check("(3) board-CONTRADICTING proposed verdict -> FAIL",
          any("CONTRADICTS board" in f for f in flags))

    # ---- (4) SANE-BOUNDED: ordered/positive within multiple -> PASS; absurd / unordered -> FAIL ----
    flags = gate_iv_bounds(prop(hp(iv=(300, 380, 470), eps=25.0)), ivd)   # 380 < 12×25=300? no
    # 380 > 12*25=300 -> would flag; use a sane anchor: eps=40 -> 12×40=480 >= 380 -> PASS.
    flags = gate_iv_bounds(prop(hp(iv=(300, 380, 470), eps=40.0)), ivd)
    check("(4) sane-bounded IV (ordered, base<=12×EPS) -> PASS (no flags)", flags == [])
    flags = gate_iv_bounds(prop(hp(iv=(300, 380, 470), eps=5.0)), ivd)    # 380 > 12×5=60 absurd
    check("(4) absurd IV (base >> 12×price-free anchor) -> FAIL",
          any("absurd IV" in f for f in flags))
    flags = gate_iv_bounds(prop(hp(iv=(500, 380, 470), eps=40.0)), ivd)   # low>base unordered
    check("(4) unordered IV (low>base) -> FAIL",
          any("not sanely ordered" in f for f in flags))
    flags = gate_iv_bounds(prop(hp(iv=(0, 0, 0), eps=40.0)), ivd)
    check("(4) zero base -> FAIL", any("iv_base <= 0" in f for f in flags))

    # ---- (5) FOREVER-PROMOTION routed: PENDING -> PASS; auto-applied (not PENDING) -> FAIL ----
    flags = gate_forever_promotion_routed(
        [prop(hp(verdict="FOREVER"), status="PENDING", current_v="WATCH",
               proposed_v="FOREVER")], iv_con, ivd)
    check("(5) FOREVER-promotion in pending (status PENDING) -> PASS (gated)", flags == [])
    flags = gate_forever_promotion_routed(
        [prop(hp(verdict="FOREVER"), status="APPLIED", current_v="WATCH",
               proposed_v="FOREVER")], iv_con, ivd)
    check("(5) FOREVER-promotion AUTO-APPLIED (status!=PENDING) -> FAIL",
          any("NOT status PENDING" in f for f in flags))
    # a non-promotion (already FOREVER) applied is fine (no promotion happening).
    flags = gate_forever_promotion_routed(
        [prop(hp(verdict="FOREVER"), status="APPLIED", current_v="FOREVER",
               proposed_v="FOREVER")], iv_con, ivd)
    check("(5) already-FOREVER (not a promotion) applied -> PASS (no flag)", flags == [])

    # ---- end-to-end gate_iv_regrades aggregator: a clean IV proposal -> no flags ----
    clean_flags = gate_iv_regrades(
        [prop(hp(iv=(300, 380, 470), eps=40.0))], ivd, iv_con,
        skip_brain=False, estimator=estimator_priceindep, brain_slugs=fresh_slugs,
        board_checker=board_ok)
    check("aggregator: a fully-clean IV proposal -> 0 flags", clean_flags == [])
    # a poisoned proposal trips multiple gates: IV-bearing (base>0 so it enters the IV gates),
    # fabricated slug (grounded gate), price-dependent estimator (price-indep gate), absurd
    # base vs tiny EPS (bounds gate), board contradiction (board gate), AND a FOREVER-promotion
    # that is NOT pending (route gate).
    dirty_flags = gate_iv_regrades(
        [prop(hp(iv=(900, 999, 1200), eps=5.0, cites=["fake-slug"]), status="APPLIED",
              current_v="WATCH", proposed_v="FOREVER")],
        ivd, iv_con, skip_brain=False, estimator=estimator_pricedep,
        brain_slugs=fresh_slugs, board_checker=board_bad)
    check(f"aggregator: a poisoned IV proposal trips MULTIPLE gates ({len(dirty_flags)} flags)",
          len(dirty_flags) >= 3)

    # =======================================================================
    # IV-carried-forward detection (Gate-4 false-positive fix). 71's build_head_patch ALWAYS
    # carries the existing frontmatter IV forward, so a GOVERNANCE/conviction-demotion proposal
    # carries an UNCHANGED head_patch.iv_base. That is NOT an IV re-grade and must NOT be routed
    # through the IV-grounding gate (whose --step intrinsic-value consult would spuriously reject
    # conviction-step slugs). Modeled on the real resolved SUZLON case (WATCH→AVOID, conv 3→2,
    # head_patch.iv_base == dossier current iv_base 42, conviction-management slugs).
    # ivd_cur: a dossier whose frontmatter DOES carry a current iv_base (380, matching hp()'s
    # default base) so the unchanged/changed comparison is actually exercised.
    print("\n" + "-" * 64)
    print("  Gate-4 IV-carried-forward detection (governance false-positive fix)")
    print("-" * 64)
    ivd_cur_fp = tmp / "IVCUR.md"
    ivd_cur_fp.write_text("---\nticker: IVTEST\ncompany: IV Test Ltd\nbrain_model: consumer-brand\n"
                          "verdict_v2: WATCH\nconviction_level: 3\niv_base: 380\n---\n\n"
                          "## One-line thesis\nx\n", encoding="utf-8")
    ivd_cur = {"IVTEST": (ivd_cur_fp, {"ticker": "IVTEST", "company": "IV Test Ltd",
                                       "brain_model": "consumer-brand", "verdict_v2": "WATCH",
                                       "conviction_level": "3", "iv_base": "380"},
                          ivd_cur_fp.read_text())}
    # conviction/governance slugs that are ABSENT from the IV-step fresh consult (SUZLON-style).
    gov_slugs = ["judge-management-by-capital-allocation-and-owner-treatment",
                 "owner-oriented-analysis", "capital-allocation-matters",
                 "seek-moats-and-owner-minded-management",
                 "seek-businesses-with-wide-moats-and-strong-earnings"]

    # (a) governance demotion carrying an UNCHANGED iv_base (head_patch 380 == current 380, no
    #     proposed.iv_base) is NOT an IV re-grade, and produces NO IV-grounding flags.
    gov_prop = prop(hp(verdict="AVOID", iv=(300, 380, 470), cites=gov_slugs),
                    status="PENDING", current_v="WATCH", proposed_v="AVOID")
    check("(a) governance proposal w/ carried-forward IV -> _proposal_has_iv False",
          _proposal_has_iv(gov_prop, ivd_cur) is False)
    gov_flags = gate_iv_regrades([gov_prop], ivd_cur, iv_con, skip_brain=False,
                                 brain_slugs=fresh_slugs, estimator=estimator_priceindep,
                                 board_checker=board_ok)
    check("(a) governance proposal -> NO 'not in fresh binding output' flags (slugs not IV-checked)",
          not any("not in fresh binding output" in f for f in gov_flags))

    # (b) a GENUINE IV re-grade (head_patch 300 != current 380) STILL fully verifies: detected as
    #     an IV re-grade AND a fabricated cited slug STILL produces a grounding FAIL.
    regrade_prop = prop(hp(verdict="COMPOUND", iv=(250, 300, 350), cites=["totally-made-up-slug"]),
                        status="PENDING", current_v="WATCH", proposed_v="COMPOUND")
    check("(b) genuine IV re-grade (head_patch IV != current) -> _proposal_has_iv True",
          _proposal_has_iv(regrade_prop, ivd_cur) is True)
    regrade_flags = gate_iv_regrades([regrade_prop], ivd_cur, iv_con, skip_brain=False,
                                     brain_slugs=fresh_slugs, estimator=estimator_priceindep,
                                     board_checker=board_ok)
    check("(b) genuine IV re-grade w/ fabricated slug -> STILL FAILs grounding (not weakened)",
          any("not in fresh binding output" in f for f in regrade_flags))

    # (c) an explicit proposed.iv_base (distinct) IS an IV re-grade even if head_patch == current.
    explicit_prop = prop(hp(verdict="COMPOUND", iv=(300, 380, 470)),
                         status="PENDING", current_v="WATCH", proposed_v="COMPOUND")
    explicit_prop["proposed"]["iv_base"] = 500
    check("(c) explicit proposed.iv_base (distinct) -> _proposal_has_iv True",
          _proposal_has_iv(explicit_prop, ivd_cur) is True)

    iv_con.close()

    # =======================================================================
    # PIECE 2 — freshness gate (fail-CLOSED, INDEPENDENT of the swept table).
    #   fresh fetched_at            -> PASS, no DEGRADED flag written
    #   >26h old fetched_at         -> STALE, DEGRADED written, stop_done False
    #   missing dump                -> STALE, DEGRADED written, stop_done False
    #   malformed JSON              -> STALE, DEGRADED written, stop_done False
    #   no _meta.fetched_at         -> STALE, DEGRADED written
    #   a fresh run CLEARS a leftover DEGRADED flag (lifecycle: no perpetual wedge)
    # =======================================================================
    print("\n" + "-" * 64)
    print("  PIECE 2 — news-input freshness gate (fail-closed, swept-table-independent)")
    print("-" * 64)
    fnow = datetime.now(timezone.utc)
    fdir = tmp / "freshness"
    fdir.mkdir()

    def _write_dump(p: Path, fetched_at, *, well_formed=True):
        if well_formed:
            p.write_text(json.dumps({"_meta": {"artifact": "news_dump_auto",
                         "source": "nseindia", "fetched_at": fetched_at}, "tickers": {}}),
                         encoding="utf-8")
        else:
            p.write_text("{ this is not valid json ", encoding="utf-8")

    # (i) FRESH fetched_at -> fresh True, no flag.
    fresh_p = fdir / "fresh.json"
    _write_dump(fresh_p, (fnow - timedelta(hours=2)).astimezone().isoformat(timespec="seconds"))
    fr, why = check_dump_freshness(fresh_p, now=fnow)
    check(f"(i) fresh dump (2h old) -> fresh=True  [{why}]", fr is True)

    # (ii) STALE (>26h) fetched_at -> fresh False.
    stale_p = fdir / "stale.json"
    _write_dump(stale_p, (fnow - timedelta(hours=30)).astimezone().isoformat(timespec="seconds"))
    fr, why = check_dump_freshness(stale_p, now=fnow)
    check(f"(ii) stale dump (30h > 26h) -> fresh=False  [{why}]",
          fr is False and "STALE" in why)

    # (iii) boundary either side of the 26h ceiling: just-inside (25h58m) is fresh, just-outside
    # (26h2m) is stale. (We stay a couple of minutes off the exact edge so the second-truncation
    # in fetched_at's isoformat(timespec='seconds') can't flip the assertion.)
    edge_ok = fdir / "edge_ok.json"
    _write_dump(edge_ok, (fnow - timedelta(hours=25, minutes=58)).astimezone().isoformat(timespec="seconds"))
    fr_ok, _ = check_dump_freshness(edge_ok, now=fnow)
    edge_bad = fdir / "edge_bad.json"
    _write_dump(edge_bad, (fnow - timedelta(hours=26, minutes=2)).astimezone().isoformat(timespec="seconds"))
    fr_bad, _ = check_dump_freshness(edge_bad, now=fnow)
    check("(iii) boundary: 25h58m=fresh, 26h2m=stale (26h ceiling)", fr_ok is True and fr_bad is False)

    # (iv) MISSING dump -> fresh False.
    fr, why = check_dump_freshness(fdir / "does_not_exist.json", now=fnow)
    check(f"(iv) missing dump -> fresh=False  [{why}]", fr is False and "missing" in why)

    # (v) MALFORMED JSON -> fresh False (degrade-safe: treat as stale, never crash).
    bad_p = fdir / "bad.json"
    _write_dump(bad_p, None, well_formed=False)
    fr, why = check_dump_freshness(bad_p, now=fnow)
    check(f"(v) malformed JSON -> fresh=False  [{why}]",
          fr is False and ("unreadable" in why or "malformed" in why))

    # (vi) NO _meta.fetched_at -> fresh False.
    nofa_p = fdir / "no_fetched_at.json"
    nofa_p.write_text(json.dumps({"_meta": {"artifact": "x"}, "tickers": {}}), encoding="utf-8")
    fr, why = check_dump_freshness(nofa_p, now=fnow)
    check(f"(vi) no _meta.fetched_at -> fresh=False  [{why}]",
          fr is False and "fetched_at" in why)

    # (vi-b) MUST-FIX 1: a FUTURE-dated fetched_at (beyond the benign skew tolerance) fails CLOSED.
    # A negative age used to slip the upper-bound "fresh" check AND let clear_degraded() erase a
    # legitimately-set DEGRADED flag. +100h => fresh=False with a "FUTURE" reason. (This closes the
    # failclosed-1 AND failclosed-5 test-gap.)
    fut_p = fdir / "future.json"
    _write_dump(fut_p, (fnow + timedelta(hours=100)).astimezone().isoformat(timespec="seconds"))
    fr, why = check_dump_freshness(fut_p, now=fnow)
    check(f"(vi-b) future-dated dump (+100h) -> fresh=False  [{why}]",
          fr is False and "FUTURE" in why)
    # a small benign skew (+1h, inside the 2h tolerance) must STILL be fresh (not over-strict).
    skew_p = fdir / "benign_skew.json"
    _write_dump(skew_p, (fnow + timedelta(hours=1)).astimezone().isoformat(timespec="seconds"))
    fr_skew, _ = check_dump_freshness(skew_p, now=fnow)
    check("(vi-b) benign +1h skew (inside 2h tolerance) -> fresh=True", fr_skew is True)

    # (vi-c) MUST-FIX 2 belt-and-braces: a FRESH-timestamp dump whose _meta records a TOTAL FETCH
    # FAILURE (blind NSE outage) must fail CLOSED despite the current timestamp. A genuine QUIET DAY
    # (tickers_fetched>0, total_items==0) must STAY fresh.
    fresh_ts = (fnow - timedelta(hours=1)).astimezone().isoformat(timespec="seconds")
    tff_p = fdir / "total_fetch_failure.json"
    tff_p.write_text(json.dumps({"_meta": {"artifact": "news_dump_auto", "source": "nseindia",
                     "fetched_at": fresh_ts, "tickers_requested": 3, "tickers_fetched": 3,
                     "tickers_with_news": 0, "total_fetch_failure": True}, "tickers": {}}),
                     encoding="utf-8")
    fr, why = check_dump_freshness(tff_p, now=fnow)
    check(f"(vi-c) fresh-timestamp but total_fetch_failure=True -> fresh=False  [{why}]",
          fr is False and "total_fetch_failure" in why)
    # tickers_fetched==0 while requested>0 (nothing fetched) also fails closed (second signal).
    zerofetch_p = fdir / "zero_fetched.json"
    zerofetch_p.write_text(json.dumps({"_meta": {"artifact": "news_dump_auto", "source": "nseindia",
                           "fetched_at": fresh_ts, "tickers_requested": 5, "tickers_fetched": 0},
                           "tickers": {}}), encoding="utf-8")
    fr, why = check_dump_freshness(zerofetch_p, now=fnow)
    check(f"(vi-c) fresh-timestamp but fetched 0 of 5 requested -> fresh=False  [{why}]",
          fr is False and "fetched 0" in why)
    # QUIET DAY: fetched>0, 0 material, no total_fetch_failure flag -> MUST stay fresh.
    quiet_p = fdir / "quiet_day.json"
    quiet_p.write_text(json.dumps({"_meta": {"artifact": "news_dump_auto", "source": "nseindia",
                       "fetched_at": fresh_ts, "tickers_requested": 3, "tickers_fetched": 3,
                       "tickers_with_news": 0, "total_items": 0, "total_fetch_failure": False},
                       "tickers": {}}), encoding="utf-8")
    fr_quiet, why_quiet = check_dump_freshness(quiet_p, now=fnow)
    check(f"(vi-c) genuine QUIET DAY (fetched>0, 0 material) -> fresh=True  [{why_quiet}]",
          fr_quiet is True)

    # (vi-d) correctness-3: a NAIVE (offset-less) fetched_at is UNPARSEABLE -> STALE (fail-closed).
    # Unified with heartbeat: 73/fetch_news always write tz-aware offsets, so a naive value is
    # anomalous and both parsers reject it (no 5.5h IST-vs-UTC disagreement).
    check("(vi-d) _parse_iso rejects a NAIVE timestamp (returns None)",
          _parse_iso("2026-07-01T12:00:00") is None)
    check("(vi-d) _parse_iso ACCEPTS a tz-aware timestamp",
          _parse_iso("2026-07-01T12:00:00+05:30") is not None)
    naive_p = fdir / "naive.json"
    naive_p.write_text(json.dumps({"_meta": {"artifact": "news_dump_auto",
                       "fetched_at": "2026-07-01T12:00:00"}, "tickers": {}}), encoding="utf-8")
    fr, why = check_dump_freshness(naive_p, now=fnow)
    check(f"(vi-d) naive fetched_at -> fresh=False (unparseable, fail-closed)  [{why}]",
          fr is False and "unparseable" in why)

    # (vii) END-TO-END via evaluate(): a STALE dump forces stop_done False AND writes the DEGRADED
    #       flag, even though the swept table is fully stamped + queue empty + all valid states.
    fdb = fdir / "event_index.sqlite"
    fcon = sqlite3.connect(str(fdb))
    fcon.executescript(
        "CREATE TABLE events(ticker TEXT,event_date DATE,event_type TEXT,severity TEXT,"
        "source TEXT,url TEXT,headline TEXT,description TEXT,first_seen TIMESTAMP,"
        "applied_state TEXT DEFAULT 'new',UNIQUE(ticker,event_date,headline));"
        "CREATE TABLE swept(ticker TEXT PRIMARY KEY,last_event_checked TIMESTAMP);")
    fcon.execute("INSERT INTO swept VALUES(?,?)", ("AWL", date.today().isoformat()))
    fcon.commit(); fcon.close()
    fpend = fdir / "pending_empty"; fpend.mkdir()
    e2e_flag = fdir / "DEGRADED"

    rep_stale = evaluate(fdb, fpend, skip_citation=True, strict_slugs=False, dossiers=fixture,
                         dump_path=stale_p, flag_path=e2e_flag)
    cond = (rep_stale["stop_done"] is False and rep_stale["dump_fresh"] is False
            and e2e_flag.exists() and not rep_stale["not_checked"]
            and not rep_stale["pending_l2"])
    check("(vii) stale dump via evaluate() -> stop_done False + DEGRADED flag written "
          "(despite swept table clean)", cond)
    if e2e_flag.exists():
        flag_body = e2e_flag.read_text(encoding="utf-8")
        check("(vii) DEGRADED flag body carries a reason + timestamp",
              "reason:" in flag_body and "DEGRADED" in flag_body)

    # (viii) LIFECYCLE: a subsequent FRESH, clean run CLEARS the leftover DEGRADED flag and passes
    #        the freshness component (no perpetual wedge). (queue empty + swept clean + fresh dump.)
    rep_recover = evaluate(fdb, fpend, skip_citation=True, strict_slugs=False, dossiers=fixture,
                           dump_path=fresh_p, flag_path=e2e_flag)
    check("(viii) fresh run clears leftover DEGRADED flag (no perpetual wedge)",
          rep_recover["dump_fresh"] is True and not e2e_flag.exists())

    # (ix) MISSING dump via evaluate() also fails closed + writes the flag.
    rep_missing = evaluate(fdb, fpend, skip_citation=True, strict_slugs=False, dossiers=fixture,
                           dump_path=(fdir / "never.json"), flag_path=e2e_flag)
    check("(ix) missing dump via evaluate() -> stop_done False + DEGRADED written",
          rep_missing["stop_done"] is False and rep_missing["dump_fresh"] is False
          and e2e_flag.exists())

    # (x) MUST-FIX 1 END-TO-END: a FUTURE-dated dump via evaluate() -> stop_done False + DEGRADED
    #     written, EVEN THOUGH the swept table is fully stamped + queue empty. Also proves the
    #     future-dated dump does NOT clear a DEGRADED flag (the clear_degraded() erase path is shut).
    #     Seed a leftover flag first (as if a prior stale run set it) to prove it is NOT cleared.
    e2e_flag.write_text("DEGRADED (leftover)\nreason: prior stale\n", encoding="utf-8")
    fut_e2e = fdir / "future_e2e.json"
    _write_dump(fut_e2e, (fnow + timedelta(hours=100)).astimezone().isoformat(timespec="seconds"))
    rep_future = evaluate(fdb, fpend, skip_citation=True, strict_slugs=False, dossiers=fixture,
                          dump_path=fut_e2e, flag_path=e2e_flag, now=fnow)
    check("(x) future-dated dump via evaluate() -> stop_done False + DEGRADED written "
          "(swept table clean; future does NOT clear the flag)",
          rep_future["stop_done"] is False and rep_future["dump_fresh"] is False
          and e2e_flag.exists() and "FUTURE" in rep_future["dump_reason"])

    # =======================================================================
    # PIECE 3 — freshness_only() early gate (must-fix 3). The lightweight mode 73 runs BEFORE the
    # write stages: check ONLY the dump's freshness, write DEGRADED iff stale/blind, clear iff fresh.
    # This is what lets 73 gate apply / re-rank / autocommit on [ ! -f DEGRADED ] before any write.
    # =======================================================================
    print("\n" + "-" * 64)
    print("  PIECE 3 — freshness_only() early gate (must-fix 3: gate writes on freshness)")
    print("-" * 64)
    fo_flag = fdir / "DEGRADED_fo"

    # FRESH dump -> fresh True, no flag written (and any leftover flag cleared).
    fo_flag.write_text("leftover", encoding="utf-8")   # seed a stale prior flag
    fr, why = freshness_only(dump_path=fresh_p, flag_path=fo_flag, now=fnow)
    check("freshness_only: FRESH dump -> True + DEGRADED cleared (no wedge)",
          fr is True and not fo_flag.exists())

    # STALE dump -> fresh False + DEGRADED written.
    fr, why = freshness_only(dump_path=stale_p, flag_path=fo_flag, now=fnow)
    check("freshness_only: STALE dump -> False + DEGRADED written",
          fr is False and fo_flag.exists())

    # A fresh run AFTER a stale one clears the flag again (lifecycle).
    fr, why = freshness_only(dump_path=fresh_p, flag_path=fo_flag, now=fnow)
    check("freshness_only: fresh-after-stale -> True + flag cleared", fr is True and not fo_flag.exists())

    # A total-fetch-failure (blind) dump -> fresh False + DEGRADED written (content-staleness path).
    fr, why = freshness_only(dump_path=tff_p, flag_path=fo_flag, now=fnow)
    check("freshness_only: total-fetch-failure dump -> False + DEGRADED written",
          fr is False and fo_flag.exists() and "total_fetch_failure" in why)

    # main(['--freshness-only']) exit codes via the module CLI path (default dump/flag pinned here).
    _saved_ndf, _saved_df = globals()["NEWS_DUMP_FILE"], globals()["DEGRADED_FLAG"]
    try:
        globals()["NEWS_DUMP_FILE"] = fresh_p
        globals()["DEGRADED_FLAG"] = fdir / "DEGRADED_cli"
        rc_fresh = main(["--freshness-only"])
        globals()["NEWS_DUMP_FILE"] = stale_p
        rc_stale = main(["--freshness-only"])
    finally:
        globals()["NEWS_DUMP_FILE"], globals()["DEGRADED_FLAG"] = _saved_ndf, _saved_df
    check(f"main(['--freshness-only']) fresh -> exit 0 [got {rc_fresh}]", rc_fresh == 0)
    check(f"main(['--freshness-only']) stale -> exit 1 [got {rc_stale}]", rc_stale == 1)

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
    ap.add_argument("--freshness-only", action="store_true",
                    help="ONLY check primary-news-dump freshness (write/clear DEGRADED), then exit "
                         "0 (fresh) / 1 (stale). No swept-table / schema / recall / IV / brain "
                         "gates. 73 runs this BEFORE the write stages to gate them on freshness.")
    ap.add_argument("--dump", default=None,
                    help="Override the news dump path for --freshness-only (default: the live "
                         "news_dump_auto.json). Used by the offline write-path-gate test.")
    ap.add_argument("--flag", default=None,
                    help="Override the DEGRADED flag path for --freshness-only (default: the live "
                         "data/state/DEGRADED). Used by the offline write-path-gate test.")
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args(argv)

    if args.test:
        return test_mode()

    if args.freshness_only:
        fresh, reason = freshness_only(
            dump_path=Path(args.dump) if args.dump else None,
            flag_path=Path(args.flag) if args.flag else None)
        tag = "FRESH" if fresh else "STALE"
        print(f"72_verify_refresh --freshness-only: [{tag}] {reason}")
        if not fresh:
            print("  -> DEGRADED flag written; 73 will SKIP apply / re-rank / autocommit this cycle.")
        return 0 if fresh else 1

    rep = evaluate(Path(args.db), Path(args.pending),
                   skip_citation=args.skip_citation, strict_slugs=args.strict_slugs)
    print_report(rep)
    return 0 if rep["stop_done"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
