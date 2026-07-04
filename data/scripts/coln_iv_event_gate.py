#!/usr/bin/env python3
"""
coln_iv_event_gate.py — Phase-3 EARNING-POWER discriminator (pure logic, no network).

THE QUESTION THIS ANSWERS
  A MATERIAL event landed on a held name. Does it change the company's EARNING POWER
  (→ re-estimate intrinsic value), or is it a price / sentiment / flow signal that must
  leave IV untouched?

  This is the gate that protects the load-bearing IV invariant: IV moves ONLY when the
  BUSINESS changes. `is_earning_power_event(event)` returns True ONLY for a structural
  change in earning power; it returns False for everything that merely moves the quote or
  the order book of *owners* (FII/MF flows), or that is an analyst opinion.

  Returning True here is what arms 71's IV-event re-grade branch (re-run 80_estimate_iv +
  conviction gates + re-derive verdict). Returning False keeps the existing L0/L1 behavior
  and IV stays EXACTLY as it was — a price move or an FII-flow event must NEVER change IV.

CONSISTENCY WITH THE DETECTOR TAXONOMY (data/config/event_taxonomy.json, v1.2.0)
  The detector (70_detect_material_events.py) classifies each item into event_type ∈
  {GOVERNANCE, RESULTS, DEAL, FILING, NOISE} with a severity. event_type is NECESSARY but
  NOT SUFFICIENT for an IV re-grade:

    RESULTS    -> earning-power ONLY if the text shows a STRUCTURAL delta (revenue/margin/
                  EPS step-change, a guidance change). A bare "Q4 results" with no magnitude
                  is not enough to move IV by itself — but the detector only files RESULTS
                  with MATERIAL when it saw profit/revenue movement, so a MATERIAL RESULTS
                  row with a structural keyword qualifies.
    DEAL       -> earning-power ONLY for a DURABLE order-book / order win / capacity add /
                  long-term supply agreement / acquisition that changes the earning base.
                  (The detector already demotes weak/passing "supply contract" mentions to
                  NOISE/INFO, and classifies a FUND buying shares as NOISE — so a MATERIAL
                  DEAL row is already the durable kind.)
    FILING     -> earning-power ONLY for a restatement / material contract filing. CRUCIALLY,
                  an FII / MF / DII STAKE change is FILING/MATERIAL in the taxonomy but is an
                  OWNERSHIP-FLOW signal, NOT earning power → False. A rating action is a
                  financing-cost signal, treated conservatively as NOT earning-power here
                  (it can still be an L1 news refresh).
    GOVERNANCE -> NOT an IV re-estimate trigger here. A RED governance event is handled by
                  71's EXISTING RED→AVOID escalation (an L2 verdict proposal to a human); it
                  is a verdict/risk event, not an earning-power re-valuation. So this gate
                  returns False for GOVERNANCE (with one exception: a RESTATEMENT, which
                  genuinely changes the earnings base — see below).
    NOISE      -> always False (price moves, buy calls, target prices, profit-booking).

  EXPLICITLY FALSE (these never move IV, by design):
    price moves, profit-booking, "buy call"/recommendation/target price, broker/analyst
    rating, index inclusion/exclusion, FII/MF/DII stake CHANGE (ownership flow),
    dividend/buyback announcements (capital-ALLOCATION signals, not earning-power — they can
    still be L1 news), one-off / exceptional items.

  EXPLICITLY TRUE (structural earning-power change):
    a results step-change (revenue/margin/EPS jump or drop, guidance up/down), a CAPACITY
    addition / new plant / commissioning, a DURABLE order-book / large order win / multi-year
    supply agreement, an ACQUISITION that changes the earning base, a RESTATEMENT (revises
    the earnings base itself).

DETERMINISTIC + DOCUMENTED. Pure standard library. No network, no vault, no LLM. The rule
set is keyword/taxonomy matching consistent with 70's vocabulary; edge cases (empty/None)
return (False, reason) and NEVER crash.

PUBLIC API
  is_earning_power_event(event) -> (bool, reason)
    `event` is a dict OR an sqlite3.Row-like mapping with (best-effort) keys:
      event_type, severity, headline, description  (all optional; missing -> "")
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

import re

# ---------------------------------------------------------------------------
# Keyword taxonomies (lowercase). Consistent with event_taxonomy.json v1.2.0.
# ---------------------------------------------------------------------------

# STRUCTURAL earning-power signals — a real change to the earnings base.
_RESULTS_STRUCTURAL = (
    "net profit", "profit rose", "profit jumped", "profit rises", "profit fell",
    "profit declined", "profit drops", "profit surged", "pat ", "ebitda margin",
    "margin expansion", "margin expanded", "margin contraction", "margin contracted",
    "margin improved", "margin declined", "revenue rose", "revenue grew",
    "revenue jumped", "revenue declined", "revenue fell", "eps", "earnings per share",
    "guidance", "raises guidance", "cuts guidance", "lowers guidance",
    "upgrades guidance", "yoy", "year-on-year", "beat estimates", "missed estimates",
)

_CAPACITY = (
    "capacity addition", "capacity expansion", "new plant", "new facility",
    "commissioning", "commissioned", "greenfield", "brownfield", "capex plan",
    "doubling capacity", "expand capacity", "capacity ramp", "new line",
    "ramp-up", "ramp up", "debottleneck",
)

# DURABLE order / contract wins (the earning-base kind, not a passing mention).
_DURABLE_ORDER = (
    "crore order", "order worth", "order from", "wins order", "bags order",
    "secures order", "secures major", "order book", "orderbook", "supply agreement",
    "supply contract", "multi-year", "multi year", "framework agreement",
    "long-term contract", "long term contract", "billion deal", "billion contract",
    "contract worth", "awarded contract", "letter of award", "loa ",
)

_ACQUISITION = (
    "acquisition", "to acquire", "acquires", "acquired ", "merger", "amalgamation",
    "buys stake in", "acquire stake", "takeover",
)

_RESTATEMENT = (
    "restate", "restated", "restatement", "accounts restated",
    "financials restated", "prior period restated", "revised financials",
)

# ---------------------------------------------------------------------------
# NON-earning-power signals — these must NEVER move IV (return False).
# ---------------------------------------------------------------------------

# Pure price / sentiment / analyst noise.
_PRICE_SENTIMENT = (
    "profit-booking", "profit booking", "buy call", "top buy", "target price",
    "price target", "breakout", "stock in focus", "stocks in focus",
    "stocks to watch", "stock to watch", "asm", "rally", "surge", "surges",
    "shares fell", "shares rose", "shares jump", "shares slip", "shares gain",
    "recommends", "analyst rating", "brokerage", "rating buy", "rating sell",
    "outperform", "underperform", "overweight", "underweight", "positive outlook",
    "52-week", "52 week", "all-time high", "hits high", "hits low", "stock surge",
    "share price", "intraday", "trading higher", "trading lower",
)

# Ownership FLOW — a change in who owns it, not what it earns. FILING/MATERIAL in the
# taxonomy, but NOT earning power. (Promoter PLEDGE/SELL stays GOVERNANCE/RED → handled by
# 71's existing escalation, and is NOT an IV re-estimate here either.)
_OWNERSHIP_FLOW = (
    "fii stake", "fii holding", "dii stake", "dii holding", "mutual fund stake",
    "mf stake", "stake increase", "stake increased", "stake decrease",
    "stake decreased", "stake rises", "stake rose", "stake falls", "block deal",
    "bulk deal", "acquired shares", "lakh shares", "fpi stake", "institutional holding",
    "shareholding pattern", "promoter holding",
)

# Broker rating / credit-rating ACTION (financing-cost / opinion signal, not earning power).
_RATING_ACTION = (
    "rating downgrade", "rating upgrade", "rating action", "credit rating",
    "outlook revised", "rating affirmed", "rating reaffirmed", "downgraded to",
    "upgraded to", "icra", "crisil", "care ratings", "rating revised",
)

# Capital-ALLOCATION (dividend/buyback) — a distribution decision, NOT earning power.
# These can still be L1 news; they just don't re-estimate IV.
_CAPITAL_ALLOCATION = (
    "dividend", "interim dividend", "final dividend", "special dividend",
    "buyback", "buy-back", "share repurchase", "bonus issue", "stock split",
    "record date", "ex-dividend",
)

# Index membership (a flow/index event, never earning power).
_INDEX = (
    "index inclusion", "index exclusion", "added to index", "removed from index",
    "nifty inclusion", "sensex inclusion", "msci", "ftse", "index rejig",
    "index reshuffle", "f&o inclusion", "f&o exclusion",
)

# One-off / exceptional (explicitly non-structural; excluded from earning power).
_ONE_OFF = (
    "one-off", "one off", "exceptional item", "exceptional gain", "exceptional loss",
    "extraordinary item", "tax refund", "deferred tax", "land sale gain",
    "forex gain", "forex loss", "fair value gain", "one-time",
)


def _txt(event) -> tuple[str, str, str]:
    """Best-effort (event_type, severity, blob) from a dict/Row-like, never crashing."""
    def g(key):
        try:
            v = event[key]                       # sqlite3.Row + dict both support __getitem__
        except (KeyError, IndexError, TypeError):
            v = None
        if v is None and isinstance(event, dict):
            v = event.get(key)
        return ("" if v is None else str(v))
    etype = g("event_type").upper().strip()
    sev = g("severity").upper().strip()
    blob = (g("headline") + " " + g("description")).lower()
    return etype, sev, blob


def _hit(blob: str, terms) -> str | None:
    """First term that occurs in blob (substring match), else None."""
    for t in terms:
        if t in blob:
            return t
    return None


def is_earning_power_event(event) -> tuple[bool, str]:
    """True ONLY for events that change earning power (→ IV re-estimate). See module docstring.

    Returns (bool, reason). Deterministic; pure logic; never raises. An empty/None event,
    or anything that is purely a price/flow/opinion/distribution/index signal, returns
    (False, reason). A structural earning-power change returns (True, reason)."""
    if not event:
        return False, "empty/None event — not earning-power"
    try:
        etype, sev, blob = _txt(event)
    except Exception as exc:  # noqa: BLE001 — never crash a caller
        return False, f"unparseable event ({exc}) — treated as not earning-power"

    if not blob.strip():
        return False, "no headline/description text — not earning-power"

    # ---- HARD-FALSE overrides FIRST: a glowing structural-sounding word inside a price/flow
    #      headline must NOT trip the gate. Order matters: these veto before any TRUE check,
    #      EXCEPT a genuine RESTATEMENT (which changes the earnings base and wins). ----
    restate_hit = _hit(blob, _RESTATEMENT)

    flow_hit = _hit(blob, _OWNERSHIP_FLOW)
    if flow_hit and not restate_hit:
        return False, f"ownership-flow signal ('{flow_hit}') — flow, not earning power; IV unchanged"

    rating_hit = _hit(blob, _RATING_ACTION)
    if rating_hit and not restate_hit:
        return False, f"rating action ('{rating_hit}') — financing/opinion, not earning power; IV unchanged"

    index_hit = _hit(blob, _INDEX)
    if index_hit and not restate_hit:
        return False, f"index event ('{index_hit}') — flow, not earning power; IV unchanged"

    capalloc_hit = _hit(blob, _CAPITAL_ALLOCATION)
    if capalloc_hit and not restate_hit and not _hit(blob, _RESULTS_STRUCTURAL):
        # dividend/buyback with NO accompanying results delta = pure distribution decision.
        return False, (f"capital-allocation signal ('{capalloc_hit}') — distribution, not "
                       f"earning power; IV unchanged (may still be L1 news)")

    # ---- RESTATEMENT: genuinely revises the earnings base -> TRUE (even if filed as GOVERNANCE) ----
    if restate_hit:
        return True, f"restatement ('{restate_hit}') — revises the earnings base; IV re-estimate"

    # ---- GOVERNANCE (non-restatement): a verdict/risk event, NOT an IV re-estimate here.
    #      71's existing RED→AVOID escalation handles it. ----
    if etype == "GOVERNANCE":
        return False, ("GOVERNANCE event — risk/verdict signal, handled by the existing "
                       "RED→AVOID escalation, not an IV re-estimate")

    # ---- NOISE / pure price-sentiment -> FALSE ----
    price_hit = _hit(blob, _PRICE_SENTIMENT)
    if etype == "NOISE":
        return False, f"NOISE event ({price_hit or 'sentiment'}) — price/opinion, not earning power"

    # ---- TRUE checks: structural earning-power change ----
    cap_hit = _hit(blob, _CAPACITY)
    if cap_hit:
        return True, f"capacity addition ('{cap_hit}') — changes the earning base; IV re-estimate"

    order_hit = _hit(blob, _DURABLE_ORDER)
    if order_hit and etype in ("DEAL", "RESULTS", "FILING"):
        return True, f"durable order/contract ('{order_hit}') — changes the earning base; IV re-estimate"

    acq_hit = _hit(blob, _ACQUISITION)
    if acq_hit and etype in ("DEAL", "FILING", "RESULTS"):
        return True, f"acquisition ('{acq_hit}') — changes the earning base; IV re-estimate"

    if etype == "RESULTS":
        res_hit = _hit(blob, _RESULTS_STRUCTURAL)
        if res_hit:
            # a structural delta in a MATERIAL results row -> earning power.
            return True, f"results structural delta ('{res_hit}') — earning power; IV re-estimate"
        return False, "RESULTS event with no structural-delta keyword — IV unchanged"

    # ---- everything else (e.g. a plain FILING with no structural signal) -> FALSE ----
    if price_hit:
        return False, f"price/sentiment signal ('{price_hit}') — not earning power; IV unchanged"
    return False, f"{etype or 'UNKNOWN'} event with no earning-power signal — IV unchanged"


# ---------------------------------------------------------------------------
# Self-test (offline; pure logic)
# ---------------------------------------------------------------------------
def _test() -> int:
    print("=" * 70)
    print("coln_iv_event_gate.py --test  (pure logic; earning-power discriminator)")
    print("=" * 70)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    def ev(et, sev, hl, desc=""):
        return {"event_type": et, "severity": sev, "headline": hl, "description": desc}

    # ---- FALSE: price move ----
    b, r = is_earning_power_event(
        ev("NOISE", "INFO", "Sterlite Faces Profit Booking After Rally",
           "shares fell 5% due to profit-booking after a significant rally"))
    check(f"price move -> False  [{r[:54]}]", b is False)

    # ---- FALSE: FII / MF flow (FILING/MATERIAL but ownership flow) ----
    b, r = is_earning_power_event(
        ev("FILING", "MATERIAL", "Reliance FII Stake Rises",
           "FII stake increased to 12% and mutual fund stake up this quarter"))
    check(f"FII/MF flow -> False  [{r[:54]}]", b is False)

    b, r = is_earning_power_event(
        ev("NOISE", "INFO", "Motilal Oswal Mutual Fund acquired 36.48 lakh shares",
           "fund bought shares in the open market"))
    check(f"fund buys lakh shares -> False  [{r[:48]}]", b is False)

    # ---- FALSE: broker rating / target price ----
    b, r = is_earning_power_event(
        ev("NOISE", "INFO", "Bharat Electronics Shows Strong Performance",
           "Bajaj Broking recommends it as a top buy with target price 585"))
    check(f"broker rating/target -> False  [{r[:48]}]", b is False)

    # ---- FALSE: credit rating action ----
    b, r = is_earning_power_event(
        ev("FILING", "MATERIAL", "ICRA upgrades rating", "rating upgrade to AA from AA-"))
    check(f"credit-rating action -> False  [{r[:48]}]", b is False)

    # ---- FALSE: "buy call" ----
    b, r = is_earning_power_event(
        ev("NOISE", "INFO", "Stock in focus: analyst issues buy call",
           "brokerage flags a buy call ahead of results"))
    check(f"buy call -> False  [{r[:48]}]", b is False)

    # ---- FALSE: dividend / buyback (capital allocation, not earning power) ----
    b, r = is_earning_power_event(
        ev("FILING", "MATERIAL", "Board approves interim dividend",
           "declares interim dividend of Rs 4 per share, record date set"))
    check(f"dividend -> False  [{r[:48]}]", b is False)
    b, r = is_earning_power_event(
        ev("FILING", "MATERIAL", "Board approves share buyback",
           "approves buyback worth Rs 500 crore via tender route"))
    check(f"buyback -> False  [{r[:48]}]", b is False)

    # ---- FALSE: index inclusion ----
    b, r = is_earning_power_event(
        ev("FILING", "MATERIAL", "Stock added to Nifty index",
           "nifty inclusion effective next month, index rejig"))
    check(f"index inclusion -> False  [{r[:48]}]", b is False)

    # ---- FALSE: one-off exceptional item ----
    b, r = is_earning_power_event(
        ev("RESULTS", "MATERIAL", "Profit boosted by one-time tax refund",
           "exceptional gain from a one-off tax refund this quarter"))
    check(f"one-off exceptional -> False  [{r[:48]}]", b is False)

    # ---- FALSE: GOVERNANCE (handled by existing RED escalation, not IV re-estimate) ----
    b, r = is_earning_power_event(
        ev("GOVERNANCE", "RED", "Promoter Pledges Shares",
           "promoter pledged 4% of shares to lenders"))
    check(f"governance pledge -> False (RED escalation owns it)  [{r[:40]}]", b is False)

    # ---- TRUE: capacity addition ----
    b, r = is_earning_power_event(
        ev("DEAL", "MATERIAL", "Company commissions new plant",
           "commissioned a new greenfield facility doubling capacity"))
    check(f"capacity add -> True  [{r[:54]}]", b is True)

    # ---- TRUE: margin / revenue structural delta ----
    b, r = is_earning_power_event(
        ev("RESULTS", "MATERIAL", "Q4 net profit rose 4.61% YoY",
           "net profit rose 4.61% in Q4 FY26 on higher revenue and ebitda margin expansion"))
    check(f"results structural delta -> True  [{r[:48]}]", b is True)

    # ---- TRUE: durable order-book / order win ----
    b, r = is_earning_power_event(
        ev("DEAL", "MATERIAL", "Bharat Electronics Secures Major Defence Orders",
           "bags order worth Rs 608 crore; order book now Rs 73,882 crore"))
    check(f"durable order win -> True  [{r[:48]}]", b is True)

    b, r = is_earning_power_event(
        ev("DEAL", "MATERIAL", "Sterlite Technologies Secures $1.11 Billion Deal",
           "multi-year supply agreement worth approximately $1.11 billion"))
    check(f"multi-year supply agreement -> True  [{r[:40]}]", b is True)

    # ---- TRUE: restatement (even if filed under GOVERNANCE) ----
    b, r = is_earning_power_event(
        ev("GOVERNANCE", "RED", "Company restates FY24 financials",
           "prior period restated after an accounting review; earnings base revised"))
    check(f"restatement -> True (revises earnings base)  [{r[:40]}]", b is True)

    # ---- TRUE: acquisition that changes the earning base ----
    b, r = is_earning_power_event(
        ev("DEAL", "MATERIAL", "Company to acquire rival",
           "to acquire a competitor in an all-cash deal expanding the business"))
    check(f"acquisition -> True  [{r[:48]}]", b is True)

    # ---- HARD-FALSE precedence: glowing order words inside an FII-flow headline stay False ----
    b, r = is_earning_power_event(
        ev("FILING", "MATERIAL", "FII stake rises after company wins order",
           "fii stake increased; separately the company bags order worth Rs 10 crore"))
    check(f"FII-flow veto beats order keyword -> False  [{r[:40]}]", b is False)

    # ---- but a RESTATEMENT beats an FII-flow veto (earnings base genuinely changes) ----
    b, r = is_earning_power_event(
        ev("FILING", "MATERIAL", "FII stake changes; company restates accounts",
           "fii stake decreased; the company also restated FY24 financials"))
    check(f"restatement beats FII-flow veto -> True  [{r[:40]}]", b is True)

    # ---- EDGE CASES: never crash ----
    b, r = is_earning_power_event(None)
    check("None event -> (False, reason), no crash", b is False)
    b, r = is_earning_power_event({})
    check("empty dict -> (False, reason), no crash", b is False)
    b, r = is_earning_power_event(ev("", "", "", ""))
    check("all-blank event -> (False, reason), no crash", b is False)
    b, r = is_earning_power_event({"event_type": "RESULTS"})  # missing headline/desc
    check("RESULTS with no text -> False, no crash", b is False)

    # ---- sqlite3.Row-like access path (dict supports __getitem__ already) ----
    class _RowLike:
        def __init__(self, d): self._d = d
        def __getitem__(self, k):
            if k in self._d:
                return self._d[k]
            raise KeyError(k)
    rowlike = _RowLike({"event_type": "DEAL", "severity": "MATERIAL",
                        "headline": "bags order worth Rs 500 crore", "description": ""})
    b, r = is_earning_power_event(rowlike)
    check("sqlite3.Row-like event parses -> True  [durable order]", b is True)

    print("\n" + "=" * 70)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 70)
    return 0 if ok else 1


if __name__ == "__main__":
    import sys
    if "--test" in sys.argv:
        raise SystemExit(_test())
    print(__doc__)
