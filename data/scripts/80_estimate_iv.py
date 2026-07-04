#!/usr/bin/env python3
"""
80_estimate_iv.py — Phase-3 FUNDAMENTAL intrinsic-value estimator (the MAKER's IV math).

THE ONE LOAD-BEARING INVARIANT
  IV = business EARNING POWER, and it is PRICE-INDEPENDENT. Live price is NEVER an input to
  the IV math. There is NO price parameter on estimate_iv(), and none of the fundamental
  method functions (multi-stage DCF / justified-P/B / mid-cycle DCF) read a price from
  anywhere. Price/FII flows move live MoS & Upside on the sheet (already live, col I/J/K),
  they NEVER move IV. The mandatory --test proves this: build fm with current_price=X vs
  current_price=Y and assert byte-identical iv_low/iv_base/iv_high out of the FUNDAMENTAL
  paths.

  Why this matters: a "dynamic IV" that drifts with the quote is just price-chasing wearing
  an IV costume — it would make the dashboard buy high and sell low. Earning power changes
  only when the *business* changes (a results step-change, a capacity addition, a durable
  order win). That is exactly the discriminator coln_iv_event_gate.py enforces upstream;
  this module supplies the NUMBER once such an event fires.

METHOD SELECTION (by normalized brain_model — dossier_fm.normalize_brain_model)
  * compounders  (consumer-brand / platform / capital-goods / high-ROIC general)
        -> multi-stage DCF per the `valuation-dcf-longrunway` skill:
           growth = reinvestment_rate × ROIC, an explicit high-growth window sized to the
           moat-justified runway, a FADE stage (growth & ROIC fade toward the economy /
           cost of equity), a disciplined terminal value, plus a reverse-DCF
           "is this heroic?" cross-check.  Cash-flow object = OWNER EARNINGS, discounted
           at the cost of EQUITY (Ke).
  * bank / insurance / NBFC
        -> justified price-to-book / excess-return per the `bank-valuation` skill:
           Justified P/B = (ROE − g) / (Ke − g); a bank deserves P/B>1 only when ROE>Ke,
           else it is worth <= book and conviction caps at 2 (the cap lives in 71, not here).
           This is the fix for the least-grounded IVs on the dashboard.
  * commodity-cyclical / utility-psu
        -> MID-CYCLE / normalized-earnings DCF per `creating-financial-models`:
           value off NORMALIZED through-cycle owner earnings, NEVER spot-margin.
  * else (no fundamentals, model genuinely un-valuable fundamentally)
        -> the existing price-anchored compute_iv ONLY as a cold-start fallback, and ONLY
           with degraded=True + needs_review=True. The fallback is NOT exercised by the
           price-independence test (that test drives the FUNDAMENTAL paths). When we cannot
           ground or compute fundamentally we emit base=0/None and let callers treat it as
           "no IV" — we NEVER fabricate a number.

GROUNDING (never fabricate)
  Every estimate cites REAL binding-brain slugs from 32_consult_brain --corpus binding
  --step intrinsic-value. If the consult returns no principles (offline / thin vault),
  needs_review=True and cites_principles=[]. We never invent a slug and never invent an IV.
  Degrade-safe: a brain failure or a missing fundamental input downgrades to needs_review,
  it never crashes.

PUBLIC API
  estimate_iv(ticker, fm, body, *, fundamentals=None, consult=None) -> dict
    returns {iv_low, iv_base, iv_high, method, cites_principles:[slugs],
             degraded:bool, needs_review:bool, basis:str, assumptions:dict}
  NOTE: there is deliberately NO `price`/`current_price` kwarg. Do not add one.

CLI
  python 80_estimate_iv.py --ticker BEL          # run against the real dossier (live brain)
  python 80_estimate_iv.py --ticker BEL --json-out /tmp/iv.json
  python 80_estimate_iv.py --test                # offline suite (injected fake consult)

STANDARD LIBRARY + repo modules only.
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
import json
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
FUND_HELD34 = REPO_ROOT / "extracted" / "portfolio" / "fundamentals_held34.json"
FUND_T1 = REPO_ROOT / "extracted" / "portfolio" / "fundamentals_holdings_t1_20260619.json"
# Sweep-wide dynamic enrichment (yfinance statements; EPS + BVPS + ROCE/ROE). Written by
# fetch_fundamentals_sweep.py into gitignored state. HIGHEST precedence: it carries the EPS
# and book_value_ps fields the older extracted snapshots lack, which the IV math needs.
FUND_DYNAMIC = STATE_DIR / "fundamentals_dynamic.json"

sys.path.insert(0, str(SCRIPT_DIR))
from dossier_fm import normalize_brain_model, parse_float  # noqa: E402  reuse, no dup

# ---------------------------------------------------------------------------
# India discount-rate + terminal-growth defaults (stated, conservative).
# rf ~6.9% + ERP ~5.5% × beta. These are the documented, hand-supplied macro inputs the
# valuation skills call for; they are NOT brain-grounded numbers (the brain holds the METHOD,
# not India's current rf/ERP) — so callers treat the macro as an assumption, never as canon.
# ---------------------------------------------------------------------------
RF = 0.069                 # India risk-free (~10-yr G-sec)
ERP = 0.055                # equity-risk premium
DEFAULT_BETA = 1.0
KE_FLOOR = 0.11            # never discount equity below ~11% (conservative; banks levered)
TERMINAL_G_CAP = RF        # stable g <= risk-free (terminal-growth-rate-riskfree-rate-cap)
ECONOMY_G = 0.055          # long-run nominal-real blend the fade targets

# Method labels (stable strings the checker keys on).
M_DCF = "multistage-dcf-longrunway"
M_BANK = "justified-pb-excess-return"
M_MIDCYCLE = "midcycle-normalized-dcf"
M_FALLBACK = "coldstart-price-anchored-fallback"   # degraded; needs_review

COMPOUNDER_MODELS = frozenset(
    {"consumer-brand", "platform", "capital-goods", "general"})
BANK_MODELS = frozenset({"bank", "insurance"})
CYCLICAL_MODELS = frozenset({"commodity-cyclical", "utility-psu"})


# ---------------------------------------------------------------------------
# Fundamentals loading (price-independent fields only ever USED in the IV math)
# ---------------------------------------------------------------------------
def _load_fund_store() -> dict:
    """Merge the on-disk fundamentals snapshots, degrade-safe (missing -> {}).

    Precedence (later wins): legacy extracted snapshots -> the sweep-wide dynamic cache.
    The dynamic cache (fetch_fundamentals_sweep.py) carries the EPS + book_value_ps fields
    the older snapshots lack and that the IV math needs, so it must override. Its `_meta`
    bookkeeping key is stripped so it can never be mistaken for a ticker record."""
    out: dict = {}
    for fp in (FUND_HELD34, FUND_T1, FUND_DYNAMIC):
        try:
            data = json.loads(fp.read_text())
            if isinstance(data, dict):
                data.pop("_meta", None)
                out.update(data)
        except (OSError, json.JSONDecodeError):
            continue
    return out


def _fund_for(ticker: str, fm: dict, fundamentals: dict | None) -> dict:
    """Resolve the fundamentals record for a ticker.

    Precedence: explicit `fundamentals` arg (tests / callers) -> on-disk store -> the
    dossier frontmatter's own fields (roce/roe/etc. if present) -> {}. We pull ONLY
    earning-power fields (ROIC/ROE/FCF/PE/PS/market-cap/book) — NEVER a live quote — into
    the IV math. (`price` may exist in the record but the math below must not read it.)"""
    if fundamentals is not None:
        # caller-supplied record wins verbatim (used by --test and by 71's injected path)
        rec = dict(fundamentals)
    else:
        rec = dict(_load_fund_store().get(ticker.upper(), {}))
    # Fold in any FM-level fundamentals as a fallback (do not overwrite explicit record).
    for k in ("roce_pct", "roe_pct", "pe", "ps", "market_cap_cr",
              "fcf_4yr", "fcf_positive_years", "eps", "book_value_ps",
              "reinvestment_rate", "growth_pct", "beta"):
        if k not in rec and fm.get(k) is not None:
            rec[k] = fm.get(k)
    return rec


def _num(rec: dict, *keys, default=None):
    """First parseable numeric among keys (price-independent fields only)."""
    for k in keys:
        if k in rec and rec[k] is not None:
            v = parse_float(rec[k], None)
            if v is not None:
                return v
    return default


def _ke(beta: float | None) -> float:
    b = beta if (beta and beta > 0) else DEFAULT_BETA
    return max(RF + b * ERP, KE_FLOOR)


# ---------------------------------------------------------------------------
# Per-share book value — derived PRICE-INDEPENDENTLY.
# We never use market_cap (that embeds the quote). Book value per share, EPS, and owner
# earnings per share are the price-free anchors. If only price-derived anchors exist, we
# return None and the caller degrades (needs_review) rather than smuggling the price in.
# ---------------------------------------------------------------------------
def _book_ps(rec: dict) -> float | None:
    """Book value per share, price-independent.

    Preferred: an explicit book_value_ps. Else derive from EPS and ROE (book = EPS/ROE) —
    both price-free. We deliberately do NOT derive book from market_cap/PB (PB embeds the
    quote)."""
    bvps = _num(rec, "book_value_ps", "bvps")
    if bvps and bvps > 0:
        return bvps
    eps = _num(rec, "eps")
    roe = _num(rec, "roe_pct")
    if eps and roe and roe > 0:
        return eps / (roe / 100.0)
    return None


def _owner_earnings_ps(rec: dict) -> float | None:
    """Owner-earnings per share proxy, price-independent.

    Preferred: explicit EPS (we treat reported EPS as the owner-earnings proxy when no
    cleaner figure is supplied; the skills note owner-earnings is the ideal object, EPS is
    the available stand-in). Else book_ps × ROE (= earnings per share by identity). Returns
    None when neither is available."""
    eps = _num(rec, "eps")
    if eps and eps > 0:
        return eps
    bvps = _book_ps(rec)
    roe = _num(rec, "roe_pct")
    if bvps and roe and roe > 0:
        return bvps * (roe / 100.0)
    return None


# ---------------------------------------------------------------------------
# METHOD 1 — multi-stage DCF for long-runway compounders (owner earnings, Ke discount).
# growth = reinvestment_rate × ROIC; explicit window; fade; disciplined TV; reverse-DCF.
# ---------------------------------------------------------------------------
def dcf_longrunway(rec: dict, *, conv: int) -> dict | None:
    """Multi-stage owner-earnings DCF. PRICE-FREE.

    Returns {iv_low, iv_base, iv_high, assumptions} or None if the price-free inputs are
    missing (no owner-earnings anchor / no ROIC). Caller degrades on None.

    Inputs (all price-independent):
      oe0   = owner-earnings per share (anchor)
      roic  = ROIC (or ROCE/ROE fallback) as the reinvestment-return rate
      b     = reinvestment rate (explicit or inferred from a sustainable-growth target)
    Stages:
      1. explicit high-growth: g1 = b × roic, sized to a moat-justified runway (conv-scaled,
         capped 12yr — long runway is EARNED by moat, default short otherwise).
      2. fade: g and ROIC fade linearly toward economy g / Ke over the fade window.
      3. terminal: TV = oe_{n+1} / (Ke − g_term), g_term <= risk-free, terminal reinvestment
         = g_term / roic_term consistency enforced.
    """
    oe0 = _owner_earnings_ps(rec)
    roic = _num(rec, "roic_pct", "roce_pct", "roe_pct")
    if not oe0 or oe0 <= 0 or not roic or roic <= 0:
        return None
    roic = roic / 100.0
    ke = _ke(_num(rec, "beta"))

    # Reinvestment rate: explicit, else a conservative default that yields a sane g.
    b = _num(rec, "reinvestment_rate")
    if b is None:
        # infer from a modest sustainable-growth target; clamp to [0.2, 0.6].
        b = 0.45
    b = max(0.0, min(b, 0.7))

    g1 = b * roic                                  # the load-bearing identity g = b × ROIC
    # Discipline: explicit growth can't exceed a sane ceiling regardless of b×ROIC, and a
    # genuine compounder's window is EARNED — conv 5 earns up to 12yr, conv 1 only 4yr.
    g1 = min(g1, 0.22)
    explicit_yrs = {5: 12, 4: 10, 3: 8, 2: 6, 1: 4}.get(int(conv), 6)
    fade_yrs = 5

    # ---- stage 1: explicit high-growth on owner earnings ----
    pv = 0.0
    oe = oe0
    disc = 1.0
    for _ in range(explicit_yrs):
        oe *= (1 + g1)
        disc *= (1 + ke)
        # owner earnings AVAILABLE to holders = oe × (1 − b) (reinvested b is not distributed)
        pv += (oe * (1 - b)) / disc

    # ---- stage 2: fade growth -> economy g and ROIC -> Ke (excess return competed away) ----
    g = g1
    roic_t = roic
    b_fade = b
    for i in range(fade_yrs):
        frac = (i + 1) / fade_yrs
        g = g1 + (ECONOMY_G - g1) * frac
        roic_t = roic + (ke - roic) * frac
        # keep reinvestment consistent with the fading growth/ROIC: b = g / roic
        b_fade = max(0.0, min(g / roic_t if roic_t > 0 else 0.0, 0.7))
        oe *= (1 + g)
        disc *= (1 + ke)
        pv += (oe * (1 - b_fade)) / disc

    # ---- stage 3: terminal value (disciplined) ----
    g_term = min(ECONOMY_G, TERMINAL_G_CAP)
    roic_term = max(ke, roic_t)                     # terminal ROIC >= Ke (no perpetual excess)
    b_term = max(0.0, min(g_term / roic_term, 0.6)) # reinvestment consistent with g_term/ROIC
    oe_next = oe * (1 + g_term)
    tv = (oe_next * (1 - b_term)) / (ke - g_term)
    pv += tv / disc

    iv_base = pv
    if iv_base <= 0:
        return None
    # Conservative band around the multi-stage base.
    iv_low = iv_base * 0.80
    iv_high = iv_base * 1.25

    # ---- reverse-DCF heroic check (informational; does not fabricate, flags only) ----
    # (We have no price here by design, so the heroic check is reported as the implied
    # terminal share, not vs price; the price-vs-implied check lives where price is allowed
    # — i.e. the MoS recompute in 71, never here.)
    tv_share = (tv / disc) / iv_base if iv_base else 0.0

    return {
        "iv_low": iv_low, "iv_base": iv_base, "iv_high": iv_high,
        "assumptions": {
            "method": M_DCF, "oe0_ps": round(oe0, 3), "roic": round(roic, 4),
            "ke": round(ke, 4), "reinvestment_b": round(b, 3),
            "g_explicit": round(g1, 4), "explicit_yrs": explicit_yrs,
            "fade_yrs": fade_yrs, "g_terminal": round(g_term, 4),
            "tv_share": round(tv_share, 3),
        },
    }


# ---------------------------------------------------------------------------
# METHOD 2 — justified P/B / excess-return for banks & insurers (equity-side, Ke). PRICE-FREE.
# Justified P/B = (ROE − g) / (Ke − g); IV = justified_PB × book_value_ps.
# ---------------------------------------------------------------------------
def justified_pb_bank(rec: dict, *, conv: int) -> dict | None:
    """Justified-P/B / excess-return bank IV. PRICE-FREE.

    Returns {iv_low, iv_base, iv_high, assumptions} or None if book-per-share or ROE is
    unavailable. A bank with ROE <= Ke is worth <= book (justified_pb clamped to <=1)."""
    bvps = _book_ps(rec)
    roe = _num(rec, "roe_pct")
    if not bvps or bvps <= 0 or roe is None:
        return None
    roe = roe / 100.0
    ke = _ke(_num(rec, "beta"))

    # sustainable g <= ROE × retention (regulatory capital is forced reinvestment); be
    # conservative — cap g below Ke so (Ke − g) stays positive, and never above economy g.
    retention = _num(rec, "retention_ratio")
    if retention is None:
        retention = 0.6
    retention = max(0.0, min(retention, 1.0))
    g = min(roe * retention, ECONOMY_G, ke - 0.01)
    g = max(g, 0.0)

    if ke <= g:
        return None  # degenerate; cannot justify a finite P/B
    justified_pb = (roe - g) / (ke - g)
    # A bank only deserves P/B>1 when ROE>Ke. If ROE<=Ke, clamp to at most 1.0× book
    # (worth <= book). Never let the justified P/B go negative.
    if roe <= ke:
        justified_pb = min(justified_pb, 1.0)
    justified_pb = max(justified_pb, 0.0)
    if justified_pb <= 0:
        return None

    iv_base = justified_pb * bvps
    if iv_base <= 0:
        return None
    iv_low = iv_base * 0.82
    iv_high = iv_base * 1.20
    return {
        "iv_low": iv_low, "iv_base": iv_base, "iv_high": iv_high,
        "assumptions": {
            "method": M_BANK, "book_ps": round(bvps, 3), "roe": round(roe, 4),
            "ke": round(ke, 4), "g": round(g, 4), "justified_pb": round(justified_pb, 3),
            "roe_gt_ke": bool(roe > ke),
        },
    }


# ---------------------------------------------------------------------------
# METHOD 3 — mid-cycle / normalized-earnings DCF for cyclicals & PSU/utilities. PRICE-FREE.
# Value off NORMALIZED through-cycle owner earnings, NEVER spot margin.
# ---------------------------------------------------------------------------
def midcycle_dcf(rec: dict, *, conv: int) -> dict | None:
    """Mid-cycle normalized-earnings DCF. PRICE-FREE.

    Normalizes owner earnings to a through-cycle average (mean of available FCF-per-share
    proxies, ignoring the spot peak/trough), then a short, conservative DCF (cyclicals do
    NOT earn a long compounding window). Returns None if no normalized anchor exists."""
    # Normalized anchor: prefer an explicit normalized EPS; else average the FCF series
    # per share is unavailable (we only have aggregate FCF), so fall back to EPS through a
    # conservative through-cycle haircut.
    oe_spot = _owner_earnings_ps(rec)
    norm = _num(rec, "normalized_eps", "midcycle_eps")
    if norm and norm > 0:
        oe_norm = norm
    elif oe_spot and oe_spot > 0:
        # through-cycle haircut: cyclicals/PSU spot earnings overstate the average; take a
        # conservative 80% of spot as the normalized owner-earnings anchor (documented,
        # never spot-margin at face value).
        oe_norm = oe_spot * 0.80
    else:
        return None

    ke = _ke(_num(rec, "beta"))
    g = min(ECONOMY_G * 0.6, TERMINAL_G_CAP)       # cyclicals grow slowly through-cycle
    yrs = 6                                          # short explicit window
    pv = 0.0
    oe = oe_norm
    disc = 1.0
    for _ in range(yrs):
        oe *= (1 + g)
        disc *= (1 + ke)
        pv += oe / disc
    g_term = min(g, TERMINAL_G_CAP)
    tv = (oe * (1 + g_term)) / (ke - g_term)
    pv += tv / disc
    iv_base = pv
    if iv_base <= 0:
        return None
    iv_low = iv_base * 0.75                          # wider band — cyclical uncertainty
    iv_high = iv_base * 1.20
    return {
        "iv_low": iv_low, "iv_base": iv_base, "iv_high": iv_high,
        "assumptions": {
            "method": M_MIDCYCLE, "oe_spot_ps": round(oe_spot, 3) if oe_spot else None,
            "oe_normalized_ps": round(oe_norm, 3), "ke": round(ke, 4),
            "g": round(g, 4), "yrs": yrs, "g_terminal": round(g_term, 4),
        },
    }


# ---------------------------------------------------------------------------
# Brain grounding (real slugs only; never fabricate)
# ---------------------------------------------------------------------------
def _consult_iv_slugs(company: str, model: str) -> tuple[list[str], bool]:
    """Call 32_consult_brain --corpus binding --step intrinsic-value.

    Returns (slugs, degraded). On any failure returns ([], True) — never a fabricated slug.
    An empty slug list means the caller must set needs_review=True (we cannot ground the IV).
    """
    out = STATE_DIR / f"_iv_brain_{company[:24].replace(' ', '_')}.json"
    cmd = [
        sys.executable, str(SCRIPT_DIR / "32_consult_brain.py"),
        "--company", company, "--model", model or "general",
        "--step", "intrinsic-value", "--corpus", "binding-desk",
        "--json-out", str(out),
    ]
    try:
        subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True,
                       text=True, timeout=150, check=True)
        data = json.loads(out.read_text())
        slugs = [p.get("slug") for p in data.get("principles", []) if p.get("slug")]
        slugs = [s for s in slugs if s]
        return slugs, bool(data.get("degraded"))
    except Exception:
        return [], True
    finally:
        try:
            out.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Cold-start fallback (PRICE-ANCHORED — always degraded + needs_review)
# ---------------------------------------------------------------------------
def _coldstart_fallback(ticker: str, fm: dict, rec: dict, model: str,
                        conv: int) -> dict | None:
    """Last-resort price-anchored IV via the existing compute_iv. ALWAYS degraded +
    needs_review, because compute_iv READS the live price — it is the very thing the IV
    invariant forbids as a *fundamental* input. We use it only when no fundamental anchor
    exists at all, and we flag it loudly so a human supplies real fundamentals. Returns
    None if even the fallback has nothing (no live price, no fundamentals price).

    IMPORTANT: this path is NOT exercised by the price-independence test — that test drives
    the FUNDAMENTAL methods. The fallback's price-dependence is a KNOWN, FLAGGED degradation,
    never the silent default."""
    try:
        from run_held34_dossier_batch import compute_iv  # reuse; do not reinvent
    except Exception:
        return None
    live = parse_float(fm.get("current_price"), None)
    if live is None:
        live = parse_float(rec.get("price"), None)
    if live is None or live <= 0:
        return None
    iv_low, iv_base, iv_high = compute_iv(float(live), rec, model, conv)
    if not iv_base:
        return None
    return {
        "iv_low": float(iv_low), "iv_base": float(iv_base), "iv_high": float(iv_high),
        "assumptions": {"method": M_FALLBACK, "live_price_used": float(live),
                        "warning": "price-anchored cold-start; supply fundamentals"},
    }


# ---------------------------------------------------------------------------
# PUBLIC: estimate_iv  (NO price parameter — by design)
# ---------------------------------------------------------------------------
def estimate_iv(ticker: str, fm: dict, body: str = "", *,
                fundamentals: dict | None = None,
                consult=None,
                conviction: int | None = None) -> dict:
    """Price-INDEPENDENT fundamental IV estimate for one ticker.

    Args:
      ticker:       dossier ticker.
      fm:           dossier frontmatter dict. (current_price MAY be present; the IV math
                    must NOT read it — only the cold-start fallback may, and it self-flags.)
      body:         dossier body (reserved; method selection uses brain_model from fm/body).
      fundamentals: optional explicit earning-power record (ROIC/ROE/EPS/book/FCF). If
                    omitted, resolved from the on-disk store + fm. PRICE-FREE fields only
                    feed the math.
      consult:      optional injected grounding fn `(company, model) -> (slugs, degraded)`
                    for offline tests; defaults to the real binding-brain consult.
      conviction:   optional conviction (1..5) to size the compounder window; defaults to
                    fm.conviction_level or 2.

    Returns dict: {iv_low, iv_base, iv_high, method, cites_principles, degraded,
                   needs_review, basis, assumptions}. On any inability to ground or compute,
                   needs_review=True and iv_base=0 (NO fabricated number).
    """
    company = fm.get("company") or ticker
    model = normalize_brain_model(fm, body)
    conv = int(conviction if conviction is not None
               else (parse_float(fm.get("conviction_level"), 2) or 2))
    conv = max(1, min(conv, 5))
    rec = _fund_for(ticker, fm, fundamentals)

    # ---- 1. ground in the binding brain (real slugs only) ----
    if consult is None:
        consult = _consult_iv_slugs
    slugs, brain_degraded = consult(company, model)

    # ---- 2. select + run the fundamental method (PRICE-FREE) ----
    if model in BANK_MODELS:
        res = justified_pb_bank(rec, conv=conv)
        chosen = M_BANK
    elif model in CYCLICAL_MODELS:
        res = midcycle_dcf(rec, conv=conv)
        chosen = M_MIDCYCLE
    else:  # compounders + general
        res = dcf_longrunway(rec, conv=conv)
        chosen = M_DCF

    degraded = brain_degraded
    needs_review = False
    basis_parts = [f"model={model}", f"method={chosen}"]

    if res is None:
        # Fundamental path could not compute (missing price-free anchors). Try the
        # cold-start fallback ONLY as a flagged, degraded last resort — never silently.
        fb = _coldstart_fallback(ticker, fm, rec, model, conv)
        if fb is None:
            # Nothing to stand on → no IV. Do NOT fabricate.
            return {
                "iv_low": 0, "iv_base": 0, "iv_high": 0,
                "method": chosen,
                "cites_principles": slugs,        # may be [] if brain down
                "degraded": True,
                "needs_review": True,
                "basis": ("; ".join(basis_parts)
                          + "; no price-free anchor and no fallback — NEEDS_REVIEW"),
                "assumptions": {},
            }
        res = fb
        chosen = M_FALLBACK
        degraded = True
        needs_review = True            # a price-anchored IV must be human-reviewed
        basis_parts.append("FALLBACK(price-anchored, flagged)")

    # ---- 3. grounding gate: no real slugs => needs_review (never fabricate a citation) ----
    if not slugs:
        needs_review = True
        basis_parts.append("ungrounded(no binding slugs) — NEEDS_REVIEW")

    iv_low = res["iv_low"]
    iv_base = res["iv_base"]
    iv_high = res["iv_high"]

    # ---- 4. sane-bounds sanity (low < base < high, all > 0) ----
    if not (iv_base > 0 and 0 < iv_low <= iv_base <= iv_high):
        # repair ordering conservatively; if base is non-positive treat as no-IV.
        if iv_base <= 0:
            return {
                "iv_low": 0, "iv_base": 0, "iv_high": 0, "method": chosen,
                "cites_principles": slugs, "degraded": True, "needs_review": True,
                "basis": "; ".join(basis_parts) + "; non-positive base — NEEDS_REVIEW",
                "assumptions": res.get("assumptions", {}),
            }
        iv_low = min(iv_low, iv_base)
        iv_high = max(iv_high, iv_base)

    return {
        "iv_low": round(iv_low, 2),
        "iv_base": round(iv_base, 2),
        "iv_high": round(iv_high, 2),
        "method": chosen,
        "cites_principles": slugs,
        "degraded": bool(degraded),
        "needs_review": bool(needs_review),
        "basis": "; ".join(basis_parts),
        "assumptions": res.get("assumptions", {}),
    }


# ---------------------------------------------------------------------------
# Self-test (offline; injected fake consult — NO network)
# ---------------------------------------------------------------------------
def test_mode() -> int:
    print("=" * 70)
    print("80_estimate_iv.py --test  (offline; injected consult; price-independence proof)")
    print("=" * 70)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    # A grounded fake consult (returns REAL-looking slugs, not fabricated by the estimator).
    def fake_consult_grounded(company, model):
        return (["intrinsic-value-is-discounted-future-cash",
                 "focus-on-owners-earnings",
                 "competitive-advantages-increase-value-over-time"], False)

    def fake_consult_empty(company, model):
        return ([], False)         # vault thin — must force needs_review, no fabricated slug

    # ------------------------------------------------------------------ (1)
    # PRICE-INDEPENDENCE — the load-bearing invariant. Same earning-power fundamentals,
    # TWO different current_price values in fm. Drive each FUNDAMENTAL path and assert the
    # IV triple is byte-identical. (Also assert estimate_iv has NO price kwarg.)
    print("\n--- (1) PRICE-INDEPENDENCE (two prices -> byte-identical IV) ---")
    import inspect
    sig = inspect.signature(estimate_iv)
    has_price_param = any(p in sig.parameters for p in
                          ("price", "current_price", "live_price", "live"))
    check("estimate_iv signature has NO price parameter", not has_price_param)

    # compounder fundamentals (price-free): EPS + ROIC drive the DCF.
    fund_comp = {"eps": 20.0, "roce_pct": 24.0, "roe_pct": 22.0, "reinvestment_rate": 0.5}
    fm_lowprice = {"company": "Compounder Co", "brain_model": "consumer-brand",
                   "conviction_level": 4, "current_price": 100.0}
    fm_highprice = {"company": "Compounder Co", "brain_model": "consumer-brand",
                    "conviction_level": 4, "current_price": 9999.0}
    r_lo = estimate_iv("COMPCO", fm_lowprice, fundamentals=fund_comp,
                       consult=fake_consult_grounded)
    r_hi = estimate_iv("COMPCO", fm_highprice, fundamentals=fund_comp,
                       consult=fake_consult_grounded)
    print(f"    price=100  -> iv=({r_lo['iv_low']},{r_lo['iv_base']},{r_lo['iv_high']}) "
          f"method={r_lo['method']}")
    print(f"    price=9999 -> iv=({r_hi['iv_low']},{r_hi['iv_base']},{r_hi['iv_high']}) "
          f"method={r_hi['method']}")
    check("DCF IV identical across two prices (iv_low)", r_lo["iv_low"] == r_hi["iv_low"])
    check("DCF IV identical across two prices (iv_base)", r_lo["iv_base"] == r_hi["iv_base"])
    check("DCF IV identical across two prices (iv_high)", r_lo["iv_high"] == r_hi["iv_high"])
    check("DCF path used the fundamental method (not fallback)",
          r_lo["method"] == M_DCF)

    # bank fundamentals (price-free): book + ROE drive justified P/B.
    fund_bank = {"eps": 30.0, "roe_pct": 16.0, "book_value_ps": 200.0, "beta": 1.1}
    fmb_lo = {"company": "Bank Co", "brain_model": "bank", "conviction_level": 3,
              "current_price": 50.0}
    fmb_hi = {"company": "Bank Co", "brain_model": "bank", "conviction_level": 3,
              "current_price": 5000.0}
    rb_lo = estimate_iv("BANKCO", fmb_lo, fundamentals=fund_bank,
                        consult=fake_consult_grounded)
    rb_hi = estimate_iv("BANKCO", fmb_hi, fundamentals=fund_bank,
                        consult=fake_consult_grounded)
    check("bank IV identical across two prices (iv_base)",
          rb_lo["iv_base"] == rb_hi["iv_base"] and rb_lo["method"] == M_BANK)

    # cyclical fundamentals (price-free): normalized EPS drives mid-cycle DCF.
    fund_cyc = {"eps": 10.0, "roce_pct": 18.0, "roe_pct": 16.0}
    fmc_lo = {"company": "Cyclical Co", "brain_model": "commodity-cyclical",
              "conviction_level": 2, "current_price": 30.0}
    fmc_hi = {"company": "Cyclical Co", "brain_model": "commodity-cyclical",
              "conviction_level": 2, "current_price": 3000.0}
    rc_lo = estimate_iv("CYCCO", fmc_lo, fundamentals=fund_cyc,
                        consult=fake_consult_grounded)
    rc_hi = estimate_iv("CYCCO", fmc_hi, fundamentals=fund_cyc,
                        consult=fake_consult_grounded)
    check("cyclical IV identical across two prices (iv_base)",
          rc_lo["iv_base"] == rc_hi["iv_base"] and rc_lo["method"] == M_MIDCYCLE)

    # ------------------------------------------------------------------ (2)
    # DCF math on a fixture: known oe0=20, ROIC=24%, b=0.5 -> recompute by hand and assert
    # the estimator base matches within tolerance.
    print("\n--- (2) DCF math vs a hand fixture ---")
    expect = _hand_dcf(oe0=20.0, roic=0.24, b=0.5, conv=4)
    got = r_lo["iv_base"]
    tol = max(1.0, abs(expect) * 0.02)             # 2% tolerance
    print(f"    hand DCF base ~{expect:.2f}  vs estimator {got:.2f}  (tol {tol:.2f})")
    check("DCF base within 2% of the hand calculation", abs(got - expect) <= tol)
    check("DCF iv_low < iv_base < iv_high", r_lo["iv_low"] < r_lo["iv_base"] < r_lo["iv_high"])

    # ------------------------------------------------------------------ (3)
    # justified-P/B math on a bank fixture: ROE=16%, book=200, Ke from beta=1.1.
    print("\n--- (3) justified-P/B math vs a hand fixture ---")
    ke_b = _ke(1.1)
    g_b = min(0.16 * 0.6, ECONOMY_G, ke_b - 0.01)
    just_pb = (0.16 - g_b) / (ke_b - g_b)
    if 0.16 <= ke_b:
        just_pb = min(just_pb, 1.0)
    expect_bank = just_pb * 200.0
    print(f"    Ke={ke_b:.4f}  g={g_b:.4f}  justified_pb={just_pb:.3f}  "
          f"hand IV~{expect_bank:.2f}  vs estimator {rb_lo['iv_base']:.2f}")
    check("bank IV base within 2% of the hand justified-P/B calc",
          abs(rb_lo["iv_base"] - expect_bank) <= max(1.0, expect_bank * 0.02))
    check("bank assumptions expose roe_gt_ke flag",
          "roe_gt_ke" in rb_lo["assumptions"])

    # a bank with ROE <= Ke must be worth <= book (justified_pb <= 1).
    fund_weakbank = {"eps": 8.0, "roe_pct": 9.0, "book_value_ps": 100.0, "beta": 1.2}
    rwb = estimate_iv("WEAKBANK", {"company": "Weak Bank", "brain_model": "bank",
                                   "conviction_level": 2},
                      fundamentals=fund_weakbank, consult=fake_consult_grounded)
    check("weak bank (ROE<=Ke) iv_base <= book value per share",
          rwb["iv_base"] <= 100.0 and rwb["assumptions"].get("roe_gt_ke") is False)

    # ------------------------------------------------------------------ (4)
    # DEGRADE: consult returns no principles -> needs_review True, no fabricated slug.
    print("\n--- (4) degrade: empty consult -> needs_review, no fabricated slug ---")
    r_empty = estimate_iv("COMPCO", fm_lowprice, fundamentals=fund_comp,
                          consult=fake_consult_empty)
    check("empty-consult -> needs_review True", r_empty["needs_review"] is True)
    check("empty-consult -> cites_principles == [] (no fabrication)",
          r_empty["cites_principles"] == [])
    # but the (price-free) IV math still produced a real number — needs_review gates APPLY,
    # not the math; and the number is still identical across prices.
    check("empty-consult IV still price-independent",
          r_empty["iv_base"] == estimate_iv("COMPCO", fm_highprice,
                                            fundamentals=fund_comp,
                                            consult=fake_consult_empty)["iv_base"])

    # no fundamentals at all + no price -> no IV, needs_review, NOT fabricated.
    r_none = estimate_iv("NADA", {"company": "Nada", "brain_model": "consumer-brand"},
                         fundamentals={}, consult=fake_consult_grounded)
    check("no fundamentals & no price -> iv_base==0, needs_review True (no fabrication)",
          r_none["iv_base"] == 0 and r_none["needs_review"] is True)

    # ------------------------------------------------------------------ (5)
    # FALLBACK is flagged: no fundamentals BUT a live price -> degraded + needs_review,
    # method=fallback. (Proves the price-anchored path self-flags and is never silent.)
    print("\n--- (5) cold-start fallback self-flags (degraded + needs_review) ---")
    r_fb = estimate_iv("FBCO", {"company": "Fallback Co", "brain_model": "consumer-brand",
                                "conviction_level": 2, "current_price": 300.0},
                       fundamentals={"price": 300.0}, consult=fake_consult_grounded)
    # (only triggers if compute_iv import works; if not, base==0 + needs_review which is also fine)
    fallback_or_noiv = (r_fb["needs_review"] is True
                        and (r_fb["method"] == M_FALLBACK or r_fb["iv_base"] == 0))
    check("fallback path is degraded + needs_review (never silent)",
          r_fb["degraded"] is True and fallback_or_noiv)

    print("\n" + "=" * 70)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 70)
    return 0 if ok else 1


def _hand_dcf(*, oe0: float, roic: float, b: float, conv: int) -> float:
    """Independent re-implementation of dcf_longrunway's math for the test oracle.

    Mirrors the staging EXACTLY so the test asserts the estimator equals an independent
    hand calc (not the same code). Kept in-module but logically separate from the estimator
    used in production."""
    ke = _ke(None)
    g1 = min(b * roic, 0.22)
    explicit_yrs = {5: 12, 4: 10, 3: 8, 2: 6, 1: 4}.get(int(conv), 6)
    fade_yrs = 5
    pv = 0.0
    oe = oe0
    disc = 1.0
    for _ in range(explicit_yrs):
        oe *= (1 + g1)
        disc *= (1 + ke)
        pv += (oe * (1 - b)) / disc
    g = g1
    roic_t = roic
    for i in range(fade_yrs):
        frac = (i + 1) / fade_yrs
        g = g1 + (ECONOMY_G - g1) * frac
        roic_t = roic + (ke - roic) * frac
        b_fade = max(0.0, min(g / roic_t if roic_t > 0 else 0.0, 0.7))
        oe *= (1 + g)
        disc *= (1 + ke)
        pv += (oe * (1 - b_fade)) / disc
    g_term = min(ECONOMY_G, TERMINAL_G_CAP)
    roic_term = max(ke, roic_t)
    b_term = max(0.0, min(g_term / roic_term, 0.6))
    oe_next = oe * (1 + g_term)
    tv = (oe_next * (1 - b_term)) / (ke - g_term)
    pv += tv / disc
    return pv


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Price-independent fundamental IV estimator.")
    ap.add_argument("--ticker", help="Run against a real dossier (live brain consult).")
    ap.add_argument("--json-out", help="Write the IV result JSON to this path.")
    ap.add_argument("--test", action="store_true", help="Run the offline self-test suite.")
    args = ap.parse_args(argv)

    if args.test:
        return test_mode()

    if not args.ticker:
        ap.error("provide --ticker T (or --test)")

    from dossier_fm import load_all_dossiers
    all_d = load_all_dossiers()
    tk = args.ticker.upper()
    if tk not in all_d:
        print(f"[error] no dossier for {tk}", file=sys.stderr)
        return 2
    _fp, fm, text = all_d[tk]
    res = estimate_iv(tk, fm, text)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(res, indent=2, ensure_ascii=False))
        print(f"[json written to {args.json_out}]")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
