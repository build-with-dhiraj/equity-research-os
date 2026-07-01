#!/usr/bin/env python3
"""84_fetch_fundamentals_timeseries.py — the SLOW-EROSION data foundation (Phase-1 ch1).

WHAT THIS IS
  A FORK of fetch_fundamentals_sweep.py that extends the single-period earning-power
  snapshot into a MULTI-PERIOD time series, so the loop can finally SEE the decay that
  the event-detector structurally can't (moat/ROIC erosion has NO headline — "no event"
  is its signature). yfinance already returns ~5 annual + ~6 quarterly statement columns;
  we read the full ANNUAL history as the backbone (quarterly optionally for a recent read)
  and compute the erosion vitals + their trends per the super-plan §③.

  It writes data/state/fundamentals_timeseries.json (gitignored state). It NEVER touches
  the LOCKED dashboard, NEVER calls 80_estimate_iv, NEVER enters the 82 re-rank path.
  It is a read-only data producer for the (later-chunk) dislocation/value-trap tests.

THE EROSION VITALS (per plan §③, all price-INDEPENDENT / earning-power only)
  * ROIC            = EBIT / (Stockholders Equity + Total Debt)   [same as the sweep's roce]
  * gross_margin    = Gross Profit / Total Revenue
  * ebit_margin     = (EBIT | Operating Income) / Total Revenue
  * fcf_conversion  = Operating Cash Flow / Net Income            (CFO/PAT quality)
  * incr_roic       = ΔNOPAT / Δinvested-capital, period-over-period (the compounding test)
                      NOPAT ≈ EBIT × (1 − tax_rate); invested capital ≈ Equity + Total Debt
  * rev_growth      = YoY revenue-growth series + a simple quality read (is growth bought
                      with FALLING returns, or accompanied by stable/rising margins & ROIC)

  Each vital's TREND is a small dict computed by compute_trend():
    {series:[...newest→oldest...], streak:int, slope:float, delta_vs_3y_avg:float, latest:float}
  Fields that cannot be computed are OMITTED — never fabricated.

THE CRACK RULE (implemented EXACTLY per plan §③; see classify_erosion)
  A single vital "cracks" only when streak + slope + delta-vs-3y-avg AGREE on a real
  deterioration (never one bad quarter). Then the name's erosion_flag is set and TIERED:

    * a vital CRACKS  <=>  declining streak (>=2 periods) AND slope<0 AND latest below its
                           trailing-3yr average by a material margin  — all three agree.
    * WATCH_EROSION   : exactly ONE vital cracks, OR a soft ROIC slip (ROIC down 300–500bps
                        with a declining streak but not a full crack of >=2 vitals).
    * EROSION         : >=2 vitals crack.
    * SEVERE_EROSION  : >=2 vitals crack AND additionally EITHER
                          (i)  ROIC collapses >500bps with a declining streak, OR
                          (ii) incremental-ROIC turns negative WHILE the firm keeps
                               reinvesting (invested capital still rising).
    * none            : nothing cracks.

  The three LOAD-BEARING spec triggers are: (a) >=2 vitals crack, (b) ROIC >500bps drop +
  declining streak, (c) negative incremental-ROIC while still reinvesting. (b) and (c) also
  fire the flag on their OWN even if <2 other vitals crack (a >500bps ROIC collapse or a
  reinvest-into-negative-returns pattern is itself decisive) — see classify_erosion.

  COVERAGE GATE: a name with coverage 'partial' or 'none' gets NO erosion_flag (erosion_flag
  = null + a note). We never invent a trend from thin data.

DESIGN — PURE FUNCTIONS, PANDAS-FREE
  The vitals math (compute_trend / classify_erosion / build_vitals / classify_direction) takes
  plain Python lists/dicts, NOT pandas objects. This makes (a) --test trivial and pandas-free,
  and (b) the exact schema reusable by the at-grade snapshot hook (Deliverable B) and the
  later trap test (85). The ONLY pandas-touching layer is _extract_series() (yfinance→lists),
  and yfinance is imported LAZILY inside fetch_one() (mirrors the sweep) so --test needs no
  yfinance/pandas at all.

TAXONOMY v1.4 DIRECTION HELPER (Deliverable C companion)
  classify_direction(title, description, taxonomy) reads _meta.direction_tags (up/down/neutral)
  and treats any GOVERNANCE-category keyword hit as direction=down. This is the helper the
  (later-chunk) value-trap test will import to tell an IMPROVING earning-power event from a
  DETERIORATING one. It is additive-safe: 70's detector never reads _meta.direction_tags.

USAGE
  python 84_fetch_fundamentals_timeseries.py --test              # fixture-driven, no network
  python 84_fetch_fundamentals_timeseries.py --ticker CAMS       # single-name live debug
  python 84_fetch_fundamentals_timeseries.py                     # full conv3-held universe
  python 84_fetch_fundamentals_timeseries.py --universe held --limit 20
  python 84_fetch_fundamentals_timeseries.py --backfill          # at-grade baseline (Deliv. B)
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import warnings
from datetime import date, datetime, timezone
from pathlib import Path

warnings.filterwarnings("ignore")

ROOT = Path("/Users/Dhiraj/dev/invest")
SCRIPT_DIR = ROOT / "data" / "scripts"
STATE_DIR = ROOT / "data" / "state"
CONFIG_DIR = ROOT / "data" / "config"
OUT = STATE_DIR / "fundamentals_timeseries.json"
AT_GRADE_OUT = STATE_DIR / "fundamentals_at_grade.json"
TAXONOMY_FILE = CONFIG_DIR / "event_taxonomy.json"

sys.path.insert(0, str(SCRIPT_DIR))

# NSE symbol overrides (verbatim from fetch_fundamentals_sweep — where the dashboard ticker
# != "<ticker>.NS" on Yahoo). Each verified against the dossier company name; a wrong listing
# would fabricate the wrong company's fundamentals.
NSE_OVERRIDES = {
    "M&M": "M&M.NS",
    "IGI": "IGIL.NS",            # International Gemological Institute (India) Ltd (FOREVER hold)
    "AJAX": "AJAXENGG.NS",       # Ajax Engineering Ltd
    "ECOS": "ECOSMOBLTY.NS",     # ECOS (India) Mobility & Hospitality Ltd
    "MSTC": "MSTCLTD.NS",        # MSTC Ltd (PSU e-commerce/e-auction)
    "SHARDA": "SHARDACROP.NS",   # Sharda Cropchem Ltd (agrochem; NOT SHARDAMOTR)
    "SHILCHAR": "SHILCTECH.NS",  # Shilchar Technologies Ltd
    "TINNA": "TINNARUBR.NS",     # Tinna Rubber & Infrastructure Ltd
}

# --- crack-rule thresholds (documented; tune-in-one-place) --------------------------------
MIN_SERIES = 3               # need >=3 annual points to judge a trend at all
CRACK_STREAK = 2             # a "declining streak" means >=2 consecutive down periods
ROIC_SOFT_BPS = 3.0          # 300bps: a soft ROIC slip (→ WATCH_EROSION, not a full crack)
ROIC_COLLAPSE_BPS = 5.0      # 500bps: the load-bearing ROIC-collapse trigger
# "materially below the 3yr avg" — vital-specific, in the vital's native unit (pct points or
# ratio). A margin/ROIC uses pct-points; fcf_conversion & incr_roic use ratio units.
DELTA_MATERIAL = {
    "roic": 1.0,             # 1.0 pct-point below trailing-3yr mean
    "gross_margin": 1.0,
    "ebit_margin": 1.0,
    "fcf_conversion": 0.10,  # 10% of a ratio unit (CFO/PAT)
    "rev_growth": 3.0,       # 3 pct-points of YoY growth deceleration vs 3yr mean
}


# --------------------------------------------------------------------------- numeric helpers
def _is_num(v) -> bool:
    try:
        f = float(v)
        return not math.isnan(f)
    except (TypeError, ValueError):
        return False


def _round(v, n=2):
    return round(v, n) if _is_num(v) else None


def _slope(series: list[float]) -> float | None:
    """Least-squares slope of `series` given OLDEST→NEWEST on the x-axis.

    `series` arrives NEWEST-first (yfinance order); we reverse to oldest→newest so a POSITIVE
    slope = improving-over-time and NEGATIVE = deteriorating. Pure Python (no numpy needed)."""
    ys = [float(x) for x in reversed(series) if _is_num(x)]
    n = len(ys)
    if n < 2:
        return None
    xs = list(range(n))
    mx = sum(xs) / n
    my = sum(ys) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        return None
    num = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    return num / denom


def _decline_streak(series: list[float]) -> int:
    """Count consecutive declining periods from the NEWEST end (series is newest-first).

    series[0] is latest. A decline = series[0] < series[1] < ... Returns the count of
    consecutive drops at the front (0 if the latest period rose or was flat)."""
    vals = [float(x) for x in series if _is_num(x)]
    streak = 0
    for i in range(len(vals) - 1):
        if vals[i] < vals[i + 1]:      # newer < older → a decline
            streak += 1
        else:
            break
    return streak


def compute_trend(series: list[float]) -> dict | None:
    """Reduce a NEWEST-first numeric series to a small trend dict.

    Returns {series, latest, streak, slope, delta_vs_3y_avg} with any uncomputable field
    OMITTED. None if the series has no usable numbers. PURE — plain lists only, no pandas."""
    clean = [float(x) for x in series if _is_num(x)]
    if not clean:
        return None
    out: dict = {"series": [round(x, 4) for x in clean], "latest": round(clean[0], 4)}
    st = _decline_streak(clean)
    out["streak"] = st
    sl = _slope(clean)
    if sl is not None:
        out["slope"] = round(sl, 4)
    # delta-vs-trailing-3yr-avg: latest minus the mean of the (up to 3) PRIOR periods.
    prior = clean[1:4]
    if prior:
        avg3 = sum(prior) / len(prior)
        out["delta_vs_3y_avg"] = round(clean[0] - avg3, 4)
    return out


def _cracks(trend: dict | None, delta_threshold: float) -> bool:
    """A vital CRACKS iff streak+slope+delta-vs-3y-avg ALL agree on deterioration.

    (>=CRACK_STREAK declining periods) AND (slope<0) AND (latest materially below its
    trailing-3yr avg). All three must agree — never one bad quarter. delta_threshold is in
    the vital's native unit (pct-points for margins/ROIC/rev-growth, ratio units for FCF)."""
    if not trend:
        return False
    streak = trend.get("streak", 0)
    slope = trend.get("slope")
    delta = trend.get("delta_vs_3y_avg")
    if slope is None or delta is None:
        return False
    return streak >= CRACK_STREAK and slope < 0 and delta <= -abs(delta_threshold)


