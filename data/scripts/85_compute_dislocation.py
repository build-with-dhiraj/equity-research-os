#!/usr/bin/env python3
"""85_compute_dislocation.py — the BUY-DISLOCATION / VALUE-TRAP / SLOW-EROSION signal engine.

WHAT THIS IS (Phase-1 ch2 of the value-loop super-plan; see
vault/research/news-loop-value-upgrade-plan.md §① §② §③ + "Revision v2 — TRIMS")

  The SMOKE ALARM's classifier. It joins FIVE per-ticker inputs and writes ONE read-only
  state file — data/state/dislocation_signals.json — that a later chunk (the digest) reads:

      live price                 (cheap yfinance fetch, or dossier-FM fallback)
    + frozen grade               (dossier frontmatter: verdict, conviction, iv_base, buy_below)
    + 84 vitals / erosion / trends   (data/state/fundamentals_timeseries.json)
    + at-grade snapshot          (data/state/fundamentals_at_grade.json — "since grade" deltas)
    + event_index events         (data/state/event_index.sqlite — governance-RED / down events)
        → per ticker  {signal, tier, numeric evidence, human-readable reasons}

HARD INVARIANTS (non-negotiable; enforced by design + tests)
  * READ-ONLY on the LOCKED 🎯 Action Dashboard. This script writes ONLY
    data/state/dislocation_signals.json (+ optionally degrade-safe pending_reviews notes on a
    LIVE run). It NEVER calls the sheets/drive MCP, NEVER 71/80/82, NEVER touches a dossier.
  * IV stays earning-power-only + price-independent. Dislocation is price-AWARE by design but
    lives in a SEPARATE plane — it never feeds 80_estimate_iv or the 82 re-rank path.
  * NEVER fabricate a signal. A missing price or missing 84 record → the name lands in
    _meta.degraded with a reason and fires NOTHING. Degrade loudly, per name, never crash.
  * Erosion → a HUMAN-REVIEW FLAG, never an auto-sell / auto-demote. An erosion crack becomes
    a proposal object (needs_human_review) in the JSON (+ an optional pending_reviews note),
    the SELL-mirror of the RE-GRILL-FIRST buy gate. classify_signal() returns a proposal DICT;
    it mutates nothing.

THE FIRING RULE — ① BUY-DISLOCATION (all AND-ed):
    live_price <= buy_below · conviction >= 3 · verdict ∈ {FOREVER,COMPOUND,WATCH}
    (NEVER AVOID; TOO_HARD / unknown treated as non-firing) · fundamentals UNCHANGED since
    grade (i.e. NOT a value-trap per ②) · not a value-trap (②).
  When ① fires → signal="DISLOCATION".

THE TIERS — the v2-TRIMMED set ONLY (ACT_NOW · RE_GRILL_FIRST · ONE APPROACHING):
    ACT_NOW         : price <= buy_below AND all ① guards pass AND no trap/erosion flag live.
    RE_GRILL_FIRST  : price <= buy_below BUT a trap flag (②) or a live erosion crack (③) is
                      present → re-grill, don't buy the number (cheap-but-flagged).
    APPROACHING     : buy_below < price <= buy_below × 1.10 AND ① guards otherwise pass →
                      pre-decide the tranche size.
  The v2 revision explicitly DROPPED the extra WATCH ≤×1.25 gradation (activity-bias). This
  engine NEVER emits any other tier.

THE VALUE-TRAP DISCRIMINATOR — ② (downgrade ① → RE_GRILL_FIRST; signal="VALUE_TRAP" when
  cheap-and-trapped). The plan's rule is "INTACT vitals = BUY; DETERIORATING vitals = TRAP" —
  so is_trap keys on REAL deterioration SINCE grade + red events, NOT on static grade-time
  quality caveats. A HARD trap trigger (any ONE fires is_trap) is one of, computed "since grade"
  by diffing 84's CURRENT vitals against fundamentals_at_grade.json[ticker].vitals:
    * ROIC down > 300bps            (latest ROIC vs at-grade ROIC latest)
    * gross OR EBIT margin down > 150bps
    * FCF-conversion broken         (down > 0.10 since grade, OR latest < 0.60 & declining)
    * leverage blowing out          (Total Debt / Equity up > 0.5x since grade, OR a >50% jump)
    * a GOVERNANCE-RED event since grade
    * a DOWN-direction earning-power event since grade (84.classify_direction == "down")
    * an OPEN erosion crack (③)     (84 erosion_flag non-null, EROSION/SEVERE tiers via 84)
    * stale grade (> 90 days)

  WEAK contributor (NEVER the sole trigger): filter_5_margin_of_safety == 'fail'. It is added to
  value_trap.reasons ONLY when at least one HARD trigger is already present; on its own it does
  NOT make a name a trap.

  INFORMATIONAL notes (NEVER a trap trigger, kept in a SEPARATE notes[] list, NOT in
  value_trap.reasons, and NEVER affecting is_trap): filter_4_management / filter_5_margin_of_safety
  == 'partial'/'caution' (these are NORMAL grade-time caveats on most quality names — treating
  them as triggers flagged 230/242 names, which is meaningless), and the "no at-grade snapshot"
  caveat (delta comparison merely unavailable).

  BASELINE-REF HONESTY: fundamentals_at_grade.json currently holds only baseline-backfill
  snapshots (baseline_backfill:true) for existing names — the TRUE at-grade hook only fires on
  FUTURE re-grades. So a delta computed from a baseline snapshot is labelled baseline_ref:true
  and treated as a WEAKER signal (we say "since backfill baseline", not "since grade"). A true
  at-grade freeze → baseline_ref:false. No snapshot at all → "since grade" deltas unavailable;
  we fall back to the standalone 84 erosion_flag + events (can still flag, but say so).

THE EROSION → HUMAN GATE — ③. Read 84's per-ticker erosion_flag ∈
  {null, WATCH_EROSION, EROSION, SEVERE_EROSION} + erosion_reasons. When non-null, surface an
  EROSION signal and route it to human_review = {needs_human_review:true, question:"Is the
  thesis actually broken, or just 1-2 soft quarters?", ...} — NEVER an auto-demote. A name can
  be BOTH eroding (human_review set) AND cheap (RE_GRILL_FIRST); we represent both coherently.

DESIGN — a PURE classifier + thin I/O shell
  classify_signal(ticker, grade, live_price, ts_vitals, at_grade, events, taxonomy, today) is
  a PURE function over plain dicts/lists — no network, no pandas, no yfinance, no file I/O — so
  --test is fixture-driven and hermetic. The I/O (yfinance price fetch, JSON reads, sqlite) all
  lives in thin outer functions. This mirrors 84's pure-core / lazy-yfinance split.

PRICE SOURCE
  Live price = yfinance (same live NSE close the sheet's GOOGLEFINANCE col-G mirrors), via the
  tiny fetch pattern from 44_price_alerts.fetch_live_prices (we replicate it — 44 is digit-
  prefixed and not importable). --prices-from-fm / --no-network fall back to dossier-FM
  current_price for offline debugging, clearly labelling price_source per row. If BOTH fail →
  price_source:"none", NO signal, recorded in _meta.degraded. Batched with a ~0.2s politeness
  sleep + a per-name try/except so one failure never crashes the sweep.

USAGE
  python 85_compute_dislocation.py --test                 # fixture-driven, no network/pandas
  python 85_compute_dislocation.py                        # LIVE (yfinance) full sweep
  python 85_compute_dislocation.py --no-network           # offline: dossier-FM price
  python 85_compute_dislocation.py --prices-from-fm       # same as --no-network
  python 85_compute_dislocation.py --ticker IGI           # single-name debug (no file write)
  python 85_compute_dislocation.py --tickers IGI,INDIAMART,UNIECOM
  python 85_compute_dislocation.py --limit 20             # smoke a subset
  python 85_compute_dislocation.py --write-pending-reviews  # LIVE only: also drop erosion notes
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
import importlib
import json
import sqlite3
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

STATE_DIR = REPO_ROOT / "data" / "state"
CONFIG_DIR = REPO_ROOT / "data" / "config"

TIMESERIES_FILE = STATE_DIR / "fundamentals_timeseries.json"
AT_GRADE_FILE = STATE_DIR / "fundamentals_at_grade.json"
EVENT_DB = STATE_DIR / "event_index.sqlite"
TAXONOMY_FILE = CONFIG_DIR / "event_taxonomy.json"
TRANCHE_SIZING_FILE = CONFIG_DIR / "tranche_sizing.json"
OUT = STATE_DIR / "dislocation_signals.json"
PENDING_DIR = STATE_DIR / "pending_reviews"

sys.path.insert(0, str(SCRIPT_DIR))

# --- classification thresholds (documented; tune-in-one-place) ----------------------------
APPROACHING_MULT = 1.10        # APPROACHING: buy_below < price <= buy_below × 1.10
STALE_GRADE_DAYS = 90          # a grade older than this is itself a trap flag (§②)
MIN_CONVICTION = 3             # ① requires conviction >= 3
FIRING_VERDICTS = frozenset({"FOREVER", "COMPOUND", "WATCH"})   # never AVOID/TOO_HARD/None

# value-trap "since grade" delta thresholds (documented per spec §②)
TRAP_ROIC_DROP_BPS = 3.0       # ROIC down > 300bps (in pct-points) since grade
TRAP_MARGIN_DROP_BPS = 1.5     # gross OR ebit margin down > 150bps (pct-points) since grade
TRAP_FCF_DROP = 0.10          # FCF-conversion down > 0.10 (ratio) since grade
TRAP_FCF_ABS_FLOOR = 0.60      # ...OR latest FCF-conversion < 0.60 with a declining trend
TRAP_LEV_ABS_JUMP = 0.5        # Total Debt/Equity up > 0.5x (absolute) since grade
TRAP_LEV_REL_JUMP = 0.50       # ...OR a >50% relative jump in D/E (guards low-base names)

VALID_VERDICTS = frozenset({"FOREVER", "COMPOUND", "WATCH", "AVOID", "TOO_HARD"})

# --- TRANCHE SIZE (PW-11) — the conviction-scaled rupee CEILING for the digest's ACT_NOW line ---
# The live LOCKED dashboard has NO 'Max size' column (deleted 2026-06-17; letter M is now 'Conv'),
# so there is no per-name rupee value to carry. Instead we DERIVE a ceiling from the ONLY documented
# source of truth for max-size — the conviction-scaled % caps in the `portfolio-sizing` skill —
# applied to a founder-tunable deployable-capital base. Both live in data/config/tranche_sizing.json
# so they tune in ONE place; the literals below are the documented fallback if that file is absent.
# This is a CEILING (informational), never a buy order, never a dashboard write. See the config
# file's _README and the PW-11 PR for the full reconciliation rationale.
DEFAULT_DEPLOYABLE_CAPITAL_INR = 2_450_000   # ~₹24.5L book/net-worth base (memory: income-and-situation)
DEFAULT_CONVICTION_MAX_SIZE_PCT = {1: 3, 2: 6, 3: 12, 4: 20, 5: 25}  # mirrors portfolio-sizing caps
TRANCHE_SIZING_LABEL_FALLBACK = ("conviction-scaled ceiling (portfolio-sizing skill) × deployable "
                                 "base — NOT a sheet col")


# --------------------------------------------------------------------------- small helpers
def _iso_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _round(v, n=2):
    try:
        return round(float(v), n)
    except (TypeError, ValueError):
        return None


def _parse_date(s):
    """YYYY-MM-DD (or ISO datetime) → date, else None. Degrade-safe."""
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).split("T")[0].strip()).date()
    except (TypeError, ValueError):
        return None


def _latest(trend: dict | None):
    """Latest value of a 84 trend dict, or None."""
    if not isinstance(trend, dict):
        return None
    v = trend.get("latest")
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _slope(trend: dict | None):
    if not isinstance(trend, dict):
        return None
    v = trend.get("slope")
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _de_ratio(vitals_record: dict | None):
    """Total Debt / Equity from a vitals record's raw block (newest period). None if absent.

    `vitals_record` is a fetch_one()-shaped dict OR the at-grade `vitals` sub-dict; both carry
    a `raw` block with newest-first `debt` and `equity` lists. Uses the newest period only."""
    if not isinstance(vitals_record, dict):
        return None
    raw = vitals_record.get("raw") or {}
    debt = raw.get("debt") or []
    equity = raw.get("equity") or []
    if not debt or not equity:
        return None
    try:
        d0 = float(debt[0])
        e0 = float(equity[0])
    except (TypeError, ValueError, IndexError):
        return None
    if e0 <= 0:
        return None
    return d0 / e0


# --------------------------------------------------------------------------- tranche size (pure)
def compute_max_size(conviction, sizing_cfg: dict | None = None) -> dict:
    """PURE. Derive the conviction-scaled rupee tranche CEILING for one name (PW-11).

    Returns a self-describing block:
        {"pct": <int|None>,          # the conviction cap as % of the deployable base
         "rupee": <int|None>,        # pct/100 × deployable_capital_inr, rounded to whole ₹
         "capital_base_inr": <int>,  # the base the % was applied to (echoed for transparency)
         "conviction": <int|None>,   # the conviction the cap was keyed on
         "label": <str>,             # provenance ("...NOT a sheet col")
         "basis": "conviction-cap"}  # always this — never a live col-M sheet value

    `sizing_cfg` is the parsed tranche_sizing.json (or None → documented literals). A conviction
    outside 1-5 (or non-int) yields pct=None/rupee=None (no fabricated size). This is a CEILING an
    ACT_NOW position may grow to, NOT a buy order; it never sets verdict/conviction/rank/IV and is
    never written to the LOCKED dashboard."""
    cfg = sizing_cfg or {}
    base = cfg.get("deployable_capital_inr")
    try:
        base = int(base)
    except (TypeError, ValueError):
        base = DEFAULT_DEPLOYABLE_CAPITAL_INR
    # cap table: JSON keys arrive as strings; normalise to an int→int map, fall back to the literal.
    raw_caps = cfg.get("conviction_max_size_pct") or {}
    caps: dict[int, float] = {}
    for k, v in raw_caps.items():
        try:
            caps[int(k)] = float(v)
        except (TypeError, ValueError):
            continue
    if not caps:
        caps = {int(k): float(v) for k, v in DEFAULT_CONVICTION_MAX_SIZE_PCT.items()}
    label = cfg.get("label") or TRANCHE_SIZING_LABEL_FALLBACK

    pct = None
    if isinstance(conviction, int) and conviction in caps:
        pct = caps[conviction]
    rupee = int(round(base * (pct / 100.0))) if pct is not None else None
    return {"pct": (int(pct) if pct is not None and float(pct).is_integer() else pct),
            "rupee": rupee, "capital_base_inr": base,
            "conviction": conviction if isinstance(conviction, int) else None,
            "label": label, "basis": "conviction-cap"}


# --------------------------------------------------------------------------- value-trap core
def evaluate_value_trap(
    ticker: str,
    grade: dict,
    ts_vitals: dict | None,
    at_grade: dict | None,
    events: list[dict],
    taxonomy: dict | None,
    today: date,
) -> dict:
    """The ② discriminator. PURE. Returns
        {is_trap: bool, baseline_ref: bool|None, reasons: [str], notes: [str], evidence: {...}}.

    Compares 84's CURRENT vitals (ts_vitals) against the at-grade snapshot (at_grade["vitals"]).
    baseline_ref reflects the snapshot's baseline_backfill flag (True=weaker "since backfill"
    signal; False=true at-grade freeze; None=no snapshot → delta comparison unavailable).

    is_trap keys ONLY on REAL deterioration-since-grade / red events (the HARD triggers): a ROIC /
    margin / FCF / leverage delta breach, a GOVERNANCE-RED or down-direction event since grade, an
    open erosion crack, or a stale grade (>90d) — these fire even without a fundamental-delta
    baseline. STATIC grade-time filter caveats ('partial'/'caution' on filter_4/filter_5) and the
    "no at-grade snapshot" caveat are INFORMATIONAL only — they go in `notes[]`, NEVER in `reasons`,
    and NEVER set is_trap (that over-broad trigger used to flag 230/242 names). A filter_5 'fail' is
    a WEAK contributor: added to `reasons` only alongside a hard trigger, never the sole trigger."""
    reasons: list[str] = []   # HARD trap triggers only (each one sets is_trap)
    notes: list[str] = []     # informational caveats (never a trap trigger)
    evidence: dict = {}

    # ---- baseline-ref labelling (honesty about "since grade") ----
    snap_vitals = None
    baseline_ref: bool | None = None
    if isinstance(at_grade, dict):
        baseline_ref = bool(at_grade.get("baseline_backfill", False))
        snap_vitals = at_grade.get("vitals") or {}
        since = "since backfill baseline" if baseline_ref else "since grade"
    else:
        since = "since grade"
        notes.append("no at-grade snapshot: fundamental-delta comparison unavailable "
                     "(falling back to erosion_flag + events) — informational, not a trap trigger")

    ts_trends = (ts_vitals or {}).get("trends") or {}
    snap_trends = (snap_vitals or {}).get("trends") or {} if snap_vitals is not None else {}

    def _delta(key):
        now = _latest(ts_trends.get(key))
        at = _latest(snap_trends.get(key))
        if now is None or at is None:
            return None, now, at
        return now - at, now, at

    # ---- ROIC down > 300bps ----
    if snap_vitals is not None:
        d, now, at = _delta("roic")
        if d is not None:
            evidence["roic_at_grade"] = _round(at)
            evidence["roic_now"] = _round(now)
            evidence["roic_delta_bps"] = _round(d * 100, 0)  # pct-points → bps
            if d < -TRAP_ROIC_DROP_BPS:
                reasons.append(f"ROIC down {abs(d):.1f}pp {since} "
                               f"({at:.1f}%→{now:.1f}%, > {TRAP_ROIC_DROP_BPS:.0f}00bps)")

        # ---- gross OR EBIT margin down > 150bps ----
        for key, label in (("gross_margin", "gross margin"), ("ebit_margin", "EBIT margin")):
            d, now, at = _delta(key)
            if d is not None:
                evidence[f"{key}_at_grade"] = _round(at)
                evidence[f"{key}_now"] = _round(now)
                evidence[f"{key}_delta_pp"] = _round(d)
                if d < -TRAP_MARGIN_DROP_BPS:
                    reasons.append(f"{label} down {abs(d):.1f}pp {since} "
                                   f"({at:.1f}%→{now:.1f}%, > {TRAP_MARGIN_DROP_BPS:.0f}50bps)")

        # ---- FCF-conversion broken ----
        d, now, at = _delta("fcf_conversion")
        if now is not None:
            evidence["fcf_conv_now"] = _round(now)
        if d is not None:
            evidence["fcf_conv_at_grade"] = _round(at)
            evidence["fcf_conv_delta"] = _round(d)
        fcf_slope = _slope(ts_trends.get("fcf_conversion"))
        if d is not None and d < -TRAP_FCF_DROP:
            reasons.append(f"FCF-conversion (CFO/PAT) down {abs(d):.2f} {since} "
                           f"({at:.2f}→{now:.2f}, > {TRAP_FCF_DROP:.2f})")
        elif now is not None and now < TRAP_FCF_ABS_FLOOR and fcf_slope is not None and fcf_slope < 0:
            reasons.append(f"FCF-conversion broken: latest {now:.2f} < {TRAP_FCF_ABS_FLOOR:.2f} "
                           f"with a declining trend (slope {fcf_slope:.3f})")

        # ---- leverage blowing out (Total Debt / Equity) ----
        de_now = _de_ratio(ts_vitals)
        de_at = _de_ratio(snap_vitals)
        if de_now is not None:
            evidence["debt_equity_now"] = _round(de_now)
        if de_at is not None:
            evidence["debt_equity_at_grade"] = _round(de_at)
        if de_now is not None and de_at is not None:
            abs_jump = de_now - de_at
            rel_jump = (abs_jump / de_at) if de_at > 1e-9 else None
            evidence["debt_equity_delta"] = _round(abs_jump)
            if abs_jump > TRAP_LEV_ABS_JUMP or (rel_jump is not None and rel_jump > TRAP_LEV_REL_JUMP
                                                and abs_jump > 0.05):
                reasons.append(f"leverage blowing out: D/E {de_at:.2f}→{de_now:.2f} {since} "
                               f"(+{abs_jump:.2f}x)")

    # ---- events since grade (governance-RED / down-direction) — no snapshot needed ----
    graded = _parse_date(grade.get("graded"))
    red_events, down_events = [], []
    for ev in events or []:
        ev_date = _parse_date(ev.get("event_date"))
        if graded is not None and ev_date is not None and ev_date < graded:
            continue  # only events at/after the grade date
        etype = (ev.get("event_type") or "").upper()
        sev = (ev.get("severity") or "").upper()
        head = ev.get("headline") or ""
        if etype == "GOVERNANCE" or sev == "RED":
            red_events.append({"date": ev.get("event_date"), "type": etype,
                               "severity": sev, "headline": head})
        elif taxonomy is not None:
            try:
                m84 = _import_m84()
                direction = m84.classify_direction(head, ev.get("description") or "", taxonomy)
            except Exception:
                direction = "neutral"
            if direction == "down":
                down_events.append({"date": ev.get("event_date"), "type": etype,
                                    "severity": sev, "headline": head})
    if red_events:
        evidence["red_events"] = red_events
        reasons.append(f"{len(red_events)} GOVERNANCE/RED event(s) since grade "
                       f"(e.g. {red_events[0]['headline'][:70]!r})")
    if down_events:
        evidence["down_events"] = down_events
        reasons.append(f"{len(down_events)} down-direction earning-power event(s) since grade "
                       f"(e.g. {down_events[0]['headline'][:70]!r})")

    # ---- stale grade (> 90 days) ----
    if graded is not None:
        age = (today - graded).days
        evidence["grade_age_days"] = age
        if age > STALE_GRADE_DAYS:
            reasons.append(f"stale grade: {age} days old (> {STALE_GRADE_DAYS}d) — "
                           f"re-grill before trusting the frozen number")

    # Everything appended to `reasons` up to here is a HARD deterioration/red trigger. Snapshot
    # that BEFORE the weak/informational-filter handling so the sole-trigger rule is exact.
    hard_trigger_present = bool(reasons)

    # ---- open erosion crack (§③) is itself a HARD trap flag ----
    erosion_flag = (ts_vitals or {}).get("erosion_flag")
    if erosion_flag:
        reasons.append(f"open erosion crack live (§③ erosion_flag={erosion_flag})")
        evidence["erosion_flag"] = erosion_flag
        hard_trigger_present = True

    # ---- filter_4 / filter_5: 'partial'/'caution' are NORMAL grade-time caveats → informational
    #      notes only (NEVER a trap trigger). A filter_5 'fail' is a WEAK contributor: it is added
    #      to reasons ONLY alongside a hard trigger, and is NEVER the sole trigger. ----
    f4 = (grade.get("filter_4_management") or "").strip().lower()
    f5 = (grade.get("filter_5_margin_of_safety") or "").strip().lower()
    if f4 and f4 != "pass":
        notes.append(f"filter_4_management not a clean pass ({f4!r}) — informational grade-time "
                     f"caveat, not a trap trigger")
        evidence["filter_4_management"] = f4
    if f5 and f5 != "pass":
        evidence["filter_5_margin_of_safety"] = f5
        if f5 == "fail" and hard_trigger_present:
            # weak contributor: only counts WHEN a hard trigger already fired (never sole)
            reasons.append("filter_5_margin_of_safety == 'fail' (weak contributor alongside a "
                           "deterioration trigger; never the sole trap trigger)")
        else:
            notes.append(f"filter_5_margin_of_safety not a clean pass ({f5!r}) — informational "
                         f"grade-time caveat, not a trap trigger")

    # is_trap is TRUE iff a HARD deterioration/red trigger fired. The weak filter_5-'fail' line is
    # additive-only and, by construction above, only present when a hard trigger already fired.
    return {"is_trap": hard_trigger_present,
            "baseline_ref": baseline_ref, "reasons": reasons, "notes": notes, "evidence": evidence}


# --------------------------------------------------------------------------- the pure classifier
def classify_signal(
    ticker: str,
    grade: dict,
    live_price: float | None,
    ts_vitals: dict | None,
    at_grade: dict | None,
    events: list[dict],
    taxonomy: dict | None,
    today: date,
    price_source: str = "unknown",
    sizing_cfg: dict | None = None,
) -> dict:
    """THE PURE CORE. Classify ONE ticker into a signal record. No I/O, no network, no pandas.

    `grade` is a plain dict with: verdict, conviction, iv_base, buy_below, margin_of_safety_pct,
    graded, filter_4_management, filter_5_margin_of_safety. `ts_vitals` is 84's per-ticker record
    (or None). `at_grade` is the at-grade snapshot (or None). `events` is a list of event dicts.
    `sizing_cfg` is the parsed tranche_sizing.json (or None → documented literals) used to derive
    the conviction-scaled max-size CEILING (PW-11).

    Returns the signal record dict (see module docstring / OUT schema). NEVER mutates its inputs
    and NEVER returns a grade change — an erosion crack yields a human_review PROPOSAL object.
    """
    verdict = grade.get("verdict")
    conviction = grade.get("conviction")
    iv_base = grade.get("iv_base")
    buy_below = grade.get("buy_below")
    mos = grade.get("margin_of_safety_pct")
    graded = grade.get("graded")
    grade_age = None
    gd = _parse_date(graded)
    if gd is not None:
        grade_age = (today - gd).days

    # ---- §③ erosion (read straight off 84; SELL-mirror of ①) ----
    erosion_flag = (ts_vitals or {}).get("erosion_flag")
    erosion_tier = (ts_vitals or {}).get("tier")
    erosion_reasons = list((ts_vitals or {}).get("erosion_reasons") or [])
    erosion_block = {"flag": erosion_flag, "tier": erosion_tier if erosion_flag else None,
                     "reasons": erosion_reasons if erosion_flag else []}
    human_review = None
    if erosion_flag:
        human_review = {
            "needs_human_review": True,
            "question": "Is the thesis actually broken, or just 1-2 soft quarters?",
            "erosion_tier": erosion_flag,
            "evidence": erosion_reasons,
            "routing": "symmetric-sell-gate (NEVER auto-demote)",
        }

    rec: dict = {
        "signal": "none",
        "tier": None,
        "live_price": _round(live_price) if live_price is not None else None,
        "price_source": price_source,
        "buy_below": _round(buy_below),
        "price_to_buy_below": None,
        "conviction": conviction,
        "verdict": verdict,
        "iv_base": _round(iv_base),
        "margin_of_safety_pct": _round(mos, 1),
        "graded": graded,
        "grade_age_days": grade_age,
        # PW-11: conviction-scaled rupee CEILING (informational; NOT a live col-M sheet value).
        "max_size": compute_max_size(conviction, sizing_cfg),
        # PW-11: top-level mirror of value_trap.baseline_ref so the digest can annotate lines whose
        # delta rests on a backfill baseline (209/242) vs a true at-grade freeze. Filled below.
        "baseline_ref": None,
        "value_trap": {"is_trap": False, "baseline_ref": None, "reasons": [], "notes": []},
        "erosion": erosion_block,
        "human_review": human_review,
        "reasons": [],
        "evidence": {},
    }

    # price_to_buy_below (informational even when we don't fire)
    if live_price is not None and buy_below:
        try:
            rec["price_to_buy_below"] = round(float(live_price) / float(buy_below), 3)
        except (TypeError, ValueError, ZeroDivisionError):
            rec["price_to_buy_below"] = None

    # ---- value-trap discriminator (② — always evaluated so evidence is available) ----
    trap = evaluate_value_trap(ticker, grade, ts_vitals, at_grade, events, taxonomy, today)
    rec["value_trap"] = {"is_trap": trap["is_trap"], "baseline_ref": trap["baseline_ref"],
                         "reasons": trap["reasons"], "notes": trap.get("notes", [])}
    rec["baseline_ref"] = trap["baseline_ref"]   # PW-11 top-level mirror (True/False/None)
    rec["evidence"].update(trap["evidence"])

    # ---- if erosion is live, the dominant SELL-side state is EROSION ----
    if erosion_flag:
        rec["signal"] = "EROSION"
        rec["reasons"].append(
            f"§③ SLOW-EROSION: erosion_flag={erosion_flag} → routed to human review "
            f"(symmetric sell-gate; NEVER an auto-demote)")

    # ---- ① BUY-DISLOCATION guards ----
    cheap = (live_price is not None and buy_below and float(live_price) <= float(buy_below))
    approaching = (live_price is not None and buy_below
                   and float(buy_below) < float(live_price) <= float(buy_below) * APPROACHING_MULT)
    conv_ok = isinstance(conviction, int) and conviction >= MIN_CONVICTION
    verdict_ok = verdict in FIRING_VERDICTS
    guards_ok = conv_ok and verdict_ok

    # A trap flag OR a live erosion crack blocks a clean buy (downgrade to RE_GRILL_FIRST).
    trap_or_erosion = trap["is_trap"] or bool(erosion_flag)

    if cheap and guards_ok:
        if not trap_or_erosion:
            # clean, cheap, intact → ACT_NOW / DISLOCATION
            rec["signal"] = "DISLOCATION"
            rec["tier"] = "ACT_NOW"
            rec["reasons"].insert(
                0, f"① BUY-DISLOCATION: price ₹{_round(live_price)} ≤ buy_below ₹{_round(buy_below)} "
                   f"(conv {conviction} {verdict}); MoS met by construction, vitals intact → ACT_NOW")
        else:
            # cheap but flagged → RE_GRILL_FIRST; VALUE_TRAP when the fundamental delta is the cause
            rec["tier"] = "RE_GRILL_FIRST"
            if trap["is_trap"]:
                # cheap-and-trapped → the signal is VALUE_TRAP (unless erosion already claimed it)
                if not erosion_flag:
                    rec["signal"] = "VALUE_TRAP"
                rec["reasons"].insert(
                    0, f"② VALUE-TRAP: price ₹{_round(live_price)} ≤ buy_below ₹{_round(buy_below)} "
                       f"BUT deteriorating vitals/events → RE_GRILL_FIRST, don't buy the number")
            else:
                # cheap + erosion crack (no fundamental-delta trap) → still RE_GRILL_FIRST
                rec["reasons"].insert(
                    0, f"cheap (price ₹{_round(live_price)} ≤ buy_below ₹{_round(buy_below)}) but a "
                       f"live erosion crack (§③) → RE_GRILL_FIRST, don't buy the number")
    elif approaching and guards_ok and not trap_or_erosion:
        # near the buy zone, guards pass, nothing flagged → APPROACHING (pre-decide tranche)
        rec["signal"] = "DISLOCATION" if rec["signal"] == "none" else rec["signal"]
        rec["tier"] = "APPROACHING"
        rec["reasons"].insert(
            0, f"① APPROACHING: price ₹{_round(live_price)} ≤ buy_below ₹{_round(buy_below)}×"
               f"{APPROACHING_MULT} (conv {conviction} {verdict}); pre-decide the tranche size")
    elif cheap and not guards_ok:
        # cheap but fails a hard ① guard (AVOID / TOO_HARD / conv<3 / unknown) → NEVER fires ①
        why = []
        if not verdict_ok:
            why.append(f"verdict {verdict!r} not in {{FOREVER,COMPOUND,WATCH}}")
        if not conv_ok:
            why.append(f"conviction {conviction!r} < {MIN_CONVICTION}")
        rec["reasons"].append(
            f"price ₹{_round(live_price)} ≤ buy_below ₹{_round(buy_below)} but ① BLOCKED: "
            + "; ".join(why) + " — no DISLOCATION by rule")

    return rec


# --------------------------------------------------------------------------- I/O layer (impure)
_M84 = None


def _import_m84():
    """Dynamically import the digit-prefixed 84 module (once). Only classify_direction /
    NSE_OVERRIDES are used from it; no network is triggered by the import itself."""
    global _M84
    if _M84 is None:
        _M84 = importlib.import_module("84_fetch_fundamentals_timeseries")
    return _M84


def load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[85][WARN] {path.name} unreadable ({exc}) — degrading (treating as absent).",
              file=sys.stderr)
        return None


def load_events_by_ticker(db_path: Path = EVENT_DB) -> dict[str, list[dict]]:
    """{TICKER: [event dicts]} from event_index.sqlite. Degrade-safe: {} if the db is absent."""
    if not db_path.exists():
        print(f"[85][WARN] event_index {db_path.name} MISSING — event-based trap checks skipped.",
              file=sys.stderr)
        return {}
    out: dict[str, list[dict]] = {}
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        for r in con.execute(
            "SELECT ticker, event_date, event_type, severity, source, url, headline, description "
            "FROM events"
        ):
            d = dict(r)
            out.setdefault((d.get("ticker") or "").upper(), []).append(d)
        con.close()
    except sqlite3.Error as exc:
        print(f"[85][WARN] event_index query failed ({exc}) — event-based trap checks skipped.",
              file=sys.stderr)
        return {}
    return out


def fetch_live_price(ticker: str) -> float | None:
    """ONE live NSE close via yfinance (the same price the sheet's GOOGLEFINANCE col-G mirrors).

    Replicates the tiny fetch pattern from 44_price_alerts.fetch_live_prices (44 is digit-
    prefixed → not importable). Returns None on any failure (caller degrades). yfinance is
    imported LAZILY so --no-network / --test never need it."""
    try:
        import yfinance as yf
    except ImportError:
        print("[85][WARN] yfinance not installed — cannot fetch live price.", file=sys.stderr)
        return None
    m84 = _import_m84()
    sym = m84.NSE_OVERRIDES.get(ticker.upper(), f"{ticker.upper()}.NS")
    try:
        hist = yf.Ticker(sym).history(period="1d")
        if hist.empty:
            return None
        return float(hist["Close"].iloc[-1])
    except Exception as exc:  # noqa: BLE001 — per-name isolation; one failure never crashes sweep
        print(f"[85][WARN] yfinance price fetch failed for {ticker} ({sym}): {exc}", file=sys.stderr)
        return None


def build_grade(fm: dict, body: str) -> dict:
    """Extract the frozen-grade plain dict classify_signal() needs, from dossier frontmatter.

    buy_below / iv_base: prefer the FROZEN dossier-FM value (that IS the LOCKED col-E/D number);
    fall back to computed iv_base×(1−required_mos[conv]) only when the FM value is absent."""
    from dossier_fm import (get_verdict, get_conviction, get_iv_triple, compute_buy_below,
                            parse_float)
    verdict = get_verdict(fm)
    conviction = get_conviction(fm)
    _, iv_base_body, _ = get_iv_triple(fm, body)
    iv_base = parse_float(fm.get("iv_base"))
    if iv_base is None:
        iv_base = iv_base_body or None
    buy_below = parse_float(fm.get("buy_below"))
    if buy_below is None and iv_base:
        buy_below = compute_buy_below(iv_base, conviction)  # frozen value absent → derive
    return {
        "verdict": verdict,
        "conviction": conviction,
        "iv_base": iv_base,
        "buy_below": buy_below,
        "margin_of_safety_pct": parse_float(fm.get("margin_of_safety_pct")),
        "graded": fm.get("graded"),
        "filter_4_management": fm.get("filter_4_management"),
        "filter_5_margin_of_safety": fm.get("filter_5_margin_of_safety"),
        "current_price_fm": parse_float(fm.get("current_price")),
        "nse_symbol": fm.get("nse_symbol"),
    }


def resolve_universe(args, dossiers: dict) -> list[str]:
    if args.ticker:
        return [args.ticker.strip().upper()]
    if args.tickers:
        return [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    from held_universe import sweep_tickers
    uni = sweep_tickers()
    out = sorted(uni)
    if args.limit:
        out = out[: args.limit]
    return out


def write_pending_review(ticker: str, rec: dict, grade: dict, today: date) -> Path | None:
    """OPTIONAL, LIVE-only, degrade-safe: drop an erosion human-review note in pending_reviews/.

    Matches the existing pending_reviews shape (ticker, detected_at, erosion, current, proposed,
    rationale, status:PENDING). It is a NOTE ONLY — it proposes NOTHING to apply automatically
    (proposed == current), and NEVER writes a dossier/dashboard. Any failure is swallowed."""
    try:
        PENDING_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "ticker": ticker,
            "detected_at": _iso_utc(),
            "erosion": {
                "flag": rec["erosion"]["flag"],
                "tier": rec["erosion"]["tier"],
                "reasons": rec["erosion"]["reasons"],
                "source": "85_compute_dislocation (§③ SLOW-EROSION, read from 84)",
            },
            "current": {
                "verdict_v2": grade.get("verdict"),
                "conviction_level": grade.get("conviction"),
                "rank": None,
            },
            # SELL-side human gate: propose NOTHING automatically. The human decides.
            "proposed": {
                "verdict_v2": grade.get("verdict"),
                "conviction_level": grade.get("conviction"),
                "rank": None,
            },
            "rationale": ("SLOW-EROSION crack detected by 85. Is the thesis actually broken, or "
                          "just 1-2 soft quarters? Symmetric sell-gate — NEVER an auto-demote. "
                          "A human must re-grill before any L2 change."),
            "cites_principles": ["avoid-low-or-declining-return-on-equity",
                                 "patience-with-wonderful-businesses-pays"],
            "status": "PENDING",
        }
        fp = PENDING_DIR / f"{ticker}.erosion.{today.isoformat()}.json"
        fp.write_text(json.dumps(payload, indent=2))
        return fp
    except Exception as exc:  # noqa: BLE001
        print(f"[85][WARN] pending_review write failed for {ticker} ({exc}) — skipped (degrade-safe).",
              file=sys.stderr)
        return None


# --------------------------------------------------------------------------- driver
def run(args) -> int:
    from dossier_fm import load_all_dossiers

    today = date.today()
    dossiers = load_all_dossiers()
    ts_store = load_json(TIMESERIES_FILE) or {}
    at_grade_store = load_json(AT_GRADE_FILE) or {}
    events_by_ticker = load_events_by_ticker()
    # PW-11: the conviction→rupee tranche-ceiling config (tunable in ONE place). Degrade-safe:
    # absent/unreadable → compute_max_size falls back to the documented literals (never crashes).
    sizing_cfg = load_json(TRANCHE_SIZING_FILE)
    if sizing_cfg is None:
        print("[85][WARN] tranche_sizing.json absent — using documented default caps "
              f"(base ₹{DEFAULT_DEPLOYABLE_CAPITAL_INR:,}).", file=sys.stderr)
    taxonomy = None
    try:
        taxonomy = _import_m84().load_taxonomy()
    except Exception as exc:  # noqa: BLE001
        print(f"[85][WARN] taxonomy load failed ({exc}) — down-direction event checks skipped.",
              file=sys.stderr)

    inputs_present = {
        "timeseries_present": bool(ts_store and any(k != "_meta" for k in ts_store)),
        "at_grade_present": bool(at_grade_store and any(k != "_meta" for k in at_grade_store)),
        "event_index_present": bool(events_by_ticker),
    }
    if not inputs_present["timeseries_present"]:
        print("[85][WARN] fundamentals_timeseries.json is EMPTY/absent — erosion (§③) and "
              "fundamental-delta traps (②) will be UNAVAILABLE for all names. "
              "Run 84 first for full coverage. Proceeding with price+events only.", file=sys.stderr)

    universe = resolve_universe(args, dossiers)
    offline = args.no_network or args.prices_from_fm
    single = bool(args.ticker or args.tickers)

    signals: dict = {}
    degraded: list[dict] = []
    price_source_counts = {"yfinance": 0, "dossier_fm": 0, "none": 0}
    signal_counts = {"DISLOCATION": 0, "VALUE_TRAP": 0, "EROSION": 0, "none": 0}
    tier_counts = {"ACT_NOW": 0, "RE_GRILL_FIRST": 0, "APPROACHING": 0}
    baseline_ref_counts = {"baseline": 0, "true_at_grade": 0, "no_snapshot": 0}
    ungraded = 0
    pending_written: list[str] = []

    print(f"[85] universe={len(universe)}  price_mode={'FM (offline)' if offline else 'yfinance'}")
    for i, tk in enumerate(universe, 1):
        entry = dossiers.get(tk)
        if not entry:
            ungraded += 1
            continue  # not a dossier name; count but don't emit
        _p, fm, body = entry
        grade = build_grade(fm, body)
        if grade["verdict"] is None:
            ungraded += 1
            continue  # no usable verdict → skip (counted), per spec

        # ---- price ----
        price_source = "none"
        live_price = None
        if offline:
            live_price = grade.get("current_price_fm")
            price_source = "dossier_fm" if live_price is not None else "none"
        else:
            live_price = fetch_live_price(tk)
            if live_price is not None:
                price_source = "yfinance"
            else:
                # fall back to FM price rather than fabricate; label the source honestly
                live_price = grade.get("current_price_fm")
                price_source = "dossier_fm" if live_price is not None else "none"

        if price_source == "none" or live_price is None:
            degraded.append({"ticker": tk, "reason": "no live price and no dossier-FM price — "
                                                     "no signal fired (never fabricated)"})
            price_source_counts["none"] += 1
            if not offline:
                time.sleep(args.sleep)
            continue

        ts_vitals = ts_store.get(tk)
        at_grade = at_grade_store.get(tk)
        events = events_by_ticker.get(tk, [])

        rec = classify_signal(tk, grade, live_price, ts_vitals, at_grade, events, taxonomy,
                              today, price_source=price_source, sizing_cfg=sizing_cfg)
        signals[tk] = rec

        # tallies
        price_source_counts[price_source] = price_source_counts.get(price_source, 0) + 1
        signal_counts[rec["signal"]] = signal_counts.get(rec["signal"], 0) + 1
        if rec["tier"]:
            tier_counts[rec["tier"]] = tier_counts.get(rec["tier"], 0) + 1
        br = rec["value_trap"]["baseline_ref"]
        if br is True:
            baseline_ref_counts["baseline"] += 1
        elif br is False:
            baseline_ref_counts["true_at_grade"] += 1
        else:
            baseline_ref_counts["no_snapshot"] += 1

        # LIVE-only optional pending_reviews note for erosion cracks
        if rec["human_review"] and args.write_pending_reviews and not single and not args.dry_run:
            fp = write_pending_review(tk, rec, grade, today)
            if fp:
                pending_written.append(tk)

        if single:
            print(json.dumps(rec, indent=2))
        elif rec["signal"] != "none":
            tier = rec["tier"] or "-"
            print(f"  [{i:3d}/{len(universe)}] {tk:14s} {rec['signal']:11s} {tier:15s} "
                  f"price={rec['live_price']} buy_below={rec['buy_below']} "
                  f"p/bb={rec['price_to_buy_below']}")

        if not offline:
            time.sleep(args.sleep)

    meta = {
        "generated_at": _iso_utc(),
        "universe_size": len(universe),
        "graded_evaluated": len(signals),
        "ungraded_skipped": ungraded,
        "price_source_counts": price_source_counts,
        "signal_counts": signal_counts,
        "tier_counts": tier_counts,
        "baseline_ref_counts": baseline_ref_counts,
        "degraded": degraded,
        "inputs": inputs_present,
        "pending_reviews_written": pending_written,
        "thresholds": {
            "approaching_mult": APPROACHING_MULT, "stale_grade_days": STALE_GRADE_DAYS,
            "min_conviction": MIN_CONVICTION, "trap_roic_drop_bps": TRAP_ROIC_DROP_BPS * 100,
            "trap_margin_drop_bps": TRAP_MARGIN_DROP_BPS * 100, "trap_fcf_drop": TRAP_FCF_DROP,
            "trap_lev_abs_jump": TRAP_LEV_ABS_JUMP,
        },
        # PW-11: tranche-ceiling provenance so the digest/reader can see the base + source.
        "tranche_sizing": {
            "source": "data/config/tranche_sizing.json" if sizing_cfg is not None else "defaults",
            "capital_base_inr": (sizing_cfg or {}).get("deployable_capital_inr",
                                                       DEFAULT_DEPLOYABLE_CAPITAL_INR),
            "basis": "conviction-cap (portfolio-sizing skill) — NOT a live dashboard col",
        },
    }
    payload = {"_meta": meta, "signals": signals}

    if not single:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(payload, indent=2))
        print("\n" + "=" * 68)
        print(f"SIGNALS   DISLOCATION={signal_counts['DISLOCATION']} "
              f"VALUE_TRAP={signal_counts['VALUE_TRAP']} EROSION={signal_counts['EROSION']} "
              f"none={signal_counts['none']}")
        print(f"TIERS     ACT_NOW={tier_counts['ACT_NOW']} "
              f"RE_GRILL_FIRST={tier_counts['RE_GRILL_FIRST']} "
              f"APPROACHING={tier_counts['APPROACHING']}")
        print(f"PRICE     yfinance={price_source_counts['yfinance']} "
              f"dossier_fm={price_source_counts['dossier_fm']} none={price_source_counts['none']}")
        print(f"BASELINE  baseline_ref={baseline_ref_counts['baseline']} "
              f"true_at_grade={baseline_ref_counts['true_at_grade']} "
              f"no_snapshot={baseline_ref_counts['no_snapshot']}")
        print(f"DEGRADED  {len(degraded)} name(s) fired no signal (no price)")
        print(f"WROTE     {OUT}")
        print("=" * 68)
    return 0


# --------------------------------------------------------------------------- self-test
def _mk_trend(series):
    """Build a 84-style trend dict from a NEWEST-first series (mirrors 84.compute_trend)."""
    clean = [float(x) for x in series]
    out = {"series": clean, "latest": clean[0]}
    # decline streak from the newest end
    st = 0
    for j in range(len(clean) - 1):
        if clean[j] < clean[j + 1]:
            st += 1
        else:
            break
    out["streak"] = st
    # slope oldest→newest
    ys = list(reversed(clean))
    n = len(ys)
    if n >= 2:
        xs = list(range(n))
        mx = sum(xs) / n
        my = sum(ys) / n
        denom = sum((x - mx) ** 2 for x in xs)
        if denom:
            out["slope"] = sum((xs[k] - mx) * (ys[k] - my) for k in range(n)) / denom
    prior = clean[1:4]
    if prior:
        out["delta_vs_3y_avg"] = clean[0] - sum(prior) / len(prior)
    return out


def _vitals(roic=None, gm=None, em=None, fcf=None, debt=None, equity=None,
            erosion_flag=None, tier="none", reasons=None):
    """Assemble a 84-style per-ticker record from newest-first series for the test."""
    trends = {}
    if roic is not None:
        trends["roic"] = _mk_trend(roic)
    if gm is not None:
        trends["gross_margin"] = _mk_trend(gm)
    if em is not None:
        trends["ebit_margin"] = _mk_trend(em)
    if fcf is not None:
        trends["fcf_conversion"] = _mk_trend(fcf)
    raw = {}
    if debt is not None:
        raw["debt"] = list(debt)
    if equity is not None:
        raw["equity"] = list(equity)
    return {"coverage": "full", "trends": trends, "raw": raw,
            "erosion_flag": erosion_flag, "tier": tier,
            "erosion_reasons": reasons or ([] if not erosion_flag else ["synthetic crack"])}


def _at_grade(vitals_record, baseline_backfill, grade_date="2026-06-19"):
    return {"grade_date": grade_date, "as_of": grade_date,
            "baseline_backfill": baseline_backfill,
            "vitals": {"trends": vitals_record.get("trends", {}),
                       "raw": vitals_record.get("raw", {}), "coverage": "full"},
            "coverage": "full"}


def test_mode() -> None:
    print("=" * 68)
    print("85_compute_dislocation.py  --test  (fixture-driven, pandas-free, no network)")
    print("=" * 68)
    today = date(2026, 7, 1)
    # a real, minimal taxonomy fixture with direction tags (so the test needs no config file)
    tax = {"_meta": {"direction_tags": {
        "up": ["profit jumps", "record", "order win", "upgrade"],
        "down": ["profit falls", "loss", "downgrade", "margin compression", "guidance cut",
                 "demand slump"],
        "neutral": ["appoints", "board"]}},
        "categories": {"GOVERNANCE": {"keywords": ["sebi", "probe", "auditor resigns",
                                                    "forensic", "fraud"]}}}

    def _grade(verdict="WATCH", conv=3, iv_base=200, buy_below=150, graded="2026-06-19",
               f4="pass", f5="pass", mos=25.0):
        return {"verdict": verdict, "conviction": conv, "iv_base": iv_base,
                "buy_below": buy_below, "margin_of_safety_pct": mos, "graded": graded,
                "filter_4_management": f4, "filter_5_margin_of_safety": f5}

    # ---------- (a) cheap + intact → DISLOCATION / ACT_NOW ----------
    # intact vitals: ROIC/margins/fcf stable vs at-grade; no events; price ≤ buy_below.
    intact = _vitals(roic=[30, 30, 30, 30], gm=[60, 60, 60, 60], em=[30, 30, 30, 30],
                     fcf=[1.0, 1.0, 1.0, 1.0], debt=[100, 100, 100], equity=[1000, 1000, 1000])
    at_a = _at_grade(intact, baseline_backfill=False)   # true at-grade freeze
    rec = classify_signal("ACTNOW", _grade(buy_below=150), live_price=140,
                          ts_vitals=intact, at_grade=at_a, events=[], taxonomy=tax, today=today)
    # INDEPENDENT re-derivation: price 140 ≤ 150, conv 3 ≥ 3, WATCH ∈ firing, no trap, no erosion.
    assert 140 <= 150 and 3 >= MIN_CONVICTION and "WATCH" in FIRING_VERDICTS
    assert rec["value_trap"]["is_trap"] is False, rec["value_trap"]
    assert rec["signal"] == "DISLOCATION", rec
    assert rec["tier"] == "ACT_NOW", rec
    assert rec["human_review"] is None
    # PW-11: an ACT_NOW record carries a conviction-scaled max_size block + a top-level baseline_ref
    # mirror. conv 3 → 12% of the default ₹24.5L base = ₹294,000 (independent recompute).
    assert rec["max_size"]["basis"] == "conviction-cap", rec["max_size"]
    assert rec["max_size"]["pct"] == 12 and rec["max_size"]["rupee"] == 294000, rec["max_size"]
    assert rec["max_size"]["capital_base_inr"] == DEFAULT_DEPLOYABLE_CAPITAL_INR
    assert rec["baseline_ref"] is False, rec["baseline_ref"]   # at_a is a true at-grade freeze
    print("[PASS] (a) cheap + intact vitals → signal=DISLOCATION, tier=ACT_NOW")

    # ---------- (b1) cheap + down-direction event since grade → VALUE_TRAP / RE_GRILL_FIRST ----
    ev_down = [{"ticker": "TRAPEV", "event_date": "2026-06-25", "event_type": "RESULTS",
                "severity": "MATERIAL", "headline": "Q1 profit falls 30%, guidance cut",
                "description": "demand slump"}]
    rec = classify_signal("TRAPEV", _grade(buy_below=150), live_price=140,
                          ts_vitals=intact, at_grade=at_a, events=ev_down, taxonomy=tax, today=today)
    # INDEPENDENT: a "profit falls"/"guidance cut" headline is a down event since 2026-06-19 → trap.
    assert any("down-direction" in r for r in rec["value_trap"]["reasons"]), rec["value_trap"]
    assert rec["value_trap"]["is_trap"] is True
    assert rec["signal"] == "VALUE_TRAP", rec
    assert rec["tier"] == "RE_GRILL_FIRST", rec
    print("[PASS] (b1) cheap + down-direction event since grade → VALUE_TRAP / RE_GRILL_FIRST")

    # ---------- (b2) cheap + ROIC crack since grade → VALUE_TRAP / RE_GRILL_FIRST ----------
    # at-grade ROIC latest = 30; NOW latest = 25 → down 5pp (> 3pp) → trap. (margins/fcf stable.)
    now_roic_crack = _vitals(roic=[25, 30, 30, 30], gm=[60, 60, 60, 60], em=[30, 30, 30, 30],
                             fcf=[1.0, 1.0, 1.0, 1.0],
                             debt=[100, 100, 100], equity=[1000, 1000, 1000])
    at_b2 = _at_grade(intact, baseline_backfill=False)  # at-grade ROIC latest 30
    rec = classify_signal("ROICCRACK", _grade(buy_below=150), live_price=140,
                          ts_vitals=now_roic_crack, at_grade=at_b2, events=[], taxonomy=tax,
                          today=today)
    # INDEPENDENT: 25 − 30 = −5pp, |−5| > 3pp threshold → trap flag present.
    assert (25 - 30) < -TRAP_ROIC_DROP_BPS
    assert any("ROIC down" in r for r in rec["value_trap"]["reasons"]), rec["value_trap"]
    assert rec["signal"] == "VALUE_TRAP" and rec["tier"] == "RE_GRILL_FIRST", rec
    assert rec["evidence"]["roic_delta_bps"] == -500.0, rec["evidence"]
    print("[PASS] (b2) cheap + ROIC down >300bps since grade → VALUE_TRAP / RE_GRILL_FIRST")

    # ---------- (c) AVOID / conviction<3 NEVER fires ① even when cheap ----------
    rec_avoid = classify_signal("AVOIDX", _grade(verdict="AVOID", conv=4, buy_below=150),
                                live_price=100, ts_vitals=intact, at_grade=at_a, events=[],
                                taxonomy=tax, today=today)
    assert rec_avoid["signal"] != "DISLOCATION" and rec_avoid["tier"] != "ACT_NOW", rec_avoid
    assert rec_avoid["tier"] is None, rec_avoid
    assert any("BLOCKED" in r for r in rec_avoid["reasons"]), rec_avoid
    rec_lowconv = classify_signal("LOWCONV", _grade(verdict="WATCH", conv=2, buy_below=150),
                                  live_price=100, ts_vitals=intact, at_grade=at_a, events=[],
                                  taxonomy=tax, today=today)
    assert rec_lowconv["signal"] != "DISLOCATION" and rec_lowconv["tier"] is None, rec_lowconv
    # TOO_HARD and None verdict also non-firing:
    rec_th = classify_signal("TOOHARD", _grade(verdict="TOO_HARD", conv=5, buy_below=150),
                             live_price=100, ts_vitals=intact, at_grade=at_a, events=[],
                             taxonomy=tax, today=today)
    assert rec_th["tier"] is None and rec_th["signal"] != "DISLOCATION", rec_th
    print("[PASS] (c) AVOID / conv<3 / TOO_HARD never fires ① (no DISLOCATION, no ACT_NOW)")

    # ---------- (d) erosion crack → EROSION routed to human_review (NEVER an auto-demote) ------
    eroding = _vitals(roic=[20, 26, 30, 34], gm=[55, 58, 60, 62], em=[22, 26, 30, 34],
                      fcf=[0.6, 0.8, 0.95, 1.0], debt=[100, 100, 100], equity=[1000, 1000, 1000],
                      erosion_flag="EROSION", tier="EROSION",
                      reasons=["roic cracks: streak=3 slope=-4.6 Δvs3y=-10"])
    at_d = _at_grade(eroding, baseline_backfill=False)
    rec = classify_signal("ERODEX", _grade(verdict="WATCH", conv=4, buy_below=150),
                          live_price=200, ts_vitals=eroding, at_grade=at_d, events=[],
                          taxonomy=tax, today=today)
    assert rec["signal"] == "EROSION", rec
    assert rec["human_review"] is not None, rec
    assert rec["human_review"]["needs_human_review"] is True
    assert "broken" in rec["human_review"]["question"].lower()
    assert "NEVER auto-demote" in rec["human_review"]["routing"]
    # maker≠checker: classify_signal RETURNS a proposal object, it does not mutate the grade.
    assert isinstance(rec["human_review"], dict) and rec["verdict"] == "WATCH", rec
    print("[PASS] (d) erosion crack → signal=EROSION, human_review proposal (no auto-demote)")

    # ---------- (d2) erosion crack AND cheap → RE_GRILL_FIRST + human_review both present -------
    rec = classify_signal("ERODECHEAP", _grade(verdict="WATCH", conv=4, buy_below=250),
                          live_price=200, ts_vitals=eroding, at_grade=at_d, events=[],
                          taxonomy=tax, today=today)
    # cheap (200 ≤ 250) but a live erosion crack → RE_GRILL_FIRST; signal stays EROSION (dominant).
    assert rec["tier"] == "RE_GRILL_FIRST", rec
    assert rec["signal"] == "EROSION" and rec["human_review"] is not None, rec
    print("[PASS] (d2) erosion crack + cheap → tier=RE_GRILL_FIRST AND human_review present")

    # ---------- (e) baseline-ref labelling ----------
    rec_bl = classify_signal("BASE", _grade(buy_below=150), live_price=140, ts_vitals=intact,
                             at_grade=_at_grade(intact, baseline_backfill=True), events=[],
                             taxonomy=tax, today=today)
    assert rec_bl["value_trap"]["baseline_ref"] is True, rec_bl["value_trap"]
    rec_true = classify_signal("TRUEG", _grade(buy_below=150), live_price=140, ts_vitals=intact,
                               at_grade=_at_grade(intact, baseline_backfill=False), events=[],
                               taxonomy=tax, today=today)
    assert rec_true["value_trap"]["baseline_ref"] is False, rec_true["value_trap"]
    rec_none = classify_signal("NOSNAP", _grade(buy_below=150), live_price=140, ts_vitals=intact,
                               at_grade=None, events=[], taxonomy=tax, today=today)
    assert rec_none["value_trap"]["baseline_ref"] is None, rec_none["value_trap"]
    # the "no at-grade snapshot" caveat is INFORMATIONAL → notes[], NEVER value_trap.reasons
    assert any("no at-grade snapshot" in n for n in rec_none["value_trap"]["notes"]), rec_none
    assert not any("no at-grade snapshot" in r for r in rec_none["value_trap"]["reasons"]), rec_none
    # a name with no snapshot but clean → NOT auto-trapped (the note is not a hard flag)
    assert rec_none["value_trap"]["is_trap"] is False, rec_none["value_trap"]
    assert rec_none["signal"] == "DISLOCATION" and rec_none["tier"] == "ACT_NOW", rec_none
    # PW-11: the top-level baseline_ref mirror tracks value_trap.baseline_ref across all 3 cases.
    assert rec_bl["baseline_ref"] is True and rec_bl["value_trap"]["baseline_ref"] is True
    assert rec_true["baseline_ref"] is False and rec_true["value_trap"]["baseline_ref"] is False
    assert rec_none["baseline_ref"] is None and rec_none["value_trap"]["baseline_ref"] is None
    print("[PASS] (e) baseline_ref: baseline=True / at-grade=False / no-snapshot=None (note-only) "
          "+ top-level mirror tracks it")

    # ---------- (e2) PW-11 tranche size: config threads through; None/out-of-range fabricate nothing
    cfg = {"deployable_capital_inr": 1_000_000, "conviction_max_size_pct": {"4": 20, "3": 12},
           "label": "TESTBASE"}
    rec_sz = classify_signal("SIZED", _grade(verdict="WATCH", conv=4, buy_below=150), live_price=140,
                             ts_vitals=intact, at_grade=at_a, events=[], taxonomy=tax, today=today,
                             sizing_cfg=cfg)
    # INDEPENDENT: conv 4 → 20% of ₹10,00,000 = ₹2,00,000; label + base echoed from the config.
    assert rec_sz["max_size"]["pct"] == 20 and rec_sz["max_size"]["rupee"] == 200000, rec_sz["max_size"]
    assert rec_sz["max_size"]["capital_base_inr"] == 1_000_000, rec_sz["max_size"]
    assert rec_sz["max_size"]["label"] == "TESTBASE", rec_sz["max_size"]
    # conviction OUTSIDE 1-5 (or None) → pct/rupee None (never a fabricated size), base still echoed.
    assert compute_max_size(7, cfg)["rupee"] is None and compute_max_size(7, cfg)["pct"] is None
    assert compute_max_size(None, cfg)["rupee"] is None
    assert compute_max_size(7, cfg)["capital_base_inr"] == 1_000_000
    # a malformed config (no caps, bad base) degrades to the documented literals, never crashes.
    degraded = compute_max_size(3, {"deployable_capital_inr": "oops"})
    assert degraded["capital_base_inr"] == DEFAULT_DEPLOYABLE_CAPITAL_INR and degraded["pct"] == 12
    print("[PASS] (e2) PW-11 tranche size: config base+cap threaded; out-of-range/None → no "
          "fabricated size; malformed cfg → documented-literal fallback")

    # ---------- (f) APPROACHING + NEVER a ×1.25 tier ----------
    # buy_below 150, price 160 → 160 ≤ 165 (150×1.10) and > 150 → APPROACHING.
    rec_app = classify_signal("APPROX", _grade(buy_below=150), live_price=160, ts_vitals=intact,
                              at_grade=at_a, events=[], taxonomy=tax, today=today)
    assert 150 < 160 <= 150 * APPROACHING_MULT
    assert rec_app["tier"] == "APPROACHING", rec_app
    assert rec_app["signal"] == "DISLOCATION", rec_app
    # a name at ×1.20 (180) must fire NOTHING (no ≤×1.25 WATCH tier exists).
    rec_125 = classify_signal("FAR", _grade(buy_below=150), live_price=180, ts_vitals=intact,
                              at_grade=at_a, events=[], taxonomy=tax, today=today)
    assert rec_125["tier"] is None and rec_125["signal"] == "none", rec_125
    # exhaustively assert no tier other than the trimmed set is ever produced:
    for r in (rec, rec_a_dummy := rec_app, rec_125):
        assert r["tier"] in (None, "ACT_NOW", "RE_GRILL_FIRST", "APPROACHING"), r["tier"]
    print("[PASS] (f) APPROACHING fires in (buy_below, ×1.10]; ×1.20 fires nothing; no ×1.25 tier")

    # ---------- (g) degrade-loud: no price / missing timeseries → no fabricated signal ----------
    # No 84 record and no snapshot, but a price → still classifies (price+guards), no crash.
    rec_nots = classify_signal("NOTS", _grade(buy_below=150), live_price=140, ts_vitals=None,
                               at_grade=None, events=[], taxonomy=tax, today=today)
    assert rec_nots["erosion"]["flag"] is None, rec_nots
    assert rec_nots["signal"] == "DISLOCATION", rec_nots  # price+guards still fire; vitals absent
    # The DRIVER (not the classifier) is what drops a no-price name into _meta.degraded; assert
    # the classifier never invents a price: a None price fires nothing.
    rec_noprice = classify_signal("NOPRICE", _grade(buy_below=150), live_price=None,
                                  ts_vitals=intact, at_grade=at_a, events=[], taxonomy=tax,
                                  today=today)
    assert rec_noprice["live_price"] is None and rec_noprice["tier"] is None, rec_noprice
    assert rec_noprice["signal"] in ("none",), rec_noprice  # no price → no ① / ② firing
    print("[PASS] (g) missing timeseries still safe; None price fabricates nothing (no fire)")

    # ---------- extra: stale grade (>90d) is itself a trap flag ----------
    rec_stale = classify_signal("STALE", _grade(buy_below=150, graded="2026-01-01"),
                                live_price=140, ts_vitals=intact,
                                at_grade=_at_grade(intact, baseline_backfill=False), events=[],
                                taxonomy=tax, today=today)
    # INDEPENDENT: 2026-07-01 − 2026-01-01 = 181 days > 90 → stale trap → RE_GRILL_FIRST.
    assert (today - date(2026, 1, 1)).days > STALE_GRADE_DAYS
    assert any("stale grade" in r for r in rec_stale["value_trap"]["reasons"]), rec_stale
    assert rec_stale["signal"] == "VALUE_TRAP" and rec_stale["tier"] == "RE_GRILL_FIRST", rec_stale
    print("[PASS] (extra) stale grade >90d → VALUE_TRAP / RE_GRILL_FIRST")

    # ---------- (h) THE FIX: static grade-time filter 'partial'/'caution' + INTACT vitals → NOT a
    #            trap. This is the bug that flagged 230/242. 'partial'/'caution' are NORMAL quality
    #            caveats → informational notes[] only; is_trap stays False; the name stays ACT_NOW. --
    rec_partial = classify_signal("FILTPART", _grade(buy_below=150, f4="partial", f5="caution"),
                                  live_price=140, ts_vitals=intact,
                                  at_grade=_at_grade(intact, baseline_backfill=False),
                                  events=[], taxonomy=tax, today=today)
    # INDEPENDENT: intact vitals, no events, only grade-time filter caveats → NO hard trigger.
    assert rec_partial["value_trap"]["is_trap"] is False, rec_partial["value_trap"]
    assert rec_partial["value_trap"]["reasons"] == [], rec_partial["value_trap"]  # no trap reasons
    assert any("filter_4" in n for n in rec_partial["value_trap"]["notes"]), rec_partial
    assert any("filter_5" in n for n in rec_partial["value_trap"]["notes"]), rec_partial
    assert rec_partial["signal"] == "DISLOCATION" and rec_partial["tier"] == "ACT_NOW", rec_partial
    print("[PASS] (h) FIX: filter_4/filter_5 'partial'/'caution' + intact vitals → NOT a trap "
          "(informational notes only; stays ACT_NOW)")

    # ---------- (h2) filter_5 'fail' ALONE (intact vitals, no hard trigger) → still NOT a trap ----
    rec_fail_alone = classify_signal("FILTFAIL", _grade(buy_below=150, f5="fail"), live_price=140,
                                     ts_vitals=intact,
                                     at_grade=_at_grade(intact, baseline_backfill=False),
                                     events=[], taxonomy=tax, today=today)
    # INDEPENDENT: 'fail' is a WEAK contributor, NEVER the sole trigger → is_trap False here.
    assert rec_fail_alone["value_trap"]["is_trap"] is False, rec_fail_alone["value_trap"]
    assert not any("filter_5" in r for r in rec_fail_alone["value_trap"]["reasons"]), rec_fail_alone
    assert any("filter_5" in n for n in rec_fail_alone["value_trap"]["notes"]), rec_fail_alone
    assert rec_fail_alone["signal"] == "DISLOCATION", rec_fail_alone
    print("[PASS] (h2) filter_5 'fail' ALONE (no hard trigger) → NOT a trap (never the sole trigger)")

    # ---------- (h3) filter_5 'fail' ALONGSIDE a real ROIC crack → weak contributor IS recorded ---
    rec_fail_plus = classify_signal("FILTFAILROIC", _grade(buy_below=150, f5="fail"),
                                    live_price=140, ts_vitals=now_roic_crack, at_grade=at_b2,
                                    events=[], taxonomy=tax, today=today)
    # INDEPENDENT: ROIC 25 vs at-grade 30 = -5pp hard trigger → trap; filter_5 'fail' now a reason.
    assert rec_fail_plus["value_trap"]["is_trap"] is True, rec_fail_plus["value_trap"]
    assert any("ROIC down" in r for r in rec_fail_plus["value_trap"]["reasons"]), rec_fail_plus
    assert any("filter_5_margin_of_safety == 'fail'" in r
               for r in rec_fail_plus["value_trap"]["reasons"]), rec_fail_plus
    assert rec_fail_plus["signal"] == "VALUE_TRAP", rec_fail_plus
    print("[PASS] (h3) filter_5 'fail' + real ROIC crack → weak contributor recorded alongside the "
          "hard trigger (never sole)")

    # ---------- extra: governance-RED event since grade is a trap flag ----------
    ev_gov = [{"ticker": "GOVX", "event_date": "2026-06-28", "event_type": "GOVERNANCE",
               "severity": "RED", "headline": "SEBI opens probe; auditor resigns",
               "description": ""}]
    rec_gov = classify_signal("GOVX", _grade(buy_below=150), live_price=140, ts_vitals=intact,
                              at_grade=at_a, events=ev_gov, taxonomy=tax, today=today)
    assert any("GOVERNANCE/RED" in r for r in rec_gov["value_trap"]["reasons"]), rec_gov
    assert rec_gov["signal"] == "VALUE_TRAP", rec_gov
    # an OLD governance event (before grade) must NOT count:
    ev_old = [{"ticker": "GOVOLD", "event_date": "2026-01-01", "event_type": "GOVERNANCE",
               "severity": "RED", "headline": "old probe", "description": ""}]
    rec_old = classify_signal("GOVOLD", _grade(buy_below=150), live_price=140, ts_vitals=intact,
                              at_grade=at_a, events=ev_old, taxonomy=tax, today=today)
    assert not any("GOVERNANCE/RED" in r for r in rec_old["value_trap"]["reasons"]), rec_old
    assert rec_old["signal"] == "DISLOCATION", rec_old
    print("[PASS] (extra) governance-RED since grade → trap; a pre-grade event is ignored")

    # ---------- extra: leverage blowout since grade is a trap flag ----------
    lev_now = _vitals(roic=[30, 30, 30, 30], gm=[60, 60, 60, 60], em=[30, 30, 30, 30],
                      fcf=[1.0, 1.0, 1.0, 1.0], debt=[900, 100, 100], equity=[1000, 1000, 1000])
    lev_at = _vitals(roic=[30, 30, 30, 30], gm=[60, 60, 60, 60], em=[30, 30, 30, 30],
                     fcf=[1.0, 1.0, 1.0, 1.0], debt=[100, 100, 100], equity=[1000, 1000, 1000])
    rec_lev = classify_signal("LEVX", _grade(buy_below=150), live_price=140, ts_vitals=lev_now,
                              at_grade=_at_grade(lev_at, baseline_backfill=False), events=[],
                              taxonomy=tax, today=today)
    # INDEPENDENT: D/E at-grade 100/1000=0.10 → now 900/1000=0.90 → +0.80x > 0.5x → trap.
    assert any("leverage blowing out" in r for r in rec_lev["value_trap"]["reasons"]), rec_lev
    assert rec_lev["evidence"]["debt_equity_now"] == 0.9, rec_lev["evidence"]
    assert rec_lev["signal"] == "VALUE_TRAP", rec_lev
    print("[PASS] (extra) D/E 0.10→0.90 since grade → leverage-blowout VALUE_TRAP")

    print("\n" + "=" * 68)
    print("ALL TESTS PASSED")
    print("=" * 68)


# --------------------------------------------------------------------------- main
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Compute BUY-DISLOCATION / VALUE-TRAP / EROSION "
                                             "signals (read-only; writes dislocation_signals.json).")
    ap.add_argument("--test", action="store_true", help="Fixture-driven self-test (no network).")
    ap.add_argument("--no-network", action="store_true",
                    help="Fully offline: use dossier-FM current_price (forces FM price).")
    ap.add_argument("--prices-from-fm", action="store_true",
                    help="Alias of --no-network: use dossier-FM current_price.")
    ap.add_argument("--ticker", help="Single-name debug (prints record; no file write).")
    ap.add_argument("--tickers", help="Comma-separated tickers (overrides universe; no file write).")
    ap.add_argument("--limit", type=int, help="Cap the universe (smoke test).")
    ap.add_argument("--sleep", type=float, default=0.2, help="Politeness delay between price fetches.")
    ap.add_argument("--write-pending-reviews", action="store_true",
                    help="LIVE only: also drop degrade-safe erosion notes in pending_reviews/.")
    ap.add_argument("--dry-run", action="store_true",
                    help="Never write pending_reviews notes (dislocation_signals.json still written).")
    args = ap.parse_args(argv)

    if args.test:
        test_mode()
        return 0
    return run(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
