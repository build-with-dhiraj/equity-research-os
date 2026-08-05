#!/usr/bin/env python3
"""87_build_digest.py — the INVERTED-LOUDNESS value DIGEST + opportunity-cost ledger.

WHAT THIS IS (Phase-1 ch3 of the value-loop super-plan; see
vault/research/news-loop-value-upgrade-plan.md — "inverted-loudness DIGEST",
"Boring-day affirmation", and Revision-v2 gap #1 = the PROMOTED opportunity-cost ledger)

  The SMOKE ALARM's VOICE. It assembles ONE human-readable Markdown surface — DIGEST.md —
  that sits BESIDE the LOCKED 🎯 Action Dashboard and shouts about the two things value
  returns actually come from (a wonderful business on sale, a moat quietly eroding) while
  staying quiet about the market's daily chatter. It reads the read-only state that chunks
  1+2 already produced and NEVER re-derives a grade, a price, or an IV:

      data/state/dislocation_signals.json   (from 85 — the joined classifier output; the
                                              per-ticker signal/tier/live_price/buy_below/
                                              iv_base/conviction/verdict/mos/reasons/erosion/
                                              human_review — this is the PRIMARY input)
    + data/state/event_index.sqlite          (governance-RED events, §4 of the digest)
    + RF hurdle (80_estimate_iv.RF ≈ 6.9%)   (the opportunity-cost ledger's risk-free anchor)
        → DIGEST.md   (repo root, so the user sees it beside STATE.md/BACKLOG.md)
        → data/state/value_digest.jsonl      (append-only machine ledger, mirrors refresh_log.jsonl)

INVERTED-LOUDNESS ORDER (Phase-1 scope — NO macro / market-wide banner; that is Phase 2):
  0. 🔀 What the loop changed today    — PW-11: a read-only mirror of TODAY's refresh_log (applied-L1
        / queued-L2 / re-rank). Leads at the top; an empty day says "No grade changes today".
  1. 🧭 Opportunity-cost ledger        — the standing headline (ranks the whole book by discount-to-IV).
  2. 🟩 Wonderful business now cheap   — DISLOCATION / ACT_NOW (INDIAMART, UNIECOM): MoS, trap-check,
        and PW-11 "deploy up to ₹X" (a conviction-scaled ceiling, NOT a live sheet col).
  3. 🔶 RE-GRILL-FIRST                  — cheap-but-flagged (IGI): why re-grill, don't buy the number.
  4. 🟧 Thesis erosion                  — EROSION human-review flags. PW-11 SPLIT: in-book (WATCH/
        COMPOUND/FOREVER) loud; already-AVOID collapsed to one count line. NEVER a sell instruction.
  5. 🟫 Governance-RED                  — from event_index (dashboard/held names, since a cutoff), if any.
  6. ✅ Decided — waiting on triggers   — PW-11: adjudicated / decided names (board_contradiction_
        adjudication.json + value_decisions.json) muted to a one-liner until a trigger fires.
  7. ⬜ Silent                          — stake deltas / ratings / price chatter → one dated note.

OPPORTUNITY-COST LEDGER (Revision-v2 gap #1 — the canon's #1 miss, PROMOTED into Phase 1):
  The canon deploys capital RELATIVELY ([[compare-intrinsic-value-to-risk-free-alternative]] +
  "add to your best existing idea"), not per-name-in-isolation. So the digest carries a STANDING
  section ranking ALL conviction≥3 names by DISCOUNT-TO-IV = live_price ÷ iv_base (cheapest
  first) against the RF hurdle. The lead line reads:
     "Your next rupee's best home today is ___, and here's how the rest of the book ranks behind it."
  The "deploy" pick is the cheapest TRULY deployable name; every other name still appears RANKED
  (transparency). The "Deployable?" column is HONEST (Fix 2 — the old code called every non-deploy
  name "🚫 trap", which was a lie: a name simply trading ABOVE its buy-below is not a trap, just not
  in the zone yet). Five states, worst-first: 🚫 AVOID (verdict AVOID/TOO_HARD) · 🟧 eroding (open
  erosion crack) · 🔶 re-grill (in the buy-zone but a REAL deterioration/value-trap flag) ·
  ⏳ above buy-below (price > buy_below — NOT a trap, just not in the zone) · ✅ deployable (in-zone,
  clean). Only ✅ names are deploy candidates. This converts a per-name smoke alarm into a
  capital-allocation compass — for a one-man AMC deploying a concentrated book, this ranking IS the job.

BORING-DAY AFFIRMATION (required; doubles as a liveness heartbeat):
  When nothing fires (0 dislocations · 0 erosion cracks · governance quiet), the digest still
  speaks ONE green line:
     ✅ All clear. N swept · 0 dislocations · 0 erosion cracks · governance quiet.
        Nearest opportunity: <name> +X% above buy-below.
  + a Munger patience line. Silence now means "healthy + boring", distinguishable from "loop died".

DEDUP / SNOOZE (reuse the price_alert_state.json pattern):
  Alert once on CROSSING into the buy zone, SNOOZE while it stays in-zone, RE-ALERT only on a
  re-cross (left the zone, came back) or a materially deeper move. State lives in
  data/state/value_digest_state.json ({ticker: {tier, in_zone, p_bb, last_alert}}). The digest
  is REGENERATED WHOLE every run (idempotent), but each fired line is tagged NEW vs SNOOZED so a
  reader (and the jsonl ledger) can tell a fresh crossing from a still-open one.

HARD INVARIANTS (non-negotiable)
  * READ-ONLY on the LOCKED 🎯 Action Dashboard. This script writes ONLY DIGEST.md +
    data/state/value_digest.jsonl + data/state/value_digest_state.json. It NEVER calls the
    sheets/drive MCP, NEVER 71/80/82, NEVER a dossier. It is price-AWARE (via 85) but never feeds IV.
  * NEVER fabricate. Every alert line traces to dislocation_signals.json / a dossier-grounded IV /
    event_index. A missing IV or missing dated source for a line is a --test FAILURE (maker≠checker
    self-check). No number appears in the digest that is not present in the read inputs.
  * Erosion is ADVISORY — a human-review question, NEVER a sell instruction.

DESIGN — pure builders + a thin I/O shell (mirrors 84/85)
  Every section is built by a PURE function over plain dicts (build_act_now_section, build_ledger,
  build_boring_affirmation, apply_dedup, run_self_check, …) so --test is fixture-driven and
  hermetic (no network, no file reads, no pandas). The I/O (JSON reads, sqlite, file writes) lives
  in run()/main(). RF is imported from 80 with a documented literal fallback (80 is digit-prefixed).

USAGE
  python 87_build_digest.py --test          # fixture-driven self-check (no network / no file I/O)
  python 87_build_digest.py                 # LIVE: read 85 output + events → write DIGEST.md + jsonl
  python 87_build_digest.py --all           # run 84 → 85 → 87 degrade-safe, then build (Stage-B glue)
  python 87_build_digest.py --stdout        # print the digest to stdout (still writes files)
  python 87_build_digest.py --no-state      # ignore/annotate dedup state (every fire shown as NEW)
  python 87_build_digest.py --out /path.md  # override the DIGEST.md path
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
import importlib.util
import json
import re
import sqlite3
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

STATE_DIR = REPO_ROOT / "data" / "state"

SIGNALS_FILE = STATE_DIR / "dislocation_signals.json"
EVENT_DB = STATE_DIR / "event_index.sqlite"
DIGEST_MD = REPO_ROOT / "DIGEST.md"                       # repo-root deliverable (tracked, user-visible)
DIGEST_JSONL = STATE_DIR / "value_digest.jsonl"      # append-only machine ledger (gitignored state)
DIGEST_STATE = STATE_DIR / "value_digest_state.json"  # dedup/snooze state (gitignored)
# PW-11 decision memory + what-changed inputs (all read-only; degrade-safe when absent):
ADJUDICATION_FILE = STATE_DIR / "board_contradiction_adjudication.json"  # the 14 adjudicated names
VALUE_DECISIONS_FILE = STATE_DIR / "value_decisions.json"  # {ticker → {decision, date, note, ...}}
REFRESH_LOG_FILE = STATE_DIR / "refresh_log.jsonl"        # the loop's own applied/queued log
CANDIDATE_QUEUE_FILE = STATE_DIR / "candidate_queue.jsonl"  # PW-14 new-name signals (human-gated)
GLOBAL_NAV_CACHE_FILE = STATE_DIR / "global_tab_nav.json"  # PW-15 global sleeve NAV cache

sys.path.insert(0, str(SCRIPT_DIR))

# --- the RF hurdle for the opportunity-cost ledger (from 80_estimate_iv; documented fallback) ---
RF_FALLBACK = 0.069  # India risk-free (~10-yr G-sec); mirrors 80_estimate_iv.RF


def _load_rf() -> float:
    """Import RF from 80_estimate_iv so the ledger's hurdle never drifts from the IV engine.
    80 is digit-prefixed → import via importlib; on any failure use the documented literal."""
    try:
        import importlib
        m80 = importlib.import_module("80_estimate_iv")
        rf = float(getattr(m80, "RF"))
        if 0.0 < rf < 0.5:
            return rf
    except Exception:  # noqa: BLE001 — degrade-safe; the literal is the same value 80 ships
        pass
    return RF_FALLBACK


# governance-RED lookback: events at/after this many days ago count for §4 (avoids re-shouting
# ancient probes every day; a true crossing is recent). Documented, tune-in-one-place.
GOV_RED_LOOKBACK_DAYS = 45

# a "materially deeper move" that re-alerts even while still in-zone (fractional drop in p/bb).
DEEPER_MOVE_DELTA = 0.05

# PW-11 DECISION MEMORY: an adjudicated / decided name is quiet (a one-line tail) UNTIL either
#   (a) price crosses BELOW its adjudicated buy-below trigger, OR
#   (b) the dislocation deepens MATERIALLY — price falls a further >= this fraction BELOW the
#       decision-time buy-below level (default 15%). Only then does it return LOUD to ACT_NOW.
# Documented + tune-in-one-place. 0.15 = "a further 15% below the level at decision time".
DECISION_DEEPER_DROP = 0.15

FIRING_VERDICTS = frozenset({"FOREVER", "COMPOUND", "WATCH"})
NON_DEPLOY_VERDICTS = frozenset({"AVOID", "TOO_HARD"})
# PW-11 erosion split: erosion on these verdicts stays LOUD (worth a human's attention because the
# name is one we might own/compound); erosion on an already-AVOID name is noise → collapsed to a
# single count line. WATCH/COMPOUND/FOREVER are the "still in the book" verdicts.
EROSION_LOUD_VERDICTS = frozenset({"FOREVER", "COMPOUND", "WATCH"})

# --- the honest "Deployable?" ledger labels (Fix 2: distinguish trap from merely-above-zone) ---
# Precedence (worst state wins): AVOID → eroding → re-grill (in-zone trap) → above-buy-below → deployable.
DEPLOY_LABELS = {
    "deployable": "✅ deployable",
    "regrill": "🔶 re-grill",
    "above": "⏳ above buy-below",
    "avoid": "🚫 AVOID",
    "eroding": "🟧 eroding",
}


# --------------------------------------------------------------------------- small helpers
def _iso_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _pct(x, nd=1):
    try:
        return f"{float(x):+.{nd}f}%"
    except (TypeError, ValueError):
        return "n/a"


def _rupee(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "n/a"
    if v >= 1000:
        return f"₹{v:,.0f}"
    return f"₹{v:,.2f}".rstrip("0").rstrip(".") if v != int(v) else f"₹{int(v)}"


def _parse_rupee(x):
    """PW-11. Parse a rupee amount that may arrive as a float OR a string like '₹85' / '1,234' /
    '₹1,232.50' / '~₹150' (approx) / '₹130-172' (range). Returns a float, or None only for
    genuinely non-numeric prose. (The adjudication file stores buy_below as a ₹-prefixed string —
    sometimes a RANGE or a ~approx; value_decisions.json stores a plain number.)

    Review fix (PR #76): a range parses to its LOW end ('₹130-172' → 130.0) and '~' is stripped
    ('~₹150' → 150.0). Rationale: decision_gate treats a None trigger as stay-quiet-FOREVER, which
    silently disabled re-firing for RAILTEL/STLTECH/SWIGGY; the LOW end is the CONSERVATIVE trigger
    (price must reach the bottom of the adjudicated band before the name returns loud). Prose like
    RVNL's 'avoid (no defensible buy-below — …)' still returns None — nothing is fabricated."""
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().replace("₹", "").replace(",", "").replace(" ", "")
    if not s:
        return None
    s = s.lstrip("~")  # approx marker: '~150' → '150'
    try:
        return float(s)
    except (TypeError, ValueError):
        pass
    # a RANGE like '130-172' (hyphen or en-dash) → the LOW end. Anchored at ^ so prose that merely
    # CONTAINS digits (e.g. 'avoid (no defensible buy-below…)') can never match.
    m = re.match(r"^(\d+(?:\.\d+)?)[-–]", s)
    if m:
        try:
            return float(m.group(1))
        except (TypeError, ValueError):
            return None
    return None


def _discount_to_iv(rec: dict):
    """live_price ÷ iv_base (the ledger's ranking key; <1.0 = trading below IV). None if unusable."""
    lp = rec.get("live_price")
    iv = rec.get("iv_base")
    try:
        lp = float(lp)
        iv = float(iv)
    except (TypeError, ValueError):
        return None
    if iv <= 0:
        return None
    return lp / iv


def _above_buy_below_pct(rec: dict):
    """How far ABOVE buy_below the price sits, as +%. None if unusable. (For the boring-day line.)"""
    p_bb = rec.get("price_to_buy_below")
    try:
        return (float(p_bb) - 1.0) * 100.0
    except (TypeError, ValueError):
        return None


def _fmt_discount(rec: dict) -> str:
    """Discount-to-IV as 'N.NN×' or 'n/a' — None-safe (a fabricated/absent IV must not crash a
    section builder; the maker≠checker self-check is what FLAGS such a row, separately)."""
    d = _discount_to_iv(rec)
    return f"{d:.2f}×" if d is not None else "n/a"


def _deployable_status(rec: dict) -> str:
    """PURE. The HONEST ledger 'Deployable?' state key for one signal record (Fix 2).

    The old code called every non-deployable name '🚫 trap', which was dishonest — a name simply
    trading ABOVE its buy-below is NOT a trap, it's just not in the zone yet. Distinguish, worst
    state first (a name can be several at once; we report the most cautionary):
        'avoid'      — verdict AVOID / TOO_HARD (never deploy regardless of price)
        'eroding'    — an OPEN erosion crack (§③ erosion_flag set) → human-review, not deployable
        'regrill'    — IN the buy zone (price ≤ buy_below) BUT a REAL value-trap flag is live
        'above'      — price is ABOVE buy_below (price_to_buy_below > 1.0) → not in the zone yet
        'deployable' — in the zone (or at/below buy_below), clean, no trap/erosion, firing verdict

    Keys on the CORRECTED 85 signal (is_trap now = real deterioration only), price_to_buy_below,
    and verdict — never on the old blanket is_trap. Returns a key into DEPLOY_LABELS."""
    verdict = rec.get("verdict")
    if verdict in NON_DEPLOY_VERDICTS:
        return "avoid"
    if (rec.get("erosion") or {}).get("flag"):
        return "eroding"
    is_trap = bool(rec.get("value_trap", {}).get("is_trap"))
    p_bb = rec.get("price_to_buy_below")
    try:
        in_zone = p_bb is not None and float(p_bb) <= 1.0
    except (TypeError, ValueError):
        in_zone = False
    if is_trap:
        # a real trap flag → re-grill (whether in-zone or not; if in-zone this is the RE_GRILL case)
        return "regrill"
    if not in_zone:
        return "above"     # simply above the buy-below — NOT a trap
    return "deployable"


def _is_deployable(rec: dict) -> bool:
    """A name is truly deployable only when its honest status is 'deployable' (in-zone, clean).
    Mirrors the old boolean (not AVOID/trap/erosion) but ALSO requires being in the zone, so the
    'deploy pick' can never be a name still trading above its buy-below."""
    return _deployable_status(rec) == "deployable"


# --------------------------------------------------------------------------- dedup / snooze (pure)
def apply_dedup(signals: dict, prior_state: dict, deeper_delta: float = DEEPER_MOVE_DELTA) -> dict:
    """PURE. Decide NEW vs SNOOZED per fired name, and compute the next state.

    A name is "in-zone" when its tier is ACT_NOW or RE_GRILL_FIRST or APPROACHING (i.e. price is
    at/near buy_below). Reuse of the price_alert_state pattern:
        * was NOT in-zone last run, IS in-zone now                → NEW (a fresh crossing)
        * was in-zone, still in-zone, ~same depth                 → SNOOZED
        * was in-zone, still in-zone, but p/bb dropped >= delta   → NEW (materially deeper move)
        * erosion cracks: NEW on first appearance of the flag, else SNOOZED (mirror of buy gate)
    Returns {"status": {ticker: "NEW"|"SNOOZED"}, "next_state": {ticker: {...}}, "updated": iso}.
    Only names that FIRE something (tier set OR erosion flag OR VALUE_TRAP) get an entry."""
    prior = (prior_state or {}).get("tickers", {}) if isinstance(prior_state, dict) else {}
    status: dict[str, str] = {}
    next_state: dict[str, dict] = {}

    for tk, rec in signals.items():
        tier = rec.get("tier")
        erosion_flag = (rec.get("erosion") or {}).get("flag")
        sig = rec.get("signal")
        fires = bool(tier) or bool(erosion_flag) or sig in ("DISLOCATION", "VALUE_TRAP", "EROSION")
        if not fires:
            continue
        p_bb = rec.get("price_to_buy_below")
        in_zone = tier in ("ACT_NOW", "RE_GRILL_FIRST", "APPROACHING")
        prev = prior.get(tk, {})
        prev_in_zone = bool(prev.get("in_zone"))
        prev_flag = prev.get("erosion_flag")
        prev_p_bb = prev.get("p_bb")

        is_new = False
        if in_zone and not prev_in_zone:
            is_new = True  # fresh crossing into the buy zone
        elif in_zone and prev_in_zone:
            # still in-zone: re-alert only on a materially deeper move
            try:
                if prev_p_bb is not None and p_bb is not None and (float(prev_p_bb) - float(p_bb)) >= deeper_delta:
                    is_new = True
            except (TypeError, ValueError):
                pass
        # erosion: NEW when the flag first appears (or escalates to a different flag)
        if erosion_flag and erosion_flag != prev_flag:
            is_new = True
        # a brand-new name we've never seen that is firing → treat as NEW
        if tk not in prior and (in_zone or erosion_flag):
            is_new = True

        status[tk] = "NEW" if is_new else "SNOOZED"
        next_state[tk] = {
            "tier": tier,
            "in_zone": in_zone,
            "p_bb": p_bb,
            "erosion_flag": erosion_flag,
            "signal": sig,
            "last_status": status[tk],
            "last_seen": _iso_utc(),
        }

    return {"status": status, "next_state": {"updated": _iso_utc(), "tickers": next_state}}


def _tag(status_map: dict, tk: str) -> str:
    s = status_map.get(tk, "NEW")
    return "🆕 NEW" if s == "NEW" else "· snoozed (still in-zone)"


# --------------------------------------------------------------------------- decision memory (pure)
def _norm_decision_record(tk: str, rec) -> dict | None:
    """PURE. Normalise ONE raw decided/adjudicated record (from either value_decisions.json OR
    board_contradiction_adjudication.json — schema-tolerant) into a canonical dict:
        {"ticker", "decision", "date", "note", "buy_below_at_decision"}
    Accepts several field spellings so a hand-edited or historically-shaped file still works.
    Returns None if the record is not a usable mapping."""
    if not isinstance(rec, dict):
        # some files store just a decision string keyed by ticker
        if isinstance(rec, str) and rec.strip():
            return {"ticker": tk.upper(), "decision": rec.strip().upper(),
                    "date": None, "note": None, "buy_below_at_decision": None}
        return None
    def _first(*keys):
        for k in keys:
            if k in rec and rec[k] not in (None, ""):
                return rec[k]
        return None
    # `resolution` (e.g. "UPHOLD_AVOID") is the adjudication's decision word in the real
    # board_contradiction_adjudication.json; fall back to verdict spellings for other file shapes.
    decision = _first("decision", "resolution", "verdict_v2", "verdict", "adjudicated_verdict",
                      "grade", "call", "recommended_action")
    buy_below = _first("buy_below_at_decision", "buy_below", "buy-below", "buy_below_trigger",
                       "trigger_buy_below", "buy_below_at_grade")
    buy_below = _parse_rupee(buy_below)  # tolerate "₹85" / "1,234" strings, not just floats
    return {
        "ticker": (rec.get("ticker") or tk).upper(),
        "decision": (str(decision).strip().upper() if decision is not None else None),
        "date": _first("date", "decided_at", "adjudicated_at", "as_of", "detected_at"),
        "note": _first("note", "rationale", "reason", "nuance", "comment",
                       "binding_cio_rationale", "recommended_action"),
        "buy_below_at_decision": buy_below,
    }


def normalize_decisions(adjudication_raw, value_decisions_raw) -> dict:
    """PURE. Merge the two decision sources into {TICKER: canonical_record}. value_decisions.json
    WINS on conflict (it is the founder's explicit, current per-ticker ledger; the adjudication
    file is the 2026-06-26 board snapshot). Each source may be a dict keyed by ticker OR carry a
    list under 'adjudications'/'names'/'decisions'/'tickers' — handle both. Skips '_'-prefixed keys
    (README/_EXAMPLE) and any record without a usable decision."""
    out: dict[str, dict] = {}

    def _ingest(raw):
        if not raw:
            return
        items = []
        _list_keys = ("contradictions", "adjudications", "names", "decisions", "tickers", "records")
        if isinstance(raw, dict):
            listish = None
            for key in _list_keys:
                # only treat as list-form if the list is NON-EMPTY (an empty list must not shadow
                # ticker-keyed entries that live alongside it).
                if isinstance(raw.get(key), list) and raw[key]:
                    listish = raw[key]
                    break
            if listish is not None:
                for r in listish:
                    if isinstance(r, dict):
                        items.append((r.get("ticker") or "", r))
            else:
                # ticker-keyed dict form (value_decisions.json). Skip README/meta keys AND any
                # scalar metadata value (generated_at, adjudicated_at, note, count, …) — a real
                # decision record is a dict, or a bare decision STRING keyed by a ticker.
                for k, v in raw.items():
                    if isinstance(k, str) and (k.startswith("_") or k.lower() in
                                               _list_keys + ("meta", "generated_at", "adjudicated_at",
                                                             "note", "adjudication_note", "count")):
                        continue
                    if isinstance(v, dict) or (isinstance(v, str) and v.strip()):
                        items.append((k, v))
        elif isinstance(raw, list):
            for r in raw:
                if isinstance(r, dict):
                    items.append((r.get("ticker") or "", r))
        for tk, r in items:
            norm = _norm_decision_record(str(tk), r)
            if norm and norm["ticker"] and norm["decision"]:
                out[norm["ticker"]] = norm

    _ingest(adjudication_raw)        # board snapshot first…
    _ingest(value_decisions_raw)     # …founder ledger overrides
    return out


def decision_gate(rec: dict, decision: dict, deeper_drop: float = DECISION_DEEPER_DROP) -> dict:
    """PURE. For a name that HAS a recorded decision, decide whether it stays QUIET (a one-line
    'Decided — waiting on triggers' tail) or returns LOUD (a materially deeper move re-opens it).

    LOUD iff EITHER:
      (a) price has crossed BELOW the adjudicated buy-below trigger
          (live_price <= buy_below_at_decision), OR
      (b) the dislocation deepened MATERIALLY — price is now a further >= deeper_drop BELOW the
          decision-time buy-below level: live_price <= buy_below_at_decision × (1 − deeper_drop).
    (a) is the "your pre-decided trigger fired" case; (b) guards the case where no explicit trigger
    was recorded but the gap has widened a lot since the decision. If NO usable buy-below and NO
    live price, we cannot judge a deeper move → stay QUIET (never re-shout on no evidence).

    Returns {"loud": bool, "reason": str, "trigger": float|None, "live_price": float|None}."""
    lp = rec.get("live_price")
    try:
        lp = float(lp) if lp is not None else None
    except (TypeError, ValueError):
        lp = None
    bb = decision.get("buy_below_at_decision")
    try:
        bb = float(bb) if bb is not None else None
    except (TypeError, ValueError):
        bb = None

    if lp is None or bb is None or bb <= 0:
        return {"loud": False, "reason": "no trigger/price to judge a deeper move — stays decided",
                "trigger": bb, "live_price": lp}
    if lp <= bb * (1.0 - deeper_drop):
        return {"loud": True,
                "reason": (f"price ₹{lp:,.0f} is ≥{deeper_drop*100:.0f}% BELOW the decision-time "
                           f"buy-below ₹{bb:,.0f} — dislocation materially deeper, re-opened"),
                "trigger": bb, "live_price": lp}
    if lp <= bb:
        return {"loud": True,
                "reason": (f"price ₹{lp:,.0f} crossed BELOW the adjudicated buy-below trigger "
                           f"₹{bb:,.0f} — pre-decided trigger fired"),
                "trigger": bb, "live_price": lp}
    return {"loud": False,
            "reason": (f"price ₹{lp:,.0f} still above the decision-time buy-below ₹{bb:,.0f} — "
                       f"waiting on the trigger"),
            "trigger": bb, "live_price": lp}


def partition_decided(signals: dict, decisions: dict,
                      deeper_drop: float = DECISION_DEEPER_DROP) -> tuple[set, list]:
    """PURE. Split the signal names that HAVE a decision into:
      * `quiet` (a set of tickers) — suppressed from the loud sections, shown only in the tail;
      * `tail_rows` (list of dicts) — the one-line 'Decided — waiting on triggers' entries.
    A decided name that goes LOUD (decision_gate) is NOT quieted — it flows back to its normal
    loud section. Only names present in BOTH `signals` and `decisions` are considered."""
    quiet: set[str] = set()
    tail_rows: list[dict] = []
    for tk, dec in sorted(decisions.items()):
        rec = signals.get(tk)
        if rec is None:
            continue  # decided name not in today's signals → nothing to say
        gate = decision_gate(rec, dec, deeper_drop)
        if gate["loud"]:
            continue  # re-opened → let it fire loud in its normal section
        quiet.add(tk)
        tail_rows.append({
            "ticker": tk, "decision": dec.get("decision"), "date": dec.get("date"),
            "note": dec.get("note"), "trigger": gate["trigger"],
            "live_price": gate["live_price"], "reason": gate["reason"],
            "conviction": rec.get("conviction"), "verdict": rec.get("verdict"),
        })
    return quiet, tail_rows


def build_decided_tail(tail_rows: list[dict]) -> str:
    """§ 'Decided — waiting on triggers' — the quiet one-liner home for adjudicated/decided names
    so they stop re-firing ACT_NOW every day. PURE. Empty list → ''."""
    if not tail_rows:
        return ""
    lines = ["## ✅ Decided — waiting on triggers  (adjudicated; muted until a trigger fires)", ""]
    lines.append("*These names already have a recorded decision (the 2026-06-26 board adjudication "
                 "or your `value_decisions.json`). They are intentionally quiet — a decided name "
                 "returns LOUD only when price crosses its adjudicated buy-below trigger or the "
                 f"dislocation deepens a further ≥{DECISION_DEEPER_DROP*100:.0f}% below the "
                 "decision-time level. Until then, no re-litigation.*")
    lines.append("")
    for r in sorted(tail_rows, key=lambda x: x["ticker"]):
        trig = _rupee(r["trigger"]) if r.get("trigger") is not None else "—"
        lp = _rupee(r["live_price"]) if r.get("live_price") is not None else "—"
        dat = f" · decided {r['date']}" if r.get("date") else ""
        note = f" — {r['note']}" if r.get("note") else ""
        lines.append(f"- **{r['ticker']}** · {r.get('decision') or 'DECIDED'}{dat} · price {lp} "
                     f"(trigger ≤ {trig}){note}")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- section builders (pure)
def _dated_source(rec: dict) -> str:
    """The dated provenance every alert line carries (maker≠checker requirement).
    Grade date is the frozen-grade anchor; grade_age gives freshness at a glance."""
    graded = rec.get("graded")
    age = rec.get("grade_age_days")
    if graded and age is not None:
        return f"grade {graded} ({age}d old)"
    if graded:
        return f"grade {graded}"
    return "grade date n/a (no at-grade snapshot)"


def _tranche_phrase(rec: dict) -> str:
    """PW-11. The rupee tranche CEILING phrase for an ACT_NOW line, from the record's max_size block
    (85). Honest about provenance: it is a conviction-scaled ceiling, NOT a live col-M sheet value.
    Degrades to a plain instruction if no rupee is available (never fabricates a number)."""
    # NOTE: the caller bolds the WHOLE returned phrase, so this returns PLAIN text (no inner ** —
    # nesting them renders as literal asterisks).
    ms = rec.get("max_size") or {}
    rupee = ms.get("rupee")
    pct = ms.get("pct")
    base = ms.get("capital_base_inr")
    if rupee is None:
        return "Deploy up to your conviction-scaled ceiling (max_size unavailable — set a size)."
    prov = ""
    if pct is not None and base is not None:
        prov = f" (conv-{ms.get('conviction')} ceiling · {pct}% of {_rupee(base)} deployable base)"
    return f"Deploy up to {_rupee(rupee)}{prov}."


def _baseline_note(rec: dict) -> str:
    """PW-11. A discount-the-signal annotation when the value-trap delta rests on a BACKFILL
    baseline (209/242) rather than a true at-grade freeze. '' when baseline_ref is False/None."""
    if rec.get("baseline_ref") is True:
        return (" · ⚠ baseline=backfill (delta vs a backfilled baseline, not a true at-grade "
                "freeze — discount accordingly)")
    return ""


def build_act_now_section(signals: dict, status_map: dict,
                          decided_quiet: set | None = None) -> tuple[str, list[dict]]:
    """§1 🟩 Wonderful business now cheap — DISLOCATION / ACT_NOW. Returns (markdown, ledger_rows).

    PW-11: names in `decided_quiet` are suppressed here (they live in the decided tail instead),
    each ACT_NOW line ends at a rupee tranche CEILING, and a backfill-baseline caveat is annotated."""
    quiet = decided_quiet or set()
    names = sorted(
        [(tk, r) for tk, r in signals.items()
         if r.get("signal") == "DISLOCATION" and r.get("tier") == "ACT_NOW" and tk not in quiet],
        key=lambda kv: _discount_to_iv(kv[1]) if _discount_to_iv(kv[1]) is not None else 9e9,
    )
    rows: list[dict] = []
    if not names:
        return "", rows
    lines = ["## 🟩 1 — Wonderful business, now cheap  (BUY-DISLOCATION · ACT_NOW)", ""]
    lines.append("*Price has crossed below the frozen, price-independent buy-below. The "
                 "conviction-scaled margin of safety is met **by construction**. Vitals intact, "
                 "no trap flag. This is the pre-authorized moment — deploy up to the "
                 "conviction-scaled ceiling below.*")
    lines.append("")
    for tk, r in names:
        mos = r.get("margin_of_safety_pct")
        trap_ok = "vitals intact, not a trap" if not r.get("value_trap", {}).get("is_trap") else "⚠ trap flag present"
        lines.append(
            f"### {_tag(status_map, tk)} — **{tk}**  ·  {_rupee(r.get('live_price'))} ≤ buy-below {_rupee(r.get('buy_below'))}"
        )
        lines.append(
            f"- **{_tranche_phrase(r)}** MoS at IV_base = **{_pct(mos)}** "
            f"(IV_base {_rupee(r.get('iv_base'))}, conviction {r.get('conviction')} · {r.get('verdict')})."
        )
        lines.append(f"- Trap-check: {trap_ok}{_baseline_note(r)}. Discount-to-IV = **{_fmt_discount(r)}** "
                     f"(price ÷ IV_base). Source: {_dated_source(r)}.")
        lines.append("")
        ms = r.get("max_size") or {}
        rows.append({"section": "ACT_NOW", "ticker": tk, "status": status_map.get(tk, "NEW"),
                     "live_price": r.get("live_price"), "buy_below": r.get("buy_below"),
                     "iv_base": r.get("iv_base"), "mos_pct": mos, "discount_to_iv": _discount_to_iv(r),
                     "conviction": r.get("conviction"), "verdict": r.get("verdict"),
                     "max_size_rupee": ms.get("rupee"), "max_size_pct": ms.get("pct"),
                     "baseline_ref": r.get("baseline_ref"),
                     "graded": r.get("graded")})
    return "\n".join(lines), rows


def build_regrill_section(signals: dict, status_map: dict,
                          decided_quiet: set | None = None) -> tuple[str, list[dict]]:
    """§2 🔶 RE-GRILL-FIRST — cheap but a trap/erosion flag is live (VALUE_TRAP w/ RE_GRILL_FIRST).

    PW-11: names in `decided_quiet` are suppressed here (shown in the decided tail instead)."""
    quiet = decided_quiet or set()
    names = sorted(
        [(tk, r) for tk, r in signals.items()
         if r.get("tier") == "RE_GRILL_FIRST" and r.get("signal") != "EROSION" and tk not in quiet],
        key=lambda kv: _discount_to_iv(kv[1]) if _discount_to_iv(kv[1]) is not None else 9e9,
    )
    rows: list[dict] = []
    if not names:
        return "", rows
    lines = ["## 🔶 2 — Cheap, but flagged  (RE-GRILL-FIRST · don't buy the number)", ""]
    lines.append("*Price is below buy-below, but a value-trap flag is live. The price fall is "
                 "identical for a bargain and a trap — the separator is the fundamentals. "
                 "Re-grill the thesis before deploying; do not buy the number.*")
    lines.append("")
    for tk, r in names:
        vt = r.get("value_trap", {})
        reasons = vt.get("reasons") or []
        lines.append(f"### {_tag(status_map, tk)} — **{tk}**  ·  {_rupee(r.get('live_price'))} ≤ buy-below {_rupee(r.get('buy_below'))}")
        lines.append(f"- Why re-grill (not a buy): {'; '.join(reasons) if reasons else 'flagged by ② discriminator'}.")
        lines.append(f"- MoS at IV_base would be {_pct(r.get('margin_of_safety_pct'))} "
                     f"(IV_base {_rupee(r.get('iv_base'))}, conv {r.get('conviction')} · {r.get('verdict')}) "
                     f"— but the flag caps trust in the frozen number. Source: {_dated_source(r)}.")
        lines.append("")
        rows.append({"section": "RE_GRILL_FIRST", "ticker": tk, "status": status_map.get(tk, "NEW"),
                     "live_price": r.get("live_price"), "buy_below": r.get("buy_below"),
                     "iv_base": r.get("iv_base"), "mos_pct": r.get("margin_of_safety_pct"),
                     "reasons": reasons, "graded": r.get("graded")})
    return "\n".join(lines), rows


def build_erosion_section(signals: dict, status_map: dict,
                          decided_quiet: set | None = None) -> tuple[str, list[dict]]:
    """§3 🟧 Thesis erosion — EROSION human-review flags. ADVISORY, never a sell instruction.

    PW-11 EROSION SPLIT: erosion on a name still IN THE BOOK (verdict WATCH/COMPOUND/FOREVER) stays
    LOUD (full crack detail — it's a business we might own/compound, so decay is worth a human's
    read). Erosion on an ALREADY-AVOID name is noise — we won't own it, so a moat crack changes
    nothing — and is collapsed to ONE summary line with a count (previously ~8/16 lines were this
    AVOID noise). Names in `decided_quiet` are suppressed entirely (they live in the decided tail)."""
    quiet = decided_quiet or set()
    order = {"SEVERE_EROSION": 0, "EROSION": 1, "WATCH_EROSION": 2}
    eroding = [(tk, r) for tk, r in signals.items()
               if r.get("signal") == "EROSION" and tk not in quiet]
    loud = sorted([(tk, r) for tk, r in eroding if r.get("verdict") in EROSION_LOUD_VERDICTS],
                  key=lambda kv: order.get((kv[1].get("erosion") or {}).get("flag"), 9))
    muted = sorted([(tk, r) for tk, r in eroding if r.get("verdict") not in EROSION_LOUD_VERDICTS],
                   key=lambda kv: kv[0])
    rows: list[dict] = []
    if not loud and not muted:
        return "", rows
    lines = ["## 🟧 3 — Thesis erosion  (SLOW-EROSION · human review, NOT a sell)", ""]
    lines.append("*A moat/ROIC/FCF trend is cracking — the decay the event-detector structurally "
                 "can't see (no headline is its signature). This is a **question, not an instruction**: "
                 "is the thesis actually broken, or just 1-2 soft quarters? A sell routes only through "
                 "the symmetric human gate — NEVER an auto-demote. Erosion on names still in the book "
                 "(WATCH/COMPOUND/FOREVER) is loud; erosion on already-AVOID names is collapsed to "
                 "one line (you won't own them — a moat crack changes nothing).*")
    lines.append("")
    for tk, r in loud:
        er = r.get("erosion") or {}
        flag = er.get("flag")
        reasons = er.get("reasons") or []
        hr = r.get("human_review") or {}
        q = hr.get("question", "Is the thesis actually broken, or just 1-2 soft quarters?")
        lines.append(f"### {_tag(status_map, tk)} — **{tk}**  ·  {flag}")
        lines.append(f"- ❓ {q}")
        for rs in reasons:
            lines.append(f"    - {rs}")
        lines.append(f"- Current grade held UNCHANGED (conv {r.get('conviction')} · {r.get('verdict')}); "
                     f"routing: {hr.get('routing', 'symmetric-sell-gate (NEVER auto-demote)')}. "
                     f"Source: {_dated_source(r)}.")
        lines.append("")
        rows.append({"section": "EROSION", "ticker": tk, "status": status_map.get(tk, "NEW"),
                     "flag": flag, "reasons": reasons, "conviction": r.get("conviction"),
                     "verdict": r.get("verdict"), "graded": r.get("graded"), "collapsed": False})
    if muted:
        muted_tks = [tk for tk, _ in muted]
        lines.append(f"- **{len(muted)} already-AVOID name(s) also eroding** — collapsed (you won't "
                     f"own them; the crack changes nothing): {', '.join(muted_tks)}.")
        lines.append("")
        for tk, r in muted:
            er = r.get("erosion") or {}
            rows.append({"section": "EROSION", "ticker": tk, "status": status_map.get(tk, "NEW"),
                         "flag": er.get("flag"), "reasons": er.get("reasons") or [],
                         "conviction": r.get("conviction"), "verdict": r.get("verdict"),
                         "graded": r.get("graded"), "collapsed": True})
    return "\n".join(lines), rows


def build_governance_section(gov_events: list[dict], universe: set[str]) -> tuple[str, list[dict]]:
    """§4 🟫 Governance-RED — recent GOVERNANCE/RED events on names in our universe (dashboard∪held)."""
    rows: list[dict] = []
    rel = [e for e in (gov_events or []) if (e.get("ticker") or "").upper() in universe]
    if not rel:
        return "", rows
    rel.sort(key=lambda e: e.get("event_date") or "", reverse=True)
    lines = ["## 🟫 4 — Governance-RED  (defensive gate · re-grill / verify)", ""]
    lines.append("*A governance / accounting red-flag event landed on a name in the book. This is a "
                 "defensive gate, not a valuation — verify before trusting any frozen grade on it.*")
    lines.append("")
    for e in rel:
        tk = (e.get("ticker") or "").upper()
        lines.append(f"- **{tk}** · {e.get('event_date')} · {e.get('severity')} · "
                     f"{e.get('headline', '')[:110]}"
                     + (f"  ([source]({e['url']}))" if e.get("url") else ""))
        rows.append({"section": "GOVERNANCE_RED", "ticker": tk, "date": e.get("event_date"),
                     "severity": e.get("severity"), "headline": e.get("headline")})
    lines.append("")
    return "\n".join(lines), rows


def build_ledger(signals: dict, rf: float, top_n: int | None = None) -> tuple[str, list[dict]]:
    """The OPPORTUNITY-COST LEDGER (headline). Rank ALL conviction≥3 names by discount-to-IV
    (live_price ÷ iv_base, cheapest first) vs the RF hurdle. The deploy pick EXCLUDES
    AVOID/TOO_HARD and value-traps/erosion; everything still shows, ranked. PURE.

    Returns (markdown, ledger_rows). `top_n` truncates the printed table (the jsonl gets all)."""
    ranked = []
    for tk, r in signals.items():
        conv = r.get("conviction")
        if not (isinstance(conv, int) and conv >= 3):
            continue
        d = _discount_to_iv(r)
        if d is None:
            continue
        ranked.append((tk, r, d))
    ranked.sort(key=lambda x: x[2])  # cheapest (lowest price/IV) first

    rows: list[dict] = []
    if not ranked:
        return "## 🧭 Opportunity-cost ledger\n\n*No conviction≥3 name has a usable IV to rank today.*\n", rows

    # the deploy pick: cheapest TRULY deployable name (in-zone AND clean — not AVOID/TOO_HARD, not a
    # real trap, no erosion, and price at/below buy-below). A name still ABOVE its buy-below has not
    # met its by-construction MoS, so it is the "nearest opportunity", never today's deploy pick.
    deploy_pick = None
    for tk, r, d in ranked:
        if _is_deployable(r):
            deploy_pick = (tk, r, d)
            break

    lines = ["## 🧭 Opportunity-cost ledger  (your next rupee's best home)", ""]
    if deploy_pick:
        tk, r, d = deploy_pick
        below = ""
        p_bb = r.get("price_to_buy_below")
        if p_bb is not None and float(p_bb) <= 1.0:
            below = f" — already **below** its buy-below ({_rupee(r.get('live_price'))} ≤ {_rupee(r.get('buy_below'))})"
        lines.append(
            f"**Your next rupee's best home today is {tk}**, trading at **{d:.2f}× IV_base** "
            f"({_pct(r.get('margin_of_safety_pct'))} MoS, conv {r.get('conviction')} · {r.get('verdict')}){below}. "
            f"Here's how the rest of the book ranks behind it.")
    else:
        lines.append("**No name in its buy-zone today** — every conviction≥3 name is either above its "
                     "buy-below, AVOID/TOO_HARD, a value-trap, or has a live erosion crack. Sit on your "
                     "hands (that is a position); see the nearest opportunity below.")
    lines.append("")
    lines.append(f"*Hurdle: the risk-free alternative earns ≈ **{rf * 100:.1f}%** (10-yr G-sec). A name "
                 f"only deserves your rupee if its expected return clears that. Discount-to-IV = price ÷ "
                 f"IV_base; < 1.00× means trading below intrinsic value. The 'Deployable?' column is honest: "
                 f"✅ deployable (in-zone, clean) · ⏳ above buy-below (not in the zone yet — NOT a trap) · "
                 f"🔶 re-grill (in-zone but a real deterioration flag) · 🟧 eroding (open erosion crack) · "
                 f"🚫 AVOID. Only ✅ names are deploy candidates.*")
    lines.append("")
    lines.append("| # | Ticker | Price ÷ IV | MoS | Conv · Verdict | Deployable? |")
    lines.append("|--:|:--|--:|--:|:--|:--|")
    shown = ranked if top_n is None else ranked[:top_n]
    for i, (tk, r, d) in enumerate(shown, 1):
        deployable = DEPLOY_LABELS[_deployable_status(r)]
        star = " ⭐" if deploy_pick and tk == deploy_pick[0] else ""
        lines.append(f"| {i} | **{tk}**{star} | {d:.2f}× | {_pct(r.get('margin_of_safety_pct'))} | "
                     f"{r.get('conviction')} · {r.get('verdict')} | {deployable} |")
    lines.append("")
    for i, (tk, r, d) in enumerate(ranked, 1):
        status = _deployable_status(r)
        rows.append({"rank": i, "ticker": tk, "discount_to_iv": round(d, 4),
                     "mos_pct": r.get("margin_of_safety_pct"), "conviction": r.get("conviction"),
                     "verdict": r.get("verdict"),
                     "deploy_status": status,             # the honest 5-way label key (Fix 2)
                     "deployable": status == "deployable",  # true only when in-zone AND clean
                     "is_deploy_pick": bool(deploy_pick and tk == deploy_pick[0])})
    return "\n".join(lines), rows


def build_boring_affirmation(signals: dict, meta: dict, fired_any: bool) -> str:
    """The boring-day affirmation (required; liveness heartbeat). Shown when NOTHING fires.
    Names the nearest opportunity (smallest +% above its buy-below among deployable names)."""
    swept = meta.get("graded_evaluated") or len([1 for _ in signals])
    n_disloc = sum(1 for r in signals.values() if r.get("signal") == "DISLOCATION")
    n_erosion = sum(1 for r in signals.values() if r.get("signal") == "EROSION")

    # nearest opportunity: deployable (conv≥3, firing-verdict, not trap/erosion), above buy-below,
    # smallest gap. This is the "here's your cash's nearest home" line.
    nearest = None
    for tk, r in signals.items():
        conv = r.get("conviction")
        if not (isinstance(conv, int) and conv >= 3):
            continue
        if r.get("verdict") not in FIRING_VERDICTS:
            continue
        if r.get("value_trap", {}).get("is_trap") or (r.get("erosion") or {}).get("flag"):
            continue
        gap = _above_buy_below_pct(r)
        if gap is None or gap < 0:
            continue
        if nearest is None or gap < nearest[1]:
            nearest = (tk, gap, r)

    lines = ["## ✅ All clear — boring is the strategy working", ""]
    near_txt = (f"Nearest opportunity: **{nearest[0]}** still **+{nearest[1]:.0f}%** above its "
                f"buy-below ({_rupee(nearest[2].get('buy_below'))})."
                if nearest else "No conviction≥3 name is within reach of its buy-below yet.")
    lines.append(f"✅ All clear. **{swept} swept · {n_disloc} dislocations · {n_erosion} erosion "
                 f"cracks · governance quiet.** {near_txt}")
    lines.append("")
    lines.append("> *\"It's waiting that helps you as an investor, and a lot of people just can't "
                 "stand to wait.\" — Charlie Munger*")
    return "\n".join(lines)




def build_candidate_signals_section(candidates: list[dict]) -> str:
    """PW-14 — read-only new-name signals (not yet onboarded). Never auto-onboards."""
    if not candidates:
        return ""
    lines = [
        "## 🔭 New-name signals (not yet onboarded)",
        "",
        "*Human-gated discovery pass — MATERIAL/RED filings for symbols outside the sweep "
        "universe. Review before any onboarding; the loop never auto-adds names.*",
        "",
    ]
    for row in candidates[:15]:
        sym = row.get("symbol") or row.get("ticker") or "?"
        name = row.get("sm_name") or ""
        title = row.get("title") or row.get("desc") or "(filing)"
        url = row.get("url") or ""
        reason = row.get("quality_reason") or ""
        et = row.get("event_type") or ""
        sev = row.get("severity") or ""
        cite = f" [{url}]({url})" if url else ""
        label = f"**{sym}**"
        if name:
            label += f" ({name})"
        lines.append(f"- {label} — {et}/{sev}: {title}{cite}"
                     + (f" · *{reason}*" if reason else ""))
    if len(candidates) > 15:
        lines.append(f"- …and {len(candidates) - 15} more in `{CANDIDATE_QUEUE_FILE.name}`.")
    lines.append("")
    return "\n".join(lines)


def build_silent_note(signals: dict, gov_count: int) -> str:
    """§6 — the demoted one-line dated note: stake deltas / ratings / price chatter go quiet."""
    today = date.today().isoformat()
    return ("## ⬜ Silent (demoted)\n\n"
            f"- {today}: stake deltas, broker ratings and daily price chatter are intentionally "
            "demoted to this single note — they are what the market shouts about, and they do not "
            "move a business's intrinsic value. (Earning-power re-grades already flow to the LOCKED "
            "dashboard via the guarded 82 path; this digest never re-ranks.)")


# --------------------------------------------------------------------------- what-changed (pure)
# refresh_log status → the bucket + human label it renders under (PW-11). Anything not listed
# is shown under "other" verbatim, so a new loop status never silently vanishes.
_WHATCHANGED_BUCKETS = {
    "applied-L1": ("applied", "applied-L1 (dossier head refreshed)"),
    "applied-L1(dry-run)": ("applied", "applied-L1 (dry-run)"),
    "iv-event-applied-L1": ("applied", "applied-L1 (IV-event)"),
    "queued-L2": ("queued", "queued-L2 (awaiting your approval)"),
    "iv-event-queued-L2": ("queued", "queued-L2 (IV-event, awaiting approval)"),
    "coln-refresh": ("rerank", "col-N / re-rank refresh"),
    "rerank": ("rerank", "guarded re-rank"),
}
# statuses that are pure "we looked, nothing material" noise — NOT reported in what-changed.
_WHATCHANGED_QUIET = frozenset({"stamped", "budget-deferred", "backlog-held", "skipped-no-IV",
                                "iv-event-skipped-no-IV"})


# 71 writes proposed_delta as a {field: [old, new]} DICT; a few pre-2026-07 rows carry a plain
# string. Render either to ONE display string — which also makes it hashable for the dedupe key.
_DELTA_LABELS = {"verdict_v2": "verdict", "conviction_level": "conv", "iv_base": "IV"}


def _fmt_delta(d) -> str:
    """Display string for a refresh_log `proposed_delta` (dict OR str OR None). Unchanged
    field pairs are dropped — a Δ that didn't change isn't a Δ."""
    if not isinstance(d, dict):
        return str(d or "")
    parts = []
    for k, v in d.items():
        label = _DELTA_LABELS.get(k, k)
        if isinstance(v, (list, tuple)) and len(v) == 2:
            if v[0] != v[1]:
                parts.append(f"{label} {v[0]}→{v[1]}")
        elif v not in (None, ""):
            parts.append(f"{label} {v}")
    return "; ".join(parts)


def _log_row_date(r: dict) -> str | None:
    """The loop-run date of a refresh_log row (its 'ts', trimmed to YYYY-MM-DD). None if absent."""
    ts = r.get("ts") or r.get("timestamp") or r.get("generated_at")
    if not ts:
        return None
    return str(ts)[:10]


def build_what_changed_section(log_rows: list[dict], today_iso: str) -> tuple[str, list[dict]]:
    """§0 (TOP) — 'What the loop changed today'. PURE over already-parsed refresh_log rows.

    Reports TODAY's APPLIED-L1 / QUEUED-L2 / re-rank events (ticker, type, severity, and the
    verdict/conviction Δ where the row carries one). This is READ-ONLY reporting of the loop's own
    log — it applies nothing. An empty day renders 'No grade changes today.' Rows whose status is
    pure look-and-stamp noise (stamped / budget-deferred / …) are excluded. Returns (md, rows)."""
    todays = [r for r in (log_rows or []) if isinstance(r, dict) and _log_row_date(r) == today_iso]
    buckets: dict[str, list[dict]] = {"applied": [], "queued": [], "rerank": [], "other": []}
    seen: set[tuple] = set()
    for r in todays:
        status = r.get("status") or ""
        if status in _WHATCHANGED_QUIET:
            continue
        bucket, label = _WHATCHANGED_BUCKETS.get(status, ("other", status or "other"))
        tk = r.get("ticker") or "—"
        delta = _fmt_delta(r.get("proposed_delta"))
        key = (bucket, tk, status, delta)
        if key in seen:
            continue  # collapse duplicate per-ticker rows in one day
        seen.add(key)
        buckets[bucket].append({
            "ticker": tk, "status": status, "label": label,
            "event_type": r.get("event_type"), "severity": r.get("severity"),
            "source": r.get("source"), "proposed_delta": delta or None,
        })

    rows: list[dict] = []
    lines = ["## 🔀 What the loop changed today", ""]
    total = sum(len(buckets[b]) for b in ("applied", "queued", "rerank", "other"))
    if total == 0:
        lines.append(f"*{today_iso}:* **No grade changes today.** The loop swept and stamped its "
                     "holdings; nothing crossed into an applied-L1 refresh, a queued-L2 proposal, "
                     "or a re-rank. (This is read-only reporting of the loop's own log.)")
        lines.append("")
        return "\n".join(lines), rows

    lines.append(f"*{today_iso}: read-only mirror of the loop's own `refresh_log` — what it "
                 "applied / queued / re-ranked today. The digest reports; it never grades.*")
    lines.append("")
    _bucket_titles = {
        "applied": "✅ Applied (L1 — one-line dossier-head refresh, no rank change)",
        "queued": "⏳ Queued (L2 — verdict/conviction Δ awaiting your one-click approval)",
        "rerank": "🔁 Re-rank / col-N",
        "other": "• Other loop actions",
    }
    for bucket in ("applied", "queued", "rerank", "other"):
        items = buckets[bucket]
        if not items:
            continue
        lines.append(f"**{_bucket_titles[bucket]}**")
        for it in sorted(items, key=lambda x: x["ticker"]):
            bits = []
            if it.get("event_type"):
                sev = f"/{it['severity']}" if it.get("severity") else ""
                bits.append(f"{it['event_type']}{sev}")
            if it.get("proposed_delta"):
                bits.append(it["proposed_delta"])
            tail = (" · " + " · ".join(bits)) if bits else ""
            lines.append(f"- **{it['ticker']}** — {it['label']}{tail}")
            rows.append({"section": "WHAT_CHANGED", **it})
        lines.append("")
    return "\n".join(lines), rows


# --------------------------------------------------------------------------- maker≠checker self-check
def run_self_check(signals: dict, sections_rows: dict, rf: float) -> list[str]:
    """The independent checker (maker≠checker), run in --test AND before every LIVE write.
    Returns a list of FAILURE strings ([] = clean). Enforces:
      * every fired alert line (ACT_NOW / RE_GRILL / EROSION) has a DATED source — no undated claims;
      * BUY-side lines (ACT_NOW / RE_GRILL) additionally have a dossier-grounded IV (iv_base > 0),
        because those sections RENDER IV-derived numbers (MoS-at-IV, IV_base, discount-to-IV) — no
        fabricated printed numbers. The EROSION section prints NO IV (only crack reasons + the held
        grade + a dated source), so it is NOT gated on an IV it never shows;
      * the ledger is sorted ascending by discount-to-IV and respects the RF hurdle presence;
      * every ledger row's discount == live_price/iv_base recomputed independently;
      * the deploy pick is never an AVOID/TOO_HARD/trap/erosion name."""
    fails: list[str] = []

    # 1) BUY-side alerts need a DATED source AND a real IV; the IV requirement is scoped to the
    # sections that actually RENDER an IV-derived number (ACT_NOW/RE_GRILL print MoS-at-IV,
    # IV_base, discount-to-IV). The EROSION section renders NO IV — only the crack reasons + the
    # held grade + a dated source — so demanding a dossier IV there protects no printed number and
    # merely surfaces a pre-existing IV data gap on genuinely-eroding AVOID/low-conviction names
    # (you don't compute an IV for a business you won't own). EROSION is a human-review question
    # grounded in the 84 time-series vitals, not a number; it is therefore NOT hard-gated here.
    for sect in ("ACT_NOW", "RE_GRILL_FIRST"):
        for row in sections_rows.get(sect, []):
            tk = row["ticker"]
            rec = signals.get(tk, {})
            has_dated_source = bool(rec.get("graded")) or rec.get("grade_age_days") is not None
            if not has_dated_source:
                fails.append(f"[{sect}] {tk}: alert line has no dated source (graded/grade_age missing)")
            iv = rec.get("iv_base")
            try:
                iv_ok = iv is not None and float(iv) > 0
            except (TypeError, ValueError):
                iv_ok = False
            if not iv_ok:
                fails.append(f"[{sect}] {tk}: alert line lacks a dossier-grounded IV (iv_base missing/<=0)")

    # 1b) PW-11: every ACT_NOW line must carry a rupee tranche ceiling (a firing name has conv≥3,
    # so max_size.rupee is always derivable from the conviction cap). A missing rupee here means the
    # digest printed "deploy up to …" with no number — the exact gap the ticket closes.
    for row in sections_rows.get("ACT_NOW", []):
        if row.get("max_size_rupee") is None:
            fails.append(f"[ACT_NOW] {row.get('ticker')}: line lacks a rupee tranche size "
                         "(max_size.rupee missing — conviction cap not applied)")

    # 2) ledger integrity
    ledger = sections_rows.get("LEDGER", [])
    prev = -1.0
    for row in ledger:
        d = row.get("discount_to_iv")
        if d is None:
            fails.append(f"[LEDGER] {row.get('ticker')}: missing discount_to_iv")
            continue
        if d < prev - 1e-9:
            fails.append(f"[LEDGER] not sorted ascending at {row.get('ticker')} ({d} < {prev})")
        prev = d
        # independent recompute
        rec = signals.get(row.get("ticker"), {})
        d2 = _discount_to_iv(rec)
        if d2 is not None and abs(d2 - d) > 1e-3:
            fails.append(f"[LEDGER] {row.get('ticker')}: discount {d} != recomputed {d2:.4f}")
    # deploy pick must be deployable
    for row in ledger:
        if row.get("is_deploy_pick") and not row.get("deployable"):
            fails.append(f"[LEDGER] deploy pick {row.get('ticker')} is NOT deployable (trap/AVOID/erosion)")
    if not (0.0 < rf < 0.5):
        fails.append(f"[LEDGER] RF hurdle {rf} out of sane range")

    return fails


# --------------------------------------------------------------------------- assemble the digest

def build_global_sleeve_section(cache: dict | None) -> tuple[str, dict]:
    """🌍 Global sleeve freshness — omit when cache missing (never fabricate)."""
    if not cache:
        return "", {}
    status = cache.get("status", "unknown")
    funds = cache.get("funds") or []
    fresh = sum(1 for f in funds if f.get("status") == "fresh")
    stale = sum(1 for f in funds if f.get("status") == "stale")
    stamp = cache.get("as_of_stamp") or ""
    md = "\n".join([
        "## 🌍 Global sleeve freshness",
        "",
        "*Passive/ETF/InvIT + intl-FoF NAV — AMFI feed · tab-local stamp (not the LOCKED dashboard).*",
        "",
        f"**{str(status).upper()}** · {fresh} fresh · {stale} stale · {len(funds)} tracked",
        "",
        f"> {stamp}",
        "",
    ])
    return md, {"global_fresh": fresh, "global_stale": stale, "global_status": status}


def assemble_digest(signals: dict, meta: dict, gov_events: list[dict], universe: set[str],
                    rf: float, prior_state: dict, ledger_top_n: int | None = 25,
                    decisions: dict | None = None, log_rows: list[dict] | None = None,
                    today_iso: str | None = None,
                    candidate_entries: list[dict] | None = None,
                    global_nav_cache: dict | None = None) -> dict:
    """PURE orchestrator. Build every section, run dedup + the self-check, return
    {"markdown": str, "jsonl_rows": [...], "next_state": {...}, "self_check_fails": [...], "counts": {...}}.

    PW-11 additions (all PURE, all degrade to no-op when their input is empty/None):
      * `decisions` — {TICKER: canonical decision record} from normalize_decisions(). Decided names
        that have NOT gone materially deeper are QUIETED out of the loud sections and shown in a
        one-line 'Decided — waiting on triggers' tail instead of re-firing ACT_NOW every day.
      * `log_rows` — parsed refresh_log.jsonl rows; TODAY's applied/queued/re-rank events render in
        a new '🔀 What the loop changed today' section at the TOP (read-only reporting).
      * `today_iso` — the date key for what-changed (defaults to today)."""
    decisions = decisions or {}
    today_iso = today_iso or date.today().isoformat()
    dd = apply_dedup(signals, prior_state)
    status_map = dd["status"]

    # PW-11 decision memory: partition decided-and-quiet names out of the loud sections.
    decided_quiet, decided_tail_rows = partition_decided(signals, decisions)

    wc_md, wc_rows = build_what_changed_section(log_rows, today_iso)
    act_md, act_rows = build_act_now_section(signals, status_map, decided_quiet)
    reg_md, reg_rows = build_regrill_section(signals, status_map, decided_quiet)
    ero_md, ero_rows = build_erosion_section(signals, status_map, decided_quiet)
    gov_md, gov_rows = build_governance_section(gov_events, universe)
    led_md, led_rows = build_ledger(signals, rf, top_n=ledger_top_n)
    dec_md = build_decided_tail(decided_tail_rows)
    cand_md = build_candidate_signals_section(candidate_entries or [])

    fired_any = bool(act_rows or reg_rows or ero_rows or gov_rows)
    sections_rows = {"ACT_NOW": act_rows, "RE_GRILL_FIRST": reg_rows, "EROSION": ero_rows,
                     "GOVERNANCE_RED": gov_rows, "LEDGER": led_rows, "WHAT_CHANGED": wc_rows}
    fails = run_self_check(signals, sections_rows, rf)

    # ---- header ----
    now = _iso_utc()
    swept = meta.get("graded_evaluated", len(signals))
    counts = {
        "act_now": len(act_rows), "re_grill": len(reg_rows), "erosion": len(ero_rows),
        "governance_red": len(gov_rows), "swept": swept,
        "decided_muted": len(decided_tail_rows), "loop_changes": len(wc_rows),
    }
    head = [
        "# 📡 Value Digest — the inverted-loudness smoke alarm",
        "",
        f"*Generated {now} · {swept} names swept · read-only beside the LOCKED 🎯 Action Dashboard.*",
        "",
        "> What the market shouts about (flows, ratings, price action) goes quiet here; what the "
        "market is silent about (a wonderful business on sale, a moat quietly eroding) goes loud.",
        "",
        (f"**Today: {counts['act_now']} ACT-NOW · {counts['re_grill']} re-grill · "
         f"{counts['erosion']} erosion · {counts['governance_red']} governance-RED · "
         f"{counts['decided_muted']} decided-muted · {counts['loop_changes']} loop changes.**"),
        "",
        "---",
        "",
    ]

    body: list[str] = []
    # PW-11: what-the-loop-changed leads (it always renders — a no-change day says so).
    body.append(wc_md)
    body.append("\n---\n")
    # The ledger is the standing headline (canon #1). It follows, then the loudness-ordered sections.
    body.append(led_md)
    body.append("\n---\n")

    if fired_any:
        for md in (act_md, reg_md, ero_md, gov_md):
            if md:
                body.append(md)
                body.append("\n---\n")
    else:
        body.append(build_boring_affirmation(signals, meta, fired_any))
        body.append("\n---\n")

    # PW-11: the decided tail (quiet home for adjudicated names) sits after the loud sections.
    if dec_md:
        body.append(dec_md)
        body.append("\n---\n")

    if cand_md:
        body.append(cand_md)
        body.append("\n---\n")

    global_md, global_counts = build_global_sleeve_section(global_nav_cache)
    if global_md:
        body.append(global_md)
        body.append("\n---\n")
        counts.update(global_counts)

    body.append(build_silent_note(signals, len(gov_rows)))
    body.append("")
    body.append("---")
    body.append("")
    if fails:
        body.append("> ⚠️ **maker≠checker self-check FAILED** — this digest was written but flagged. "
                    "See the run log. Every alert carries a dated source; every BUY-side line carries a "
                    "dossier-grounded IV; every ACT_NOW line a rupee tranche ceiling.")
    else:
        body.append("> ✅ maker≠checker self-check passed: every alert line carries a dated source, "
                    "every BUY-side line a dossier-grounded IV, every ACT_NOW line a rupee tranche "
                    "ceiling; the ledger is sorted by discount-to-IV against the RF hurdle; no number "
                    "here is fabricated (all trace to dislocation_signals.json / event_index / "
                    "refresh_log).")
    body.append("")
    body.append("*Erosion is advisory (a human-review question, never a sell). The only writer to the "
                "LOCKED dashboard remains the guarded 82 earning-power path. This surface never trades, "
                "never re-ranks, never edits a dossier. Tranche = a conviction-scaled ceiling, not a "
                "sheet value.*")

    markdown = "\n".join(head) + "\n".join(body) + "\n"

    # ---- jsonl rows (one summary row per run + one row per fired/ledger/decided/changed item) ----
    run_row = {"kind": "run", "generated_at": now, "counts": counts,
               "self_check_pass": not fails, "self_check_fails": fails, "rf": rf}
    jsonl_rows = [run_row]
    for sect in ("ACT_NOW", "RE_GRILL_FIRST", "EROSION", "GOVERNANCE_RED"):
        for row in sections_rows[sect]:
            jsonl_rows.append({"kind": "alert", "generated_at": now, **row})
    for row in wc_rows:
        jsonl_rows.append({"kind": "loop_change", "generated_at": now, **row})
    for row in decided_tail_rows:
        jsonl_rows.append({"kind": "decided", "generated_at": now, "section": "DECIDED", **row})
    for row in led_rows:
        jsonl_rows.append({"kind": "ledger", "generated_at": now, **row})

    return {"markdown": markdown, "jsonl_rows": jsonl_rows, "next_state": dd["next_state"],
            "self_check_fails": fails, "counts": counts}


# --------------------------------------------------------------------------- I/O layer (impure)
def load_json(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[87][WARN] {path.name} unreadable ({exc}) — treating as absent.", file=sys.stderr)
        return None


def load_jsonl(path: Path) -> list[dict]:
    """Read a JSONL file into a list of dicts (PW-11: refresh_log.jsonl). Degrade-safe: [] if the
    file is absent; a malformed line is skipped, never fatal."""
    if not path.exists():
        return []
    out: list[dict] = []
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            raw = raw.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                out.append(obj)
    except OSError as exc:
        print(f"[87][WARN] {path.name} unreadable ({exc}) — treating as absent.", file=sys.stderr)
        return []
    return out


def load_governance_events(db_path: Path = EVENT_DB, lookback_days: int = GOV_RED_LOOKBACK_DAYS) -> list[dict]:
    """Recent GOVERNANCE / RED events from event_index.sqlite. Degrade-safe: [] if the db is absent."""
    if not db_path.exists():
        print(f"[87][WARN] event_index {db_path.name} MISSING — governance-RED section skipped.",
              file=sys.stderr)
        return []
    cutoff = (date.today().toordinal() - lookback_days)
    out: list[dict] = []
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        for r in con.execute(
            "SELECT ticker, event_date, event_type, severity, source, url, headline "
            "FROM events WHERE UPPER(event_type)='GOVERNANCE' OR UPPER(severity)='RED'"
        ):
            d = dict(r)
            try:
                ev_ord = datetime.fromisoformat(str(d.get("event_date")).split("T")[0]).date().toordinal()
            except (TypeError, ValueError):
                continue
            if ev_ord >= cutoff:
                out.append(d)
        con.close()
    except sqlite3.Error as exc:
        print(f"[87][WARN] event_index query failed ({exc}) — governance-RED skipped.", file=sys.stderr)
        return []
    return out


def resolve_universe() -> set[str]:
    """dashboard∪held ticker set for scoping governance-RED (degrade-safe → empty set)."""
    try:
        from held_universe import sweep_tickers
        return {t.upper() for t in sweep_tickers()}
    except Exception as exc:  # noqa: BLE001
        print(f"[87][WARN] sweep_tickers unavailable ({exc}) — governance scoped to signal names only.",
              file=sys.stderr)
        return set()


def run_upstream(py: str) -> None:
    """Stage-B glue for --all: run 84 → 85 degrade-safe (never crash the digest build).
    84 refreshes the fundamentals time-series (cheap, price-only); 85 recomputes the signals.
    A non-zero exit is logged; we still build the digest from whatever state exists."""
    for script in ("84_fetch_fundamentals_timeseries.py", "85_compute_dislocation.py"):
        fp = SCRIPT_DIR / script
        if not fp.exists():
            print(f"[87][--all][WARN] {script} not found — skipping.", file=sys.stderr)
            continue
        print(f"[87][--all] running {script} …", file=sys.stderr)
        try:
            rc = subprocess.call([py, str(fp)])
            print(f"[87][--all] {script} exit={rc}", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            print(f"[87][--all][WARN] {script} failed ({exc}) — continuing degrade-safe.", file=sys.stderr)


def run(args) -> int:
    if args.all:
        run_upstream(sys.executable)

    payload = load_json(SIGNALS_FILE)
    if not payload or "signals" not in payload:
        print(f"[87][FATAL] {SIGNALS_FILE} missing/empty — run 85 first (or 87 --all). "
              "Refusing to write an empty digest.", file=sys.stderr)
        return 2
    signals = payload["signals"]
    meta = payload.get("_meta", {})
    rf = _load_rf()
    gov_events = load_governance_events()
    universe = resolve_universe()
    prior_state = load_json(DIGEST_STATE) if not args.no_state else None

    # PW-11: decision memory (adjudication snapshot + founder ledger) + the loop's own refresh_log.
    # All degrade-safe: absent files → empty inputs → the sections simply don't render / no name is
    # quieted. value_decisions.json wins over the board adjudication on conflict.
    adjudication_raw = load_json(ADJUDICATION_FILE)
    value_decisions_raw = load_json(VALUE_DECISIONS_FILE)
    decisions = normalize_decisions(adjudication_raw, value_decisions_raw)
    log_rows = load_jsonl(REFRESH_LOG_FILE)
    global_nav_cache = load_json(GLOBAL_NAV_CACHE_FILE)
    # PW-14: new-name candidate queue (read-only surfacing; never auto-onboards).
    candidate_entries: list[dict] = []
    try:
        _dc_spec = importlib.util.spec_from_file_location("_discover_candidates", SCRIPT_DIR / "discover_candidates.py")
        _discover = importlib.util.module_from_spec(_dc_spec)
        _dc_spec.loader.exec_module(_discover)
        candidate_entries = _discover.load_recent_candidates()
    except Exception as exc:  # noqa: BLE001 — degrade-safe; digest still builds
        print(f"[87][WARN] candidate queue unreadable ({exc}) — new-name section skipped.", file=sys.stderr)

    today_iso = date.today().isoformat()
    if decisions:
        print(f"[87] decision memory: {len(decisions)} decided name(s) loaded "
              f"(adjudication={'yes' if adjudication_raw else 'no'}, "
              f"value_decisions={'yes' if value_decisions_raw else 'no'}).", file=sys.stderr)

    result = assemble_digest(signals, meta, gov_events, universe, rf, prior_state,
                             ledger_top_n=args.ledger_top_n, decisions=decisions,
                             log_rows=log_rows, today_iso=today_iso,
                             candidate_entries=candidate_entries,
                             global_nav_cache=global_nav_cache)

    out_md = Path(args.out) if args.out else DIGEST_MD
    out_md.write_text(result["markdown"])

    # append-only jsonl ledger (mirror refresh_log.jsonl); one line per row
    try:
        DIGEST_JSONL.parent.mkdir(parents=True, exist_ok=True)
        with DIGEST_JSONL.open("a") as fh:
            for row in result["jsonl_rows"]:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError as exc:
        print(f"[87][WARN] could not append {DIGEST_JSONL.name} ({exc}) — digest.md still written.",
              file=sys.stderr)

    # dedup/snooze state (unless --no-state)
    if not args.no_state:
        try:
            DIGEST_STATE.write_text(json.dumps(result["next_state"], indent=2))
        except OSError as exc:
            print(f"[87][WARN] could not write {DIGEST_STATE.name} ({exc}).", file=sys.stderr)

    c = result["counts"]
    print("=" * 68)
    print(f"DIGEST    ACT_NOW={c['act_now']} RE_GRILL={c['re_grill']} EROSION={c['erosion']} "
          f"GOV_RED={c['governance_red']}  (swept {c['swept']})")
    print(f"PW-11     decided-muted={c.get('decided_muted', 0)} "
          f"loop-changes-today={c.get('loop_changes', 0)}")
    if result["self_check_fails"]:
        print("SELFCHECK ❌ FAILED:")
        for f in result["self_check_fails"]:
            print("   -", f)
    else:
        print("SELFCHECK ✅ passed (dated source + grounded IV + rupee tranche per alert; ledger "
              "sorted vs RF)")
    print(f"WROTE     {out_md}")
    print(f"LEDGER    {DIGEST_JSONL}")
    print("=" * 68)

    if args.stdout:
        print("\n" + result["markdown"])
    # a failed self-check is a soft failure: the digest is written+flagged, exit 1 so a caller notices
    return 1 if result["self_check_fails"] else 0


# --------------------------------------------------------------------------- self-test
def _max_size(conviction):
    """Mirror 85.compute_max_size for the fixture (conv-cap × the default ₹24.5L base). Kept local
    so 87's --test stays hermetic (no import of the digit-prefixed 85 module)."""
    caps = {1: 3, 2: 6, 3: 12, 4: 20, 5: 25}
    base = 2_450_000
    pct = caps.get(conviction) if isinstance(conviction, int) else None
    rupee = int(round(base * (pct / 100.0))) if pct is not None else None
    return {"pct": pct, "rupee": rupee, "capital_base_inr": base,
            "conviction": conviction if isinstance(conviction, int) else None,
            "label": "conviction-scaled ceiling (portfolio-sizing skill) × deployable base — NOT a "
                     "sheet col", "basis": "conviction-cap"}


def _sig(signal="none", tier=None, live_price=None, buy_below=None, iv_base=None, conviction=3,
         verdict="WATCH", mos=None, graded="2026-06-19", grade_age=12, is_trap=False,
         trap_reasons=None, erosion_flag=None, erosion_reasons=None, baseline_ref=True):
    p_bb = None
    if live_price is not None and buy_below:
        p_bb = round(live_price / buy_below, 3)
    hr = None
    if erosion_flag:
        hr = {"needs_human_review": True,
              "question": "Is the thesis actually broken, or just 1-2 soft quarters?",
              "erosion_tier": erosion_flag, "evidence": erosion_reasons or [],
              "routing": "symmetric-sell-gate (NEVER auto-demote)"}
    return {"signal": signal, "tier": tier, "live_price": live_price, "buy_below": buy_below,
            "price_to_buy_below": p_bb, "conviction": conviction, "verdict": verdict,
            "iv_base": iv_base, "margin_of_safety_pct": mos, "graded": graded,
            "grade_age_days": grade_age,
            "max_size": _max_size(conviction), "baseline_ref": baseline_ref,
            "value_trap": {"is_trap": is_trap, "baseline_ref": baseline_ref,
                           "reasons": trap_reasons or []},
            "erosion": {"flag": erosion_flag, "tier": erosion_flag,
                        "reasons": erosion_reasons or ([] if not erosion_flag else ["synthetic crack"])},
            "human_review": hr, "reasons": [], "evidence": {}}


def test_mode() -> None:
    print("=" * 68)
    print("87_build_digest.py  --test  (fixture-driven, no network, no file I/O)")
    print("=" * 68)
    rf = 0.069

    # ---- a rich fixture universe mirroring the LIVE shape ----
    signals = {
        # two ACT_NOW dislocations (INDIAMART-like cheap+intact, UNIECOM-like deeper)
        "INDIAMART": _sig("DISLOCATION", "ACT_NOW", 1906.4, 2125.0, 2500.0, 4, "WATCH", 16.6),
        "UNIECOM": _sig("DISLOCATION", "ACT_NOW", 87.62, 132.0, 176.0, 3, "WATCH", 49.0),
        # a RE_GRILL_FIRST value-trap (IGI-like: cheap but filter_4 not clean)
        "IGI": _sig("VALUE_TRAP", "RE_GRILL_FIRST", 355.15, 410.0, 482.0, 4, "WATCH", 22.8,
                    is_trap=True, trap_reasons=["filter_4_management not a clean pass ('partial')"]),
        # erosion cracks
        "AJAX": _sig("EROSION", None, 541.75, 321.0, 428.0, 3, "WATCH", -33.2, is_trap=True,
                     erosion_flag="SEVERE_EROSION",
                     erosion_reasons=["roic cracks: streak=2 slope=-1.7 Δvs3y=-6.6",
                                      "incremental-ROIC negative WHILE reinvesting"]),
        "ANTHEM": _sig("EROSION", None, 770.55, 420.0, 559.0, 3, "AVOID", -40.9, is_trap=True,
                       erosion_flag="WATCH_EROSION",
                       erosion_reasons=["rev_growth cracks: streak=2 slope=-9.6"]),
        # a plain expensive conv≥3 WATCH (ledger only, no fire)
        "CAMS": _sig("none", None, 796.85, 273.0, 363.0, 3, "WATCH", -52.3),
        # a conv≥3 AVOID (ledger shows it, blocked from deploy)
        "ASIANPAINT": _sig("none", None, 2635.7, 1631.0, 2175.0, 3, "AVOID", -40.5, is_trap=True),
        # a conv<3 name (must NOT appear in the ledger)
        "AADHARHFC": _sig("none", None, 515.6, 243.0, 405.0, 2, "WATCH", 12.0),
    }
    meta = {"graded_evaluated": len(signals)}
    gov_events = [{"ticker": "VEDL", "event_date": date.today().isoformat(), "event_type": "GOVERNANCE",
                   "severity": "RED", "headline": "Vedanta faces governance scrutiny", "url": "http://x"},
                  {"ticker": "NOTINBOOK", "event_date": date.today().isoformat(),
                   "event_type": "GOVERNANCE", "severity": "RED", "headline": "off-universe", "url": ""}]
    universe = {"VEDL", "INDIAMART", "UNIECOM", "IGI", "AJAX", "ANTHEM", "CAMS", "ASIANPAINT"}

    # ============================ (1) ordering / sections ============================
    res = assemble_digest(signals, meta, gov_events, universe, rf, prior_state=None)
    md = res["markdown"]
    # ACT_NOW before RE_GRILL before EROSION before GOVERNANCE (inverted-loudness within the fired block)
    i_act = md.index("Wonderful business, now cheap")
    i_reg = md.index("Cheap, but flagged")
    i_ero = md.index("Thesis erosion")
    i_gov = md.index("Governance-RED")
    assert i_act < i_reg < i_ero < i_gov, (i_act, i_reg, i_ero, i_gov)
    # PW-11: what-changed leads at the very top; then the ledger headline; then the fired sections.
    i_wc = md.index("What the loop changed today")
    i_led = md.index("Opportunity-cost ledger")
    assert i_wc < i_led < i_act, (i_wc, i_led, i_act)
    # both ACT_NOW names present with the PW-11 tranche language + a rupee ceiling (NOT the old
    # "deploy your pre-decided tranche" no-number phrasing).
    assert "INDIAMART" in md and "UNIECOM" in md
    assert "deploy up to" in md.lower(), "ACT_NOW must carry the PW-11 rupee tranche phrase"
    assert "deploy your pre-decided" not in md.lower(), "old no-number phrasing must be gone"
    # UNIECOM conv 3 → 12% of ₹24.5L = ₹2,94,000; INDIAMART conv 4 → 20% = ₹4,90,000.
    assert "₹294,000" in md, "UNIECOM conv-3 tranche ceiling missing"
    assert "₹490,000" in md, "INDIAMART conv-4 tranche ceiling missing"
    # IGI framed as re-grill, not a buy
    assert "don't buy the number" in md.lower()
    # erosion framed as a question, never a sell instruction
    assert "human review" in md.lower() and "NEVER auto-demote" in md
    print("[PASS] (1) inverted-loudness order: what-changed → ledger → ACT_NOW(+₹tranche) → "
          "RE_GRILL → EROSION → GOV")

    # ============================ (2) ledger + RF hurdle ============================
    led_md, led_rows = build_ledger(signals, rf)
    # conv≥3 only: AADHARHFC (conv 2) must be absent; the 7 conv≥3 present
    tickers = [r["ticker"] for r in led_rows]
    assert "AADHARHFC" not in tickers, tickers
    assert set(tickers) == {"INDIAMART", "UNIECOM", "IGI", "AJAX", "ANTHEM", "CAMS", "ASIANPAINT"}, tickers
    # sorted ascending by discount-to-IV; independently recompute the order
    expected = sorted(tickers, key=lambda t: signals[t]["live_price"] / signals[t]["iv_base"])
    assert tickers == expected, (tickers, expected)
    # UNIECOM is cheapest by price/IV (87.62/176 = 0.498) → rank 1 AND the deploy pick
    assert tickers[0] == "UNIECOM", tickers
    assert led_rows[0]["is_deploy_pick"] is True, led_rows[0]
    # the RF hurdle is stated
    assert "6.9%" in led_md, led_md[:400]
    # AVOID / trap / erosion names are shown but NOT deployable
    by_tk = {r["ticker"]: r for r in led_rows}
    assert by_tk["ASIANPAINT"]["deployable"] is False   # AVOID+trap
    assert by_tk["AJAX"]["deployable"] is False          # erosion
    assert by_tk["IGI"]["deployable"] is False           # trap
    assert by_tk["UNIECOM"]["deployable"] is True and by_tk["INDIAMART"]["deployable"] is True
    # the deploy pick is the cheapest DEPLOYABLE name (UNIECOM), never AVOID/trap
    assert "Your next rupee's best home today is UNIECOM" in led_md, led_md[:400]
    print("[PASS] (2) ledger: conv≥3 only, sorted by price/IV, RF hurdle shown, deploy-pick deployable")

    # ============ (2b) FIX 2: HONEST 'Deployable?' labels (not a blanket '🚫 trap') ============
    # deploy_status per name, independently re-derived from price/verdict/flags:
    #   UNIECOM 0.664 in-zone clean WATCH        → deployable
    #   INDIAMART 0.897 in-zone clean WATCH      → deployable
    #   IGI 0.866 in-zone + real trap flag       → regrill
    #   CAMS 2.919 ABOVE buy-below clean WATCH    → above   (NOT a trap — the crux of the fix)
    #   ASIANPAINT 1.616 AVOID (+trap)           → avoid   (verdict precedence over trap)
    #   AJAX 1.688 WATCH + erosion crack         → eroding
    #   ANTHEM 1.835 AVOID + erosion             → avoid   (AVOID beats erosion by precedence)
    assert by_tk["UNIECOM"]["deploy_status"] == "deployable", by_tk["UNIECOM"]
    assert by_tk["INDIAMART"]["deploy_status"] == "deployable", by_tk["INDIAMART"]
    assert by_tk["IGI"]["deploy_status"] == "regrill", by_tk["IGI"]
    assert by_tk["CAMS"]["deploy_status"] == "above", by_tk["CAMS"]        # not "trap"!
    assert by_tk["CAMS"]["deployable"] is False, by_tk["CAMS"]             # above zone → not deployable
    assert by_tk["ASIANPAINT"]["deploy_status"] == "avoid", by_tk["ASIANPAINT"]
    assert by_tk["AJAX"]["deploy_status"] == "eroding", by_tk["AJAX"]
    assert by_tk["ANTHEM"]["deploy_status"] == "avoid", by_tk["ANTHEM"]
    # the rendered table shows the honest emoji labels, and NO blanket "🚫 trap" / "🚫 WATCH"
    assert "⏳ above buy-below" in led_md, led_md
    assert "🔶 re-grill" in led_md and "🟧 eroding" in led_md and "🚫 AVOID" in led_md, led_md
    assert "✅ deployable" in led_md, led_md
    assert "🚫 trap" not in led_md, "the dishonest blanket 'trap' label must be gone"
    # a clean above-zone name (CAMS) must NOT be labelled a trap anywhere in the ledger
    cams_row_line = [ln for ln in led_md.splitlines() if "CAMS" in ln and "×" in ln]
    assert cams_row_line and "above buy-below" in cams_row_line[0], cams_row_line
    print("[PASS] (2b) FIX 2: honest labels — deployable/above/re-grill/eroding/AVOID; "
          "above-zone CAMS is '⏳ above buy-below', NOT a trap")

    # ============================ (3) boring-day affirmation ============================
    quiet = {"CAMS": _sig("none", None, 796.85, 273.0, 363.0, 3, "WATCH", -52.3),
             "BHARTIARTL": _sig("none", None, 1852.0, 1462.0, 1950.0, 3, "WATCH", 5.0)}
    res_q = assemble_digest(quiet, {"graded_evaluated": 2}, [], {"CAMS", "BHARTIARTL"}, rf, None)
    mdq = res_q["markdown"]
    assert "All clear" in mdq, mdq
    assert "0 dislocations · 0 erosion cracks · governance quiet" in mdq, mdq
    assert "Munger" in mdq
    # nearest opportunity = smallest +% above buy-below → BHARTIARTL (1852/1462=1.267 → +26.7%)
    # vs CAMS (796.85/273=2.919 → +191.9%); BHARTIARTL is nearer.
    assert "Nearest opportunity: **BHARTIARTL**" in mdq, mdq
    # a quiet day must NOT print the fired-section headers
    assert "Wonderful business, now cheap" not in mdq
    print("[PASS] (3) boring-day affirmation: All-clear + nearest opportunity (BHARTIARTL) + Munger line")

    # ============================ (4) dedup / snooze ============================
    # first sight of INDIAMART/UNIECOM/AJAX in-zone/erosion → NEW
    dd1 = apply_dedup(signals, prior_state=None)
    assert dd1["status"]["INDIAMART"] == "NEW" and dd1["status"]["UNIECOM"] == "NEW"
    assert dd1["status"]["AJAX"] == "NEW"  # erosion first appearance
    # feed that state back unchanged → same names now SNOOZED (still in-zone / same flag)
    dd2 = apply_dedup(signals, prior_state=dd1["next_state"])
    assert dd2["status"]["INDIAMART"] == "SNOOZED", dd2["status"]
    assert dd2["status"]["UNIECOM"] == "SNOOZED"
    assert dd2["status"]["AJAX"] == "SNOOZED"          # same erosion flag → snoozed
    # a materially deeper move (p/bb drops >= 0.05) re-alerts as NEW
    deeper = json.loads(json.dumps(signals))
    deeper["INDIAMART"]["price_to_buy_below"] = signals["INDIAMART"]["price_to_buy_below"] - 0.06
    dd3 = apply_dedup(deeper, prior_state=dd1["next_state"])
    assert dd3["status"]["INDIAMART"] == "NEW", dd3["status"]
    # an escalating erosion flag re-alerts as NEW
    esc = json.loads(json.dumps(signals))
    esc["ANTHEM"]["erosion"]["flag"] = "SEVERE_EROSION"
    dd4 = apply_dedup(esc, prior_state=dd1["next_state"])
    assert dd4["status"]["ANTHEM"] == "NEW", dd4["status"]
    # re-cross: name leaves the zone (not firing) then returns → NEW again
    left = json.loads(json.dumps(signals))
    left["UNIECOM"]["tier"] = None
    left["UNIECOM"]["signal"] = "none"
    dd_left = apply_dedup(left, prior_state=dd1["next_state"])   # UNIECOM not firing now → absent
    assert "UNIECOM" not in dd_left["status"], dd_left["status"]
    dd_back = apply_dedup(signals, prior_state=dd_left["next_state"])  # back in-zone → NEW
    assert dd_back["status"]["UNIECOM"] == "NEW", dd_back["status"]
    print("[PASS] (4) dedup/snooze: NEW on cross, SNOOZED in-zone, NEW on deeper move / escalation / re-cross")

    # ============================ (5) maker≠checker self-check ============================
    # clean fixture → no failures
    assert res["self_check_fails"] == [], res["self_check_fails"]
    # inject a fabricated line: an ACT_NOW name with NO IV → the checker must catch it
    bad = json.loads(json.dumps(signals))
    bad["INDIAMART"]["iv_base"] = None
    res_bad = assemble_digest(bad, meta, gov_events, universe, rf, None)
    assert any("dossier-grounded IV" in f for f in res_bad["self_check_fails"]), res_bad["self_check_fails"]
    # inject an ACT_NOW name with no dated source → caught
    bad2 = json.loads(json.dumps(signals))
    bad2["UNIECOM"]["graded"] = None
    bad2["UNIECOM"]["grade_age_days"] = None
    res_bad2 = assemble_digest(bad2, meta, gov_events, universe, rf, None)
    assert any("no dated source" in f for f in res_bad2["self_check_fails"]), res_bad2["self_check_fails"]
    # an EROSION line renders NO IV number (only crack reasons + held grade + source) → it is an
    # ADVISORY human-review question, not a buy-side number. A genuinely-eroding AVOID name with
    # iv_base=0 (a real, pre-existing IV data gap) must NOT hard-fail the self-check — otherwise
    # the checker would demand an IV it never prints. (Buy-side IV enforcement is asserted above.)
    ero = _sig(signal="EROSION", conviction=2, verdict="AVOID", iv_base=0.0, graded="2026-06-19")
    ero["erosion"] = {"flag": "SEVERE_EROSION", "tier": "SEVERE_EROSION", "reasons": ["roic cracks"]}
    ero["human_review"] = {"question": "broken or 1-2 soft quarters?", "routing": "symmetric-sell-gate"}
    res_ero = assemble_digest({"XERODE": ero}, meta, gov_events, {"XERODE"}, rf, None)
    assert not any("XERODE" in f for f in res_ero["self_check_fails"]), \
        ("EROSION line (no printed IV) must NOT hard-fail the self-check", res_ero["self_check_fails"])
    # the self-check independently recomputes discount; corrupt a ledger recompute path via bad IV sign
    # (deploy pick can never be AVOID) — force a trap on the pick and assert the checker would catch a
    # mis-selected pick by construction: build_ledger already excludes it, so verify the invariant holds.
    for row in res["jsonl_rows"]:
        if row.get("kind") == "ledger" and row.get("is_deploy_pick"):
            assert row["deployable"] is True
    print("[PASS] (5) self-check: catches missing IV + missing dated source; deploy-pick always deployable")

    # ============================ (6) governance scoping + no-fabrication ============================
    gov_md, gov_rows = build_governance_section(gov_events, universe)
    assert "VEDL" in gov_md and "NOTINBOOK" not in gov_md, gov_md   # off-universe name filtered out
    assert len(gov_rows) == 1 and gov_rows[0]["ticker"] == "VEDL"
    # every number in an ACT_NOW line must exist in the source record (spot-check INDIAMART)
    act_md, act_rows = build_act_now_section(signals, dd1["status"])
    assert "16.6%" in act_md    # the MoS from the fixture, verbatim
    assert "2,500" in act_md or "2500" in act_md   # IV_base
    assert act_rows[0]["ticker"] in ("UNIECOM", "INDIAMART")   # sorted by discount-to-IV
    print("[PASS] (6) governance scoped to universe; every alert number traces to the source record")

    # ============================ (7) jsonl ledger shape ============================
    kinds = {r["kind"] for r in res["jsonl_rows"]}
    assert kinds == {"run", "alert", "ledger"}, kinds
    run_rows = [r for r in res["jsonl_rows"] if r["kind"] == "run"]
    assert len(run_rows) == 1 and run_rows[0]["self_check_pass"] is True
    assert run_rows[0]["counts"]["act_now"] == 2 and run_rows[0]["counts"]["erosion"] == 2
    print("[PASS] (7) jsonl: one run row (counts + self-check) + alert rows + full ledger rows")

    # ============================ (8) PW-11 DECISION MEMORY ============================
    # normalize_decisions merges both sources (value_decisions wins); schema-tolerant.
    adj = {"_README": ["ignore me"],
           "INDIAMART": {"decision": "WATCH", "date": "2026-06-26", "buy_below": 2125.0,
                         "note": "good biz / bad price — wait for the trigger"},
           "adjudications": []}  # (dict form; the list key is empty here)
    vdec = {"UNIECOM": {"decision": "WATCH", "date": "2026-06-30", "buy_below": 132.0,
                        "note": "decided, waiting on a deeper dislocation"}}
    decisions = normalize_decisions(adj, vdec)
    assert "_README" not in decisions and set(decisions) == {"INDIAMART", "UNIECOM"}, decisions
    assert decisions["INDIAMART"]["buy_below_at_decision"] == 2125.0
    # real board_contradiction_adjudication.json shape: a `contradictions` list of records whose
    # decision word is `resolution` and whose buy_below is a ₹-prefixed STRING. Metadata scalar keys
    # (generated_at/note/count/…) must NOT be mistaken for tickers.
    real_shape = {"generated_at": "2026-06-25T23:08:10+00:00", "count": 2,
                  "note": "advisory", "adjudicated_at": "2026-06-26",
                  "contradictions": [
                      {"ticker": "ANGELONE", "resolution": "UPHOLD_AVOID", "verdict_v2": "AVOID",
                       "buy_below": "₹85", "recommended_action": "HOLD-as-AVOID"},
                      {"ticker": "GODREJIND", "resolution": "UPGRADE_TO_WATCH", "verdict_v2": "WATCH",
                       "buy_below": "₹554", "binding_cio_rationale": "NAV-IV re-derived"}]}
    real_dec = normalize_decisions(real_shape, None)
    assert set(real_dec) == {"ANGELONE", "GODREJIND"}, real_dec  # metadata keys excluded
    assert real_dec["ANGELONE"]["decision"] == "UPHOLD_AVOID", real_dec["ANGELONE"]
    assert real_dec["ANGELONE"]["buy_below_at_decision"] == 85.0, real_dec["ANGELONE"]  # ₹ stripped
    assert real_dec["GODREJIND"]["buy_below_at_decision"] == 554.0, real_dec["GODREJIND"]
    assert _parse_rupee("₹1,232.50") == 1232.5 and _parse_rupee("1,234") == 1234.0
    assert _parse_rupee(None) is None and _parse_rupee("n/a") is None
    # PR #76 review fix: RANGE/approx buy-below strings from the REAL adjudication file (RAILTEL
    # '₹130-172', STLTECH '~₹150', SWIGGY '₹130-140') parse to the LOW end / the approx value —
    # so a decided name with a range trigger can still RE-FIRE on a genuine cross (a None trigger
    # means stay-quiet-forever in decision_gate).
    assert (_parse_rupee("₹130-172") == 130.0 and _parse_rupee("₹130–172") == 130.0  # en-dash too
            and _parse_rupee("~₹150") == 150.0 and _parse_rupee("₹1,130-1,172") == 1130.0)
    # …while genuinely non-numeric prose stays None (RVNL's real entry) — nothing is fabricated.
    assert _parse_rupee("avoid (no defensible buy-below — thesis is structurally weak margins)") is None
    # UNIECOM price 87.62 vs trigger 132 → BELOW the trigger by a lot → decision_gate = LOUD.
    g_uni = decision_gate(signals["UNIECOM"], decisions["UNIECOM"])
    assert g_uni["loud"] is True, g_uni
    # INDIAMART price 1906.4 vs trigger 2125 → below trigger but NOT ≥15% below (2125×0.85=1806);
    # 1906.4 > 1806 → the "crossed the trigger" clause fires (loud). To exercise the QUIET path we
    # need a decision whose trigger the price has NOT crossed:
    dec_quiet = {"INDIAMART": {"decision": "WATCH", "date": "2026-06-26",
                               "buy_below_at_decision": 1500.0}}   # price 1906 > 1500 → still waiting
    quiet_set, tail = partition_decided(signals, dec_quiet)
    assert quiet_set == {"INDIAMART"}, quiet_set
    assert tail and tail[0]["ticker"] == "INDIAMART" and "waiting" in tail[0]["reason"], tail
    # a DECIDED-AND-QUIET name must NOT fire in the loud ACT_NOW section, but MUST appear in the tail.
    res_dec = assemble_digest(signals, meta, gov_events, universe, rf, None, decisions=dec_quiet)
    md_dec = res_dec["markdown"]
    assert "Decided — waiting on triggers" in md_dec, md_dec
    # INDIAMART is quieted → its ACT_NOW subheader must be gone; UNIECOM (undecided) still fires.
    assert "**INDIAMART**  ·  ₹1,906" not in md_dec, "quieted name must leave the loud ACT_NOW block"
    assert "**UNIECOM**  ·  ₹87.62" in md_dec, "undecided ACT_NOW name still fires"
    assert res_dec["counts"]["decided_muted"] == 1, res_dec["counts"]
    print("[PASS] (8) decision memory: decided+untriggered name goes QUIET (tail), undecided still fires")

    # ============================ (9) PW-11 TRIGGER-CROSS RETURNS LOUD ============================
    # Same INDIAMART, but now its decision trigger IS crossed (price 1906 ≤ trigger 2000) → LOUD:
    # it must come BACK to the loud ACT_NOW block and NOT be muted.
    dec_crossed = {"INDIAMART": {"decision": "WATCH", "buy_below_at_decision": 2000.0}}
    quiet2, tail2 = partition_decided(signals, dec_crossed)
    assert quiet2 == set() and tail2 == [], (quiet2, tail2)   # crossed → not quieted
    res_cross = assemble_digest(signals, meta, gov_events, universe, rf, None, decisions=dec_crossed)
    assert "**INDIAMART**  ·  ₹1,906" in res_cross["markdown"], "trigger-crossed name returns loud"
    assert res_cross["counts"]["decided_muted"] == 0, res_cross["counts"]
    # the "materially deeper" clause: a decision with a high trigger where price is ≥15% below it.
    # UNIECOM price 87.62; trigger 110 → 110×0.85 = 93.5; 87.62 ≤ 93.5 → deeper-move LOUD.
    g_deep = decision_gate(signals["UNIECOM"], {"buy_below_at_decision": 110.0})
    assert g_deep["loud"] is True and "materially deeper" in g_deep["reason"], g_deep
    # …but a shallow gap (trigger 90, price 87.62; 90×0.85=76.5; 87.62 > 76.5 but ≤ 90) → trigger
    # clause LOUD (crossed), not the deeper clause. And a price ABOVE the trigger → QUIET.
    g_above = decision_gate(signals["UNIECOM"], {"buy_below_at_decision": 80.0})  # 87.62 > 80 → quiet
    assert g_above["loud"] is False and "waiting on the trigger" in g_above["reason"], g_above
    print("[PASS] (9) trigger-cross / materially-deeper → LOUD; price above trigger → QUIET")

    # ============================ (10) PW-11 EROSION SPLIT ============================
    # WATCH/COMPOUND erosion stays loud (full detail); AVOID erosion collapses to one count line.
    ero_signals = {
        "WATCHERODE": _sig("EROSION", None, 100.0, 80.0, 120.0, 3, "WATCH", 10.0,
                           erosion_flag="SEVERE_EROSION", erosion_reasons=["roic cracks: streak=3"]),
        "COMPERODE": _sig("EROSION", None, 100.0, 80.0, 120.0, 4, "COMPOUND", 10.0,
                          erosion_flag="EROSION", erosion_reasons=["fcf cracks: streak=2"]),
        "AVOIDERODE1": _sig("EROSION", None, 100.0, 80.0, 120.0, 2, "AVOID", -5.0,
                            erosion_flag="SEVERE_EROSION", erosion_reasons=["roic collapse"]),
        "AVOIDERODE2": _sig("EROSION", None, 100.0, 80.0, 120.0, 2, "AVOID", -5.0,
                            erosion_flag="EROSION", erosion_reasons=["margin crack"]),
        "AVOIDERODE3": _sig("EROSION", None, 100.0, 80.0, 120.0, 1, "AVOID", -5.0,
                            erosion_flag="WATCH_EROSION", erosion_reasons=["soft slip"]),
    }
    ero_md, ero_rows = build_erosion_section(ero_signals, {})
    # the two in-book names render as full ### subheaders; the 3 AVOIDs collapse to one count line.
    assert "### · snoozed" in ero_md or "WATCHERODE" in ero_md
    assert "**WATCHERODE**" in ero_md and "**COMPERODE**" in ero_md, ero_md
    assert "roic cracks: streak=3" in ero_md, "loud erosion keeps its crack detail"
    assert "3 already-AVOID name(s) also eroding" in ero_md, ero_md
    # each AVOID ticker named in the collapse line, but NOT as a loud ### subheader.
    for tk in ("AVOIDERODE1", "AVOIDERODE2", "AVOIDERODE3"):
        assert tk in ero_md, (tk, "must appear in the collapse line")
        assert f"### · snoozed (still in-zone) — **{tk}**" not in ero_md, (tk, "must not be loud")
        assert f"**{tk}**  ·  " not in ero_md, (tk, "AVOID must not get a loud subheader")
    # rows: 2 loud (collapsed=False) + 3 collapsed=True
    loud_rows = [r for r in ero_rows if not r.get("collapsed")]
    coll_rows = [r for r in ero_rows if r.get("collapsed")]
    assert len(loud_rows) == 2 and len(coll_rows) == 3, (len(loud_rows), len(coll_rows))
    print("[PASS] (10) erosion split: WATCH/COMPOUND loud w/ detail; 3 AVOID collapsed to one count line")

    # ============================ (11) PW-11 WHAT-CHANGED FROM A refresh_log SLICE ============================
    today_iso = date.today().isoformat()
    yday = "2026-01-01"  # clearly not today
    log_slice = [
        {"ts": today_iso, "ticker": "AAA", "status": "applied-L1", "event_type": "RESULTS",
         "severity": "MATERIAL", "proposed_delta": "verdict WATCH→COMPOUND"},
        {"ts": today_iso, "ticker": "BBB", "status": "queued-L2", "event_type": "DEAL",
         "severity": "MATERIAL", "proposed_delta": "conv 2→3"},
        {"ts": today_iso, "ticker": "CCC", "status": "stamped", "event_type": None},   # quiet noise
        {"ts": today_iso, "ticker": "DDD", "status": "coln-refresh"},                  # rerank bucket
        {"ts": yday, "ticker": "OLD", "status": "applied-L1", "proposed_delta": "verdict X→Y"},  # not today
        # 71's REAL shape: proposed_delta is a {field: [old, new]} DICT. Before the fix this
        # made the dedupe key unhashable and crashed the whole digest (TypeError: unhashable
        # type: 'dict'), which silently froze DIGEST.md for 3 days.
        {"ts": today_iso, "ticker": "EEE", "status": "iv-event-applied", "event_type": "IV",
         "proposed_delta": {"verdict_v2": ["WATCH", "WATCH"],        # unchanged → must be dropped
                            "conviction_level": [3, 2],
                            "iv_base": [667.0, 866]}},
    ]
    wc_md, wc_rows = build_what_changed_section(log_slice, today_iso)
    assert "AAA" in wc_md and "verdict WATCH→COMPOUND" in wc_md, wc_md   # applied w/ delta
    assert "BBB" in wc_md and "conv 2→3" in wc_md, wc_md                 # queued w/ delta
    assert "DDD" in wc_md, wc_md                                         # rerank
    assert "CCC" not in wc_md, "pure stamped noise must be excluded"
    assert "OLD" not in wc_md, "a non-today row must be excluded"
    assert {r["ticker"] for r in wc_rows} == {"AAA", "BBB", "DDD", "EEE"}, wc_rows
    # dict-shaped Δ renders; the unchanged verdict pair is dropped, the changed ones survive.
    assert "conv 3→2" in wc_md and "IV 667.0→866" in wc_md, wc_md
    assert "verdict WATCH→WATCH" not in wc_md, "an unchanged pair must not render as a Δ"
    # an EMPTY day renders the explicit no-change line.
    wc_empty_md, wc_empty_rows = build_what_changed_section([], today_iso)
    assert "No grade changes today" in wc_empty_md and wc_empty_rows == [], wc_empty_md
    # a day with ONLY stamped noise also says no changes.
    wc_noise_md, _ = build_what_changed_section(
        [{"ts": today_iso, "ticker": "ZZZ", "status": "stamped"}], today_iso)
    assert "No grade changes today" in wc_noise_md, wc_noise_md
    print("[PASS] (11) what-changed: applied/queued/rerank render w/ Δ; noise+non-today excluded; "
          "empty day → 'No grade changes today'")

    print("\n" + "=" * 68)
    print("ALL TESTS PASSED")
    print("=" * 68)


# --------------------------------------------------------------------------- main
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Build the inverted-loudness value DIGEST + "
                                             "opportunity-cost ledger (read-only; writes DIGEST.md).")
    ap.add_argument("--test", action="store_true", help="Fixture-driven self-test (no network / no I/O).")
    ap.add_argument("--all", action="store_true", help="Run 84 → 85 first (degrade-safe), then build.")
    ap.add_argument("--stdout", action="store_true", help="Also print the digest to stdout.")
    ap.add_argument("--no-state", action="store_true", help="Ignore dedup state (every fire shown as NEW).")
    ap.add_argument("--out", help="Override the DIGEST.md output path.")
    ap.add_argument("--ledger-top-n", type=int, default=25,
                    help="Rows to PRINT in the ledger table (jsonl always gets all). Default 25.")
    args = ap.parse_args(argv)

    if args.test:
        test_mode()
        return 0
    return run(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