def classify_erosion(vitals: dict, coverage: str) -> tuple[str | None, str, list[str]]:
    """Apply the §③ crack rule to a computed-vitals dict.

    Returns (erosion_flag, tier, reasons):
      * erosion_flag: the tier string when something cracks, else None (also None if
        coverage != 'full' — we never flag on thin/absent data).
      * tier: one of {'none','WATCH_EROSION','EROSION','SEVERE_EROSION'}.
      * reasons: human-readable why-lines (empty on 'none').

    PURE — takes the plain vitals dict compute_trend()/build_vitals produce; no pandas, no I/O."""
    reasons: list[str] = []
    if coverage != "full":
        return None, "none", [f"coverage={coverage}: no erosion flag (never fabricate a trend)"]

    trends = vitals.get("trends", {})
    roic_t = trends.get("roic")
    incr = vitals.get("incr_roic") or {}

    # --- which vitals crack (streak+slope+delta agree) ---
    crack_map: dict[str, bool] = {}
    for key, thr in DELTA_MATERIAL.items():
        crack_map[key] = _cracks(trends.get(key), thr)
    cracked = [k for k, v in crack_map.items() if v]
    for k in cracked:
        t = trends.get(k, {})
        reasons.append(
            f"{k} cracks: streak={t.get('streak')} slope={t.get('slope')} "
            f"Δvs3y={t.get('delta_vs_3y_avg')}"
        )

    # --- the two extra load-bearing triggers ---
    roic_collapse = False
    roic_soft = False
    if roic_t:
        st = roic_t.get("streak", 0)
        delta = roic_t.get("delta_vs_3y_avg")
        if delta is not None and st >= CRACK_STREAK:
            drop = -delta                      # positive = fell by `drop` pct-points
            if drop >= ROIC_COLLAPSE_BPS:
                roic_collapse = True
                reasons.append(f"ROIC collapse >{ROIC_COLLAPSE_BPS*100:.0f}bps with declining "
                               f"streak (Δvs3y={delta}, streak={st})")
            elif drop >= ROIC_SOFT_BPS:
                roic_soft = True
                reasons.append(f"ROIC soft slip {ROIC_SOFT_BPS*100:.0f}-{ROIC_COLLAPSE_BPS*100:.0f}"
                               f"bps with declining streak (Δvs3y={delta}, streak={st})")

    incr_negative_reinvesting = False
    if incr.get("latest") is not None and incr.get("latest") < 0 and incr.get("still_reinvesting"):
        incr_negative_reinvesting = True
        reasons.append(f"incremental-ROIC negative ({incr.get('latest')}) WHILE still "
                       f"reinvesting (invested capital rising) — value-destructive compounding")

    n_crack = len(cracked)

    # --- tiering (the load-bearing triggers can fire on their own) ---
    flag = None
    tier = "none"
    severe = (n_crack >= 2) and (roic_collapse or incr_negative_reinvesting)
    if severe:
        tier = "SEVERE_EROSION"
    elif n_crack >= 2:
        tier = "EROSION"
    elif roic_collapse or incr_negative_reinvesting:
        # a decisive single-signal deterioration even if <2 other vitals crack
        tier = "EROSION"
        reasons.append("EROSION on a decisive single trigger (ROIC>500bps collapse or "
                       "reinvest-into-negative-returns), even with <2 vital cracks")
    elif n_crack == 1 or roic_soft:
        tier = "WATCH_EROSION"

    if tier != "none":
        flag = tier
    else:
        reasons.append("no crack: fewer than the required signals agree")
    return flag, tier, reasons


# --------------------------------------------------------------------------- vitals assembly
def build_vitals(raw: dict) -> dict:
    """Turn RAW multi-period series (plain lists, newest-first) into computed trends + vitals.

    `raw` schema (each a newest-first list, any may be short/missing):
      {revenue, gross_profit, ebit, net_income, cfo, equity, debt, tax_rate}
    Returns {raw, trends:{roic,gross_margin,ebit_margin,fcf_conversion,rev_growth}, incr_roic}.
    PURE — plain Python only; the yfinance→lists extraction is done elsewhere. Never fabricates
    (a period with a ~0 denominator yields no ratio for that period)."""
    revenue = raw.get("revenue", []) or []
    gross = raw.get("gross_profit", []) or []
    ebit = raw.get("ebit", []) or []
    ni = raw.get("net_income", []) or []
    cfo = raw.get("cfo", []) or []
    equity = raw.get("equity", []) or []
    debt = raw.get("debt", []) or []
    tax_rate = raw.get("tax_rate", []) or []

    n = max(len(revenue), len(ebit), len(ni), len(equity), 0)

    def at(lst, i):
        return lst[i] if i < len(lst) and _is_num(lst[i]) else None

    # ---- per-period ratios (newest-first) ----
    roic_s, gm_s, em_s, fcfc_s = [], [], [], []
    invested_s, nopat_s = [], []
    for i in range(n):
        eq = at(equity, i)
        db = at(debt, i) or 0.0
        eb = at(ebit, i)
        rev = at(revenue, i)
        gp = at(gross, i)
        cf = at(cfo, i)
        pat = at(ni, i)
        tr = at(tax_rate, i)

        invested = (eq + db) if _is_num(eq) else None
        if invested is not None and invested > 0:
            invested_s.append(invested)
            if _is_num(eb):
                roic_s.append(round(eb / invested * 100, 4))
        # NOPAT for incremental-ROIC (EBIT × (1 − tax_rate); tax_rate defaults to 0.25 if absent)
        if _is_num(eb):
            trr = tr if (_is_num(tr) and 0 <= tr < 1) else 0.25
            nopat_s.append(round(eb * (1 - trr), 4))
        if _is_num(rev) and rev != 0:
            if _is_num(gp):
                gm_s.append(round(gp / rev * 100, 4))
            if _is_num(eb):
                em_s.append(round(eb / rev * 100, 4))
        if _is_num(pat) and pat != 0 and _is_num(cf):
            fcfc_s.append(round(cf / pat, 4))

    # ---- YoY revenue-growth series (newest-first pairs) ----
    rev_growth_s = []
    for i in range(len(revenue) - 1):
        cur, prev = at(revenue, i), at(revenue, i + 1)
        if cur is not None and prev is not None and prev != 0:
            rev_growth_s.append(round((cur - prev) / abs(prev) * 100, 4))

    trends: dict = {}
    for key, s in (
        ("roic", roic_s), ("gross_margin", gm_s), ("ebit_margin", em_s),
        ("fcf_conversion", fcfc_s), ("rev_growth", rev_growth_s),
    ):
        tr = compute_trend(s)
        if tr:
            trends[key] = tr

    # ---- incremental ROIC = ΔNOPAT / Δinvested-capital (latest period-over-period) ----
    incr: dict = {}
    if len(nopat_s) >= 2 and len(invested_s) >= 2:
        d_nopat = nopat_s[0] - nopat_s[1]
        d_inv = invested_s[0] - invested_s[1]
        if abs(d_inv) > 1e-9:
            incr["latest"] = round(d_nopat / d_inv, 4)
            incr["still_reinvesting"] = bool(d_inv > 0)   # invested capital rose
            incr["d_nopat"] = round(d_nopat, 2)
            incr["d_invested"] = round(d_inv, 2)
        # full series for context (period-over-period)
        series = []
        for i in range(min(len(nopat_s), len(invested_s)) - 1):
            di = invested_s[i] - invested_s[i + 1]
            if abs(di) > 1e-9:
                series.append(round((nopat_s[i] - nopat_s[i + 1]) / di, 4))
        if series:
            incr["series"] = series

    # ---- revenue-growth QUALITY read (is growth bought with falling returns?) ----
    rev_quality = None
    rt = trends.get("rev_growth")
    roict = trends.get("roic")
    emt = trends.get("ebit_margin")
    if rt is not None:
        growing = (rt.get("latest") or 0) > 0
        roic_falling = bool(roict and roict.get("slope") is not None and roict["slope"] < 0)
        margin_falling = bool(emt and emt.get("slope") is not None and emt["slope"] < 0)
        if growing and (roic_falling or margin_falling):
            rev_quality = "growth-with-declining-returns"   # the value-destructive pattern
        elif growing:
            rev_quality = "growth-with-stable-or-rising-returns"
        else:
            rev_quality = "no-growth-or-declining-revenue"

    vitals: dict = {"raw": raw, "trends": trends}
    if incr:
        vitals["incr_roic"] = incr
    if rev_quality:
        vitals["rev_growth_quality"] = rev_quality
    return vitals


# --------------------------------------------------------------------------- yfinance layer
def _series(df, *rows, limit=6) -> list[float]:
    """Newest-first numeric series for the FIRST of `rows` present in df (pandas layer ONLY).

    yfinance columns are already newest→oldest. We drop NaN cells but keep positional order.
    Returns [] if none of the rows are present or all cells are NaN."""
    if df is None or getattr(df, "empty", True):
        return []
    for r in rows:
        if r in df.index:
            vals = []
            for col in list(df.columns)[:limit]:
                try:
                    v = df.loc[r, col]
                except Exception:
                    v = None
                if _is_num(v):
                    vals.append(float(v))
            if vals:
                return vals
    return []


def _extract_raw(inc, bs, cf) -> dict:
    """Pull the raw multi-period series (plain lists, newest-first) from yfinance frames.

    This is the ONLY pandas-touching function. Everything downstream is pure. Tax rate is
    derived per-period from Tax Provision / Pretax Income when both are present."""
    revenue = _series(inc, "Total Revenue", "Operating Revenue")
    gross = _series(inc, "Gross Profit")
    ebit = _series(inc, "EBIT", "Operating Income")
    ni = _series(inc, "Net Income", "Net Income Common Stockholders",
                 "Net Income From Continuing Operation Net Minority Interest")
    pretax = _series(inc, "Pretax Income", "Pre Tax Income")
    tax = _series(inc, "Tax Provision", "Income Tax Expense")
    equity = _series(bs, "Stockholders Equity", "Common Stock Equity")
    debt = _series(bs, "Total Debt", "Long Term Debt")
    cfo = _series(cf, "Operating Cash Flow", "Cash Flow From Continuing Operating Activities",
                  "Total Cash From Operating Activities")

    tax_rate = []
    for i in range(min(len(tax), len(pretax))):
        if _is_num(pretax[i]) and pretax[i] != 0 and _is_num(tax[i]):
            tr = tax[i] / pretax[i]
            tax_rate.append(round(tr, 4) if 0 <= tr < 1 else 0.25)

    raw = {
        "revenue": revenue, "gross_profit": gross, "ebit": ebit, "net_income": ni,
        "cfo": cfo, "equity": equity, "debt": debt, "tax_rate": tax_rate,
    }
    return {k: v for k, v in raw.items() if v}


def _assess_coverage(raw: dict) -> tuple[str, list[str]]:
    """coverage = full|partial|none + notes. 'full' needs >=MIN_SERIES annual points for the
    ROIC backbone (equity+ebit) AND a margin OR fcf signal. Thin data → partial; nothing → none."""
    notes: list[str] = []
    eq = raw.get("equity", [])
    eb = raw.get("ebit", [])
    rev = raw.get("revenue", [])
    ni = raw.get("net_income", [])
    if not any([eq, eb, rev, ni]):
        return "none", ["no income/balance statement rows populated"]

    roic_pts = min(len(eq), len(eb))
    if roic_pts < MIN_SERIES:
        notes.append(f"ROIC backbone has only {roic_pts} periods (< {MIN_SERIES}); "
                     f"trend/crack judgment suppressed")
        return "partial", notes
    has_margin = bool(raw.get("gross_profit") or (raw.get("ebit") and raw.get("revenue")))
    has_fcf = bool(raw.get("cfo") and raw.get("net_income"))
    if not (has_margin or has_fcf):
        notes.append("no margin and no FCF-conversion signal; ROIC-only coverage")
        return "partial", notes
    return "full", notes


def fetch_one(ticker: str) -> dict:
    """Multi-period erosion-vitals record for ONE ticker (STATEMENTS ONLY).

    Returns a per-ticker record dict (always — with coverage:'none' + a note if unfetchable,
    NEVER fabricated numbers). yfinance is imported LAZILY here so --test/pure-logic need no
    yfinance/pandas (mirrors fetch_fundamentals_sweep)."""
    import yfinance as yf                       # LAZY — pure logic + --test never import this

    sym = NSE_OVERRIDES.get(ticker.upper(), f"{ticker.upper()}.NS")
    as_of = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    base = {"symbol": sym, "source": "yfinance-statements", "as_of": as_of}

    t = yf.Ticker(sym)
    try:
        inc = t.income_stmt
        bs = t.balance_sheet
        cf = t.cashflow
    except Exception as exc:
        return {**base, "coverage": "none", "coverage_notes": [f"statements fetch failed: {exc}"],
                "erosion_flag": None, "tier": "none"}

    raw = _extract_raw(inc, bs, cf)
    coverage, notes = _assess_coverage(raw)
    if coverage == "none":
        return {**base, "coverage": "none", "coverage_notes": notes,
                "erosion_flag": None, "tier": "none"}

    vitals = build_vitals(raw)
    flag, tier, reasons = classify_erosion(vitals, coverage)
    return {
        **base,
        "coverage": coverage,
        "coverage_notes": notes,
        "raw": vitals["raw"],
        "trends": vitals["trends"],
        **({"incr_roic": vitals["incr_roic"]} if "incr_roic" in vitals else {}),
        **({"rev_growth_quality": vitals["rev_growth_quality"]}
           if "rev_growth_quality" in vitals else {}),
        "erosion_flag": flag,
        "tier": tier,
        "erosion_reasons": reasons,
    }


# --------------------------------------------------------------------------- direction tags (v1.4)
def load_taxonomy(path: Path = TAXONOMY_FILE) -> dict:
    return json.loads(path.read_text())


def classify_direction(title: str, description: str, taxonomy: dict) -> str:
    """Classify a news item's earning-power DIRECTION → 'up' | 'down' | 'neutral'.

    Reads _meta.direction_tags (v1.4 additive block). ADDITIONALLY: any GOVERNANCE-category
    keyword hit is treated as direction=down (governance-RED = deteriorating). Precedence:
    a GOVERNANCE/down signal or an explicit down keyword wins over up; up wins over neutral;
    neutral is the floor. This is what the (later-chunk) value-trap test consumes to tell an
    IMPROVING event from a DETERIORATING one. PURE — no I/O beyond the passed dict.

    Additive-safety: 70's load_taxonomy() never reads _meta.direction_tags, so shipping this
    block cannot change the detector's behaviour."""
    text = f"{title or ''} {description or ''}".lower()
    meta = taxonomy.get("_meta", {})
    tags = meta.get("direction_tags", {})
    up_kw = [k.lower() for k in tags.get("up", [])]
    down_kw = [k.lower() for k in tags.get("down", [])]
    neutral_kw = [k.lower() for k in tags.get("neutral", [])]

    # governance-category hit → down (deteriorating), same keyword set the detector uses
    gov_kw = [k.lower() for k in taxonomy.get("categories", {})
              .get("GOVERNANCE", {}).get("keywords", [])]
    gov_down = any(k in text for k in gov_kw)

    has_down = gov_down or any(k in text for k in down_kw)
    has_up = any(k in text for k in up_kw)
    has_neutral = any(k in text for k in neutral_kw)

    if has_down:
        return "down"
    if has_up:
        return "up"
    if has_neutral:
        return "neutral"
    return "neutral"


# --------------------------------------------------------------------------- universe
def resolve_universe(args) -> list[str]:
    if args.ticker:
        return [args.ticker.strip().upper()]
    if args.tickers:
        return [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    from held_universe import sweep_tickers, held_tickers
    from dossier_fm import load_all_dossiers, get_conviction

    mode = args.universe
    if mode == "sweep":
        uni = sweep_tickers()
    elif mode == "held":
        uni = held_tickers()
    else:  # conv3-held (default) — conviction>=3 UNION held (kept cheap, ~90-150 names)
        held = held_tickers()
        conv3 = {t for t, (p, fm, tx) in load_all_dossiers().items() if get_conviction(fm) >= 3}
        uni = conv3 | held
    out = sorted(uni)
    if args.limit:
        out = out[: args.limit]
    return out


# --------------------------------------------------------------------------- backfill (Deliverable B)
def _snapshot_record(rec: dict, *, grade_date: str, baseline: bool) -> dict:
    """Shape a fetch_one() record into an at-grade snapshot row (schema 85 will diff against)."""
    keep = {k: rec[k] for k in ("symbol", "source", "as_of", "coverage", "coverage_notes",
                                "raw", "trends", "incr_roic", "rev_growth_quality") if k in rec}
    return {"grade_date": grade_date, "as_of": rec.get("as_of"),
            "baseline_backfill": baseline, "vitals": keep,
            "source": rec.get("source"), "coverage": rec.get("coverage")}


def run_backfill() -> int:
    """One-time GO-FORWARD baseline: snapshot CURRENT vitals for every graded dossier name.

    Writes fundamentals_at_grade.json keyed by ticker, each labelled baseline_backfill:true +
    as_of:<today>. HONEST CAVEAT: this is a go-forward reference baseline, NOT the true
    at-grade vitals (existing names were graded before the snapshot hook existed). Degrade-safe
    per name: a name yfinance can't cover → coverage:none, no fabricated vitals, never crashes."""
    from dossier_fm import load_all_dossiers
    try:
        import yfinance  # noqa: F401
        have_yf = True
    except Exception as exc:
        have_yf = False
        print(f"[backfill][WARN] yfinance not importable ({exc}) — writing coverage:none rows "
              f"for every graded name (degrade-safe, no fabrication).", file=sys.stderr)

    all_d = load_all_dossiers()
    graded = {t: fm for t, (p, fm, tx) in all_d.items() if fm.get("graded")}
    today = date.today().isoformat()
    store: dict = {}
    if AT_GRADE_OUT.exists():
        try:
            store = json.loads(AT_GRADE_OUT.read_text())
        except (OSError, json.JSONDecodeError):
            store = {}

    cov = {"full": 0, "partial": 0, "none": 0}
    print(f"[backfill] {len(graded)} graded dossier names → {AT_GRADE_OUT}")
    for i, (tk, fm) in enumerate(sorted(graded.items()), 1):
        gdate = fm.get("graded") or today
        if not have_yf:
            rec = {"symbol": tk, "source": "yfinance-unavailable", "as_of": today,
                   "coverage": "none", "coverage_notes": ["yfinance not importable at backfill"]}
        else:
            try:
                rec = fetch_one(tk)
            except Exception as exc:            # degrade-safe per name
                rec = {"symbol": tk, "source": "yfinance-statements", "as_of": today,
                       "coverage": "none", "coverage_notes": [f"fetch error: {exc}"]}
        c = rec.get("coverage", "none")
        cov[c] = cov.get(c, 0) + 1
        store[tk] = _snapshot_record(rec, grade_date=gdate, baseline=True)
        print(f"  [{i:3d}/{len(graded)}] {tk:14s} coverage={c}")
        if have_yf and i < len(graded):
            time.sleep(0.25)

    meta = {"generated_at": datetime.now(timezone.utc).isoformat(),
            "kind": "baseline_backfill",
            "note": "GO-FORWARD reference baseline (current vitals), NOT true at-grade vitals — "
                    "existing names were graded before the snapshot hook existed.",
            "graded_names": len(graded), "coverage": cov, "yfinance_available": have_yf}
    payload = dict(store)
    payload["_meta"] = meta
    AT_GRADE_OUT.parent.mkdir(parents=True, exist_ok=True)
    AT_GRADE_OUT.write_text(json.dumps(payload, indent=2))
    print("\n" + "=" * 64)
    print(f"BACKFILL  names={len(graded)}  full={cov['full']} partial={cov['partial']} "
          f"none={cov['none']}  yfinance={'yes' if have_yf else 'NO'}")
    print(f"WROTE     {AT_GRADE_OUT}")
    print("=" * 64)
    return 0


# --------------------------------------------------------------------------- driver
def run_universe(args) -> int:
    try:
        import yfinance  # noqa: F401
    except ImportError:
        print("[fatal] yfinance not importable — restore deps into the .venv "
              "(uv pip install --python .venv/bin/python yfinance pandas). "
              "The fixture --test needs no yfinance; the live sweep does.", file=sys.stderr)
        return 2

    universe = resolve_universe(args)
    out_path = Path(args.out)
    store: dict = {}
    covered = {"full": 0, "partial": 0, "none": 0}
    cracked: list[str] = []
    skipped: list[dict] = []
    single = bool(args.ticker)

    print(f"[timeseries] {len(universe)} tickers → {out_path}")
    for i, tk in enumerate(universe, 1):
        try:
            rec = fetch_one(tk)
        except Exception as exc:                # degrade-safe: never crash the sweep
            rec = {"symbol": tk, "source": "yfinance-statements",
                   "as_of": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                   "coverage": "none", "coverage_notes": [f"unexpected: {exc}"],
                   "erosion_flag": None, "tier": "none"}
        store[tk] = rec
        c = rec.get("coverage", "none")
        covered[c] = covered.get(c, 0) + 1
        if rec.get("erosion_flag"):
            cracked.append(tk)
        if c == "none":
            skipped.append({"ticker": tk, "reason": "; ".join(rec.get("coverage_notes", []))})
        flag = rec.get("erosion_flag") or "-"
        print(f"  [{i:3d}/{len(universe)}] {tk:14s} coverage={c:7s} flag={flag}")
        if single:
            print(json.dumps(rec, indent=2))
        if i < len(universe):
            time.sleep(args.sleep)

    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "yfinance-statements",
        "universe": args.universe if not (args.ticker or args.tickers) else "explicit",
        "universe_size": len(universe),
        "covered": covered["full"] + covered["partial"],
        "coverage": covered,
        "cracked_count": len(cracked),
        "cracked": cracked,
        "skipped": skipped,
    }
    payload = dict(store)
    payload["_meta"] = meta

    if not single:                              # a --ticker debug run shouldn't overwrite the store
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2))
        print("\n" + "=" * 64)
        print(f"COVERAGE  full={covered['full']} partial={covered['partial']} "
              f"none={covered['none']}  cracked={len(cracked)}")
        print(f"WROTE     {out_path}")
        print("=" * 64)
    return 0


# --------------------------------------------------------------------------- self-test
def _syn_series(start, step, n):
    """Helper: build an OLDEST→NEWEST value list then return NEWEST-first (yfinance order)."""
    vals = [round(start + step * i, 4) for i in range(n)]
    return list(reversed(vals))


def test_mode() -> None:
    print("=" * 60)
    print("84_fetch_fundamentals_timeseries.py  --test  (pandas-free, no network)")
    print("=" * 60)

    # ---------- compute_trend basics ----------
    # rising over time (oldest 10 → newest 18): newest-first = [18,16,14,12,10]
    up = compute_trend([18, 16, 14, 12, 10])
    assert up["latest"] == 18 and up["streak"] == 0 and up["slope"] > 0, up
    # declining over time (oldest 20 → newest 12): newest-first = [12,14,16,18,20]
    down = compute_trend([12, 14, 16, 18, 20])
    assert down["latest"] == 12 and down["streak"] == 4 and down["slope"] < 0, down
    assert down["delta_vs_3y_avg"] < 0, down
    flat = compute_trend([15, 15, 15, 15])
    assert flat["streak"] == 0 and abs(flat["slope"]) < 1e-9, flat
    assert compute_trend([]) is None
    print("[PASS] compute_trend: rising/declining/flat streak+slope+delta")

    # ---------- _cracks: all three must agree ----------
    assert _cracks(down, DELTA_MATERIAL["roic"]) is True         # streak+slope+delta agree
    assert _cracks(up, DELTA_MATERIAL["roic"]) is False          # improving
    assert _cracks(flat, DELTA_MATERIAL["roic"]) is False        # no slope, no delta
    one_bad = compute_trend([14, 20, 20, 20])                    # one bad latest, streak=1
    assert one_bad["streak"] == 1
    assert _cracks(one_bad, DELTA_MATERIAL["roic"]) is False, "one bad quarter must NOT crack"
    print("[PASS] _cracks: needs streak+slope+delta agreement (one bad quarter never cracks)")

    # ---------- classify_erosion: coverage gate ----------
    f, tier, _ = classify_erosion({"trends": {}}, "partial")
    assert f is None and tier == "none", "partial coverage must NOT flag"
    f, tier, _ = classify_erosion({"trends": {}}, "none")
    assert f is None and tier == "none", "none coverage must NOT flag"
    print("[PASS] classify_erosion: coverage partial/none → no flag (never fabricate)")

    # ---------- clean compounder → none ----------
    clean_raw = {
        "revenue":   _syn_series(1000, 150, 5),      # growing
        "gross_profit": _syn_series(600, 95, 5),     # margins stable/rising
        "ebit":      _syn_series(300, 50, 5),
        "net_income": _syn_series(220, 40, 5),
        "cfo":       _syn_series(240, 45, 5),
        "equity":    _syn_series(800, 120, 5),
        "debt":      [50, 50, 50, 50, 50],
        "tax_rate":  [0.25, 0.25, 0.25, 0.25, 0.25],
    }
    cv = build_vitals(clean_raw)
    f, tier, reasons = classify_erosion(cv, "full")
    assert tier == "none", ("clean compounder wrongly flagged", tier, reasons)
    assert cv.get("rev_growth_quality") == "growth-with-stable-or-rising-returns", cv.get("rev_growth_quality")
    print("[PASS] clean compounder → tier none, growth-with-rising-returns")

    # ---------- exactly 2 vitals crack, NO severe trigger → plain EROSION ----------
    # gross_margin + fcf_conversion crack (both slip modestly), but ROIC does NOT collapse
    # >500bps and incremental-ROIC stays positive → the tier boundary is plain EROSION.
    erode2_raw = {
        "revenue":   [1300, 1240, 1180, 1120, 1060],   # revenue grows
        # gross margin slips: 55.4% → prior-avg ~60% (~4.5pp crack), streak declining
        "gross_profit": [720, 726, 720, 694, 636],
        # ebit margin roughly FLAT (~30%) so ebit_margin does NOT crack
        "ebit":      [390, 372, 354, 336, 318],
        "net_income": [300, 300, 300, 300, 300],
        # fcf conversion slips: 0.70 → prior avg ~0.95 (>0.10 crack), declining streak
        "cfo":       [210, 240, 270, 285, 288],
        "equity":    [1000, 990, 980, 970, 960],       # ~flat → ROIC not collapsing >500bps
        "debt":      [0, 0, 0, 0, 0],
        "tax_rate":  [0.25, 0.25, 0.25, 0.25, 0.25],
    }
    ev = build_vitals(erode2_raw)
    f, tier, reasons = classify_erosion(ev, "full")
    n_gm = _cracks(ev["trends"].get("gross_margin"), DELTA_MATERIAL["gross_margin"])
    n_fcf = _cracks(ev["trends"].get("fcf_conversion"), DELTA_MATERIAL["fcf_conversion"])
    assert n_gm and n_fcf, ("expected gross_margin + fcf_conversion to crack", ev["trends"])
    assert tier == "EROSION", ("exactly 2 non-severe cracks should be plain EROSION", tier, reasons)
    assert f == "EROSION"
    print(f"[PASS] exactly 2 vitals crack (no severe trigger) → {tier}")

    # ---------- ≥2 cracks + a severe trigger → SEVERE_EROSION ----------
    erode_raw = {
        "revenue":   [1000, 1000, 1000, 1000, 1000],
        "gross_profit": _syn_series(600, -30, 5),    # gross margin falling (newest lowest)
        "ebit":      _syn_series(300, -40, 5),       # ebit + roic falling hard (>500bps)
        "net_income": _syn_series(220, -25, 5),
        "cfo":       _syn_series(240, -30, 5),
        "equity":    [900, 880, 860, 840, 820],      # equity slightly rising over time
        "debt":      [100, 100, 100, 100, 100],
        "tax_rate":  [0.25, 0.25, 0.25, 0.25, 0.25],
    }
    sev = build_vitals(erode_raw)
    f, tier, reasons = classify_erosion(sev, "full")
    assert tier == "SEVERE_EROSION", ("≥2 cracks + ROIC>500bps should be SEVERE", tier, reasons)
    assert f == "SEVERE_EROSION"
    print(f"[PASS] ≥2 vitals crack + severe trigger → {tier}  ({len(reasons)} reasons)")

    # ---------- ROIC >500bps collapse with declining streak → flag fires ----------
    # Build a raw set where ONLY ROIC collapses hard (margins/fcf stable), to prove the
    # single-trigger ROIC-collapse path fires even without 2 other cracks.
    collapse_raw = {
        "revenue":   [1000, 1000, 1000, 1000, 1000],
        "gross_profit": [600, 600, 600, 600, 600],   # gross margin flat
        # EBIT drops so ROIC (EBIT/(eq+debt)) collapses > 500bps with a declining streak
        "ebit":      [180, 240, 300, 360, 420],      # newest 180 → oldest 420 (falling)
        "net_income": [150, 150, 150, 150, 150],
        "cfo":       [150, 150, 150, 150, 150],       # fcf conversion flat
        "equity":    [1000, 1000, 1000, 1000, 1000],
        "debt":      [0, 0, 0, 0, 0],
        "tax_rate":  [0.25, 0.25, 0.25, 0.25, 0.25],
    }
    cvv = build_vitals(collapse_raw)
    roic_series = cvv["trends"]["roic"]["series"]
    # ROIC newest=18%, 3yr-prior-avg=(24+30+36)/3=30% → drop 12pp >> 500bps, streak=4
    assert roic_series[0] == 18.0, roic_series
    f, tier, reasons = classify_erosion(cvv, "full")
    assert f is not None and tier in ("EROSION", "SEVERE_EROSION"), ("ROIC>500bps collapse must flag", tier, reasons)
    assert any("collapse" in r for r in reasons), reasons
    print(f"[PASS] ROIC >500bps collapse + declining streak → {tier}")

    # ---------- incremental-ROIC negative while reinvesting → SEVERE trigger ----------
    # NOPAT falling while invested capital rising → ΔNOPAT<0, Δinvested>0 → incr_roic<0
    incr_raw = {
        "revenue":   _syn_series(1000, 100, 5),
        "gross_profit": _syn_series(500, 40, 5),
        "ebit":      [200, 230, 260, 290, 320],      # NOPAT falling (newest 200 < prior 230)
        "net_income": [150, 170, 190, 210, 230],
        "cfo":       [150, 170, 190, 210, 230],
        "equity":    [1400, 1200, 1000, 800, 600],   # invested capital RISING (newest highest)
        "debt":      [0, 0, 0, 0, 0],
        "tax_rate":  [0.25, 0.25, 0.25, 0.25, 0.25],
    }
    iv = build_vitals(incr_raw)
    assert iv["incr_roic"]["latest"] < 0, iv["incr_roic"]
    assert iv["incr_roic"]["still_reinvesting"] is True, iv["incr_roic"]
    f, tier, reasons = classify_erosion(iv, "full")
    assert f is not None, ("neg incremental-ROIC while reinvesting must flag", tier, reasons)
    assert any("incremental-ROIC negative" in r for r in reasons), reasons
    print(f"[PASS] negative incremental-ROIC while reinvesting → {tier}")

    # ---------- soft ROIC slip (300–500bps) → WATCH_EROSION ----------
    # Isolate ROIC: keep EBIT margin FLAT (ebit tracks revenue), FCF conversion flat, but let
    # the invested-capital denominator (equity) RISE so ROIC=EBIT/(equity+debt) slips ~4pp.
    # This exercises the soft-slip branch WITHOUT cracking a second vital.
    soft_raw = {
        "revenue":   [1420, 1360, 1300, 1240, 1180],   # revenue grows (margin stays flat)
        "gross_profit": [852, 816, 780, 744, 708],      # gross margin flat at 60%
        "ebit":      [426, 408, 390, 372, 354],         # ebit margin flat at 30% → no margin crack
        "net_income": [320, 306, 293, 279, 266],
        "cfo":       [320, 306, 293, 279, 266],          # fcf conversion flat at 1.0
        # equity rises faster than EBIT → ROIC: 426/1200=35.5% newest vs prior-3 avg ~38.8%
        # → Δ≈ -3.3pp (inside the 300–500bps SOFT band, below the 500bps collapse trigger)
        "equity":    [1200, 1080, 1000, 940, 895],
        "debt":      [0, 0, 0, 0, 0],
        "tax_rate":  [0.25, 0.25, 0.25, 0.25, 0.25],
    }
    sv = build_vitals(soft_raw)
    # sanity: ebit_margin must NOT crack (flat), only ROIC softly slips
    assert not _cracks(sv["trends"].get("ebit_margin"), DELTA_MATERIAL["ebit_margin"]), \
        ("ebit_margin should be flat in the soft-slip fixture", sv["trends"].get("ebit_margin"))
    f, tier, reasons = classify_erosion(sv, "full")
    assert tier == "WATCH_EROSION", ("soft ROIC slip should be WATCH_EROSION", tier, reasons)
    print(f"[PASS] soft ROIC slip 300-500bps (ROIC-only) → {tier}")

    # ---------- direction tags (taxonomy v1.4) ----------
    tax = load_taxonomy()
    assert "direction_tags" in tax.get("_meta", {}), "taxonomy v1.4 must carry _meta.direction_tags"
    d_up = classify_direction("Net profit jumps 40% YoY on record volumes", "", tax)
    assert d_up == "up", ("profit jumps → up", d_up)
    d_down = classify_direction("Company cuts FY guidance, margins compress", "", tax)
    assert d_down == "down", ("guidance cut + margin compression → down", d_down)
    d_gov = classify_direction("SEBI opens probe into company; auditor resigns", "", tax)
    assert d_gov == "down", ("governance-RED headline → down", d_gov)
    d_gov2 = classify_direction("Forensic audit ordered after irregularities", "", tax)
    assert d_gov2 == "down", ("forensic/irregularities → down", d_gov2)
    d_neu = classify_direction("Board appoints new independent director", "", tax)
    assert d_neu == "neutral", ("board appointment → neutral", d_neu)
    print("[PASS] direction tags: profit-jumps=up, guidance-cut=down, SEBI-probe=down, "
          "forensic=down, board-appoint=neutral")

    # ---------- snapshot record shape (matches per-ticker timeseries record) ----------
    rec = {"symbol": "TEST.NS", "source": "yfinance-statements", "as_of": "2026-07-01",
           "coverage": "full", "coverage_notes": [], "raw": clean_raw,
           "trends": cv["trends"], "erosion_flag": None, "tier": "none"}
    snap = _snapshot_record(rec, grade_date="2026-01-01", baseline=True)
    assert snap["baseline_backfill"] is True and snap["grade_date"] == "2026-01-01"
    assert "raw" in snap["vitals"] and "trends" in snap["vitals"], snap
    assert snap["coverage"] == "full"
    print("[PASS] _snapshot_record shape (raw + trends, labelled baseline)")

    print("\n" + "=" * 60)
    print("ALL TESTS PASSED")
    print("=" * 60)


# --------------------------------------------------------------------------- main
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Multi-period fundamentals time series + erosion flag.")
    ap.add_argument("--test", action="store_true", help="Fixture-driven self-test (no network).")
    ap.add_argument("--backfill", action="store_true",
                    help="Deliverable B: baseline at-grade snapshot for every graded dossier.")
    ap.add_argument("--ticker", help="Single-name live debug (prints computed vitals + flag).")
    ap.add_argument("--tickers", help="Comma-separated tickers (overrides universe).")
    ap.add_argument("--universe", choices=["conv3-held", "sweep", "held"], default="conv3-held",
                    help="Universe to sweep (default conv3-held = conviction>=3 ∪ held).")
    ap.add_argument("--limit", type=int, help="Cap the universe (smoke test).")
    ap.add_argument("--sleep", type=float, default=0.3, help="Politeness delay between tickers.")
    ap.add_argument("--out", default=str(OUT), help="Output JSON path (default data/state).")
    args = ap.parse_args(argv)

    if args.test:
        test_mode()
        return 0
    if args.backfill:
        return run_backfill()
    return run_universe(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
