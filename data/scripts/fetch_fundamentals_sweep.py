#!/usr/bin/env python3
"""fetch_fundamentals_sweep.py — enrich the price-INDEPENDENT fundamentals layer that
80_estimate_iv.py reads, so the dynamic-IV engine produces REAL IVs instead of the
needs_review cold-start fallback.

WHAT 80 NEEDS (the contract, verbatim from 80_estimate_iv._fund_for / _num)
  A flat dict keyed by TICKER.upper(), each value an earning-power record with the
  PRICE-INDEPENDENT fields the IV math actually reads:
    * roce_pct        -> ROIC for the multi-stage DCF (also roic_pct/roe_pct fallbacks)
    * roe_pct         -> bank ROE + book-from-EPS derivation
    * eps             -> owner-earnings anchor (diluted, TTM)  [the missing input #1]
    * book_value_ps   -> bank book value per share             [the missing input #2]
    * fcf_4yr / fcf_positive_years  -> FCF quality (persisted; consumed by 71/conviction)
    * pe / ps / market_cap_cr / beta  -> optional context (NOT used by the IV math)
  EPS and BVPS are exactly what today's extracted/portfolio/*.json snapshots LACK, which
  is why 80 correctly returns needs_review for most names.

METHODOLOGY (yfinance STATEMENTS only — never .info for the core fields; .info rate-limits)
  income_stmt   : Diluted EPS / Basic EPS / Net Income / Diluted Average Shares / EBIT
  balance_sheet : Stockholders Equity / Ordinary Shares Number / Total Debt
  cashflow      : Free Cash Flow (4yr series, positive-year count)
  ROCE = EBIT / (Stockholders Equity + Total Debt)
  ROE  = Net Income / Stockholders Equity
  EPS  = Diluted EPS (else Basic EPS, else Net Income / Diluted Average Shares)
  BVPS = Stockholders Equity / shares   (Ordinary Shares Number -> Share Issued -> Diluted
         Average Shares)

LATEST-GOOD-COLUMN  yfinance often returns a most-recent column that is ENTIRELY NaN (a
  stub period before the filing lands — e.g. NESTLEIND 2026-03-31). We pick the most recent
  column whose anchor cells are populated, NEVER blindly columns[0].

NEVER FABRICATE  A ticker that won't fetch (network/symbol/empty statements) is SKIPPED and
  logged — never written with invented numbers. A field that cannot be computed is omitted
  (so 80's degrade path still fires for it), never guessed. Degrade-safe end to end.

OUTPUT  data/state/fundamentals_dynamic.json (gitignored state). 80 reads this as the
  highest-precedence fundamentals source (see 80_estimate_iv._load_fund_store).

USAGE
  python fetch_fundamentals_sweep.py                 # full sweep universe (~241)
  python fetch_fundamentals_sweep.py --limit 8       # smoke a few
  python fetch_fundamentals_sweep.py --tickers NESTLEIND,FEDERALBNK
  python fetch_fundamentals_sweep.py --sleep 0.3     # politeness delay (default 0.3s)
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

warnings.filterwarnings("ignore")

ROOT = Path("/Users/Dhiraj/dev/invest")
SCRIPT_DIR = ROOT / "data" / "scripts"
STATE_DIR = ROOT / "data" / "state"
OUT = STATE_DIR / "fundamentals_dynamic.json"

sys.path.insert(0, str(SCRIPT_DIR))

# NSE symbol overrides where the dashboard ticker != "<ticker>.NS" on Yahoo. Each verified
# against the dossier's company name (never guessed — picking the wrong listing would
# fabricate the wrong company's fundamentals). The remaining genuine misses (ALTIUS,
# JAINRESL) have NO populated Yahoo statements under any tried variant -> stay skipped.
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


# --------------------------------------------------------------------------- helpers
def _is_num(v) -> bool:
    try:
        f = float(v)
        return not math.isnan(f)
    except (TypeError, ValueError):
        return False


def _cell(df, row: str, col) -> float | None:
    """Numeric cell df.loc[row, col] or None (NaN/missing -> None)."""
    try:
        if row in df.index:
            v = df.loc[row, col]
            if _is_num(v):
                return float(v)
    except Exception:
        pass
    return None


def _latest_value(df, *rows) -> float | None:
    """The newest populated value across columns for the FIRST of `rows` that has any data.

    yfinance can leave a leading stub column NaN for one metric while another metric is
    populated there (NESTLEIND: EBIT filled 2026, EPS/NI only 2025). So we resolve EACH
    metric independently to its own newest non-NaN cell rather than locking the whole
    statement to one shared column. Tries each row label in order; returns the newest cell
    of the first row that has any populated value. None if none do."""
    if df is None or getattr(df, "empty", True):
        return None
    for r in rows:
        if r not in df.index:
            continue
        for col in df.columns:           # newest -> oldest
            v = _cell(df, r, col)
            if v is not None:
                return v
    return None


# --------------------------------------------------------------------------- core fetch
def fetch_one(ticker: str) -> dict | None:
    """Price-independent earning-power record for one ticker, STATEMENTS ONLY.

    Returns the record dict, or None if the ticker is unfetchable (caller skips + logs).
    Never fabricates: an uncomputable field is omitted, not guessed."""
    import yfinance as yf

    sym = NSE_OVERRIDES.get(ticker.upper(), f"{ticker.upper()}.NS")
    t = yf.Ticker(sym)

    try:
        inc = t.income_stmt
        bs = t.balance_sheet
        cf = t.cashflow
    except Exception as exc:
        return {"__error__": f"statements fetch failed: {exc}"}

    inc_empty = inc is None or getattr(inc, "empty", True)
    bs_empty = bs is None or getattr(bs, "empty", True)
    if inc_empty and bs_empty:
        return {"__error__": "empty income_stmt and balance_sheet"}

    # ---- balance-sheet anchors — each metric to its own newest non-NaN cell ----
    # (Equity, shares, debt may each land in a different column when yfinance leaves a
    # leading stub period partially filled; resolve them independently.)
    equity = _latest_value(bs, "Stockholders Equity", "Common Stock Equity")
    shares = _latest_value(bs, "Ordinary Shares Number", "Share Issued")
    debt = _latest_value(bs, "Total Debt", "Long Term Debt") or 0.0

    # ---- income anchors — each metric to its own newest non-NaN cell ----
    net_income = _latest_value(inc, "Net Income",
                               "Net Income Common Stockholders",
                               "Net Income From Continuing Operation Net Minority Interest")
    ebit = _latest_value(inc, "EBIT", "Operating Income")
    diluted_shares = _latest_value(inc, "Diluted Average Shares", "Basic Average Shares")

    # ---- EPS (diluted preferred; else basic; else NI / diluted-avg-shares) ----
    eps = _latest_value(inc, "Diluted EPS", "Basic EPS")
    if eps is None and net_income is not None and diluted_shares and diluted_shares > 0:
        eps = net_income / diluted_shares
    if eps is None and net_income is not None and shares and shares > 0:
        eps = net_income / shares

    # ---- BVPS (equity / shares) — price-free; never from market cap ----
    sh_for_book = shares if (shares and shares > 0) else diluted_shares
    bvps = (equity / sh_for_book) if (equity and sh_for_book and sh_for_book > 0) else None

    # ---- ROCE / ROE (ratios from statements) ----
    roce = None
    if ebit is not None and equity is not None and (equity + debt) > 0:
        roce = round(ebit / (equity + debt) * 100, 2)
    roe = None
    if net_income is not None and equity and equity > 0:
        roe = round(net_income / equity * 100, 2)

    # ---- FCF series (4yr, positive-year count) ----
    fcf_years: list[float] = []
    if cf is not None and not getattr(cf, "empty", True) and "Free Cash Flow" in cf.index:
        for col in list(cf.columns)[:4]:           # already newest-first
            v = _cell(cf, "Free Cash Flow", col)
            if v is not None:
                fcf_years.append(v)

    rec: dict = {"symbol": sym, "source": "yfinance-statements",
                 "as_of": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
    # Only persist fields we actually computed (omit -> 80's degrade still fires for it).
    if roce is not None:
        rec["roce_pct"] = roce
    if roe is not None:
        rec["roe_pct"] = roe
    if eps is not None:
        rec["eps"] = round(eps, 4)
    if bvps is not None:
        rec["book_value_ps"] = round(bvps, 4)
    if fcf_years:
        rec["fcf_4yr"] = fcf_years
        rec["fcf_positive_years"] = sum(1 for x in fcf_years if x > 0)

    # A record with NEITHER an IV anchor (eps/bvps) NOR a returns figure is useless — treat
    # as unfetchable so the caller logs it as skipped rather than persisting an empty husk.
    if not any(k in rec for k in ("eps", "book_value_ps", "roce_pct", "roe_pct")):
        return {"__error__": "no computable price-free anchor (eps/bvps/roce/roe all missing)"}
    return rec


# --------------------------------------------------------------------------- driver
def resolve_universe(args) -> list[str]:
    if args.tickers:
        return [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    from held_universe import sweep_tickers
    uni = sorted(sweep_tickers())
    if args.limit:
        uni = uni[: args.limit]
    return uni


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Enrich price-free fundamentals for 80_estimate_iv.")
    ap.add_argument("--tickers", help="Comma-separated tickers (overrides sweep universe).")
    ap.add_argument("--limit", type=int, help="Cap the sweep universe (smoke test).")
    ap.add_argument("--sleep", type=float, default=0.3, help="Politeness delay between tickers.")
    ap.add_argument("--out", default=str(OUT), help="Output JSON path (default data/state).")
    ap.add_argument("--merge", action="store_true",
                    help="Merge into the existing out file rather than overwrite.")
    args = ap.parse_args(argv)

    try:
        import yfinance  # noqa: F401
    except ImportError:
        print("[fatal] yfinance not importable — activate the .venv "
              "(source /Users/Dhiraj/dev/invest/.venv/bin/activate).", file=sys.stderr)
        return 2

    universe = resolve_universe(args)
    out_path = Path(args.out)
    store: dict = {}
    if args.merge and out_path.exists():
        try:
            store = json.loads(out_path.read_text())
            store.pop("_meta", None)
        except (OSError, json.JSONDecodeError):
            store = {}

    have_eps = have_bvps = have_roce_roe = 0
    skipped: list[dict] = []
    print(f"[sweep] {len(universe)} tickers -> {out_path}")
    for i, tk in enumerate(universe, 1):
        try:
            rec = fetch_one(tk)
        except Exception as exc:                    # degrade-safe: never crash the sweep
            rec = {"__error__": f"unexpected: {exc}"}
        if rec is None or "__error__" in rec:
            reason = (rec or {}).get("__error__", "unfetchable")
            skipped.append({"ticker": tk, "reason": reason})
            print(f"  [{i:3d}/{len(universe)}] SKIP {tk:14s} — {reason}", file=sys.stderr)
        else:
            store[tk] = rec
            have_eps += "eps" in rec
            have_bvps += "book_value_ps" in rec
            have_roce_roe += ("roce_pct" in rec or "roe_pct" in rec)
            print(f"  [{i:3d}/{len(universe)}] OK   {tk:14s} "
                  f"eps={rec.get('eps')} bvps={rec.get('book_value_ps')} "
                  f"roce={rec.get('roce_pct')} roe={rec.get('roe_pct')}")
        if i < len(universe):
            time.sleep(args.sleep)

    covered = len([k for k in store if not k.startswith("_")])
    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "yfinance-statements",
        "universe_size": len(universe),
        "covered": covered,
        "with_eps": have_eps,
        "with_bvps": have_bvps,
        "with_roce_or_roe": have_roce_roe,
        "skipped_count": len(skipped),
        "skipped": skipped,
    }
    payload = dict(store)
    payload["_meta"] = meta
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2))

    print("\n" + "=" * 64)
    print(f"COVERAGE  covered={covered}/{len(universe)}  "
          f"eps={have_eps}  bvps={have_bvps}  roce/roe={have_roce_roe}  "
          f"skipped={len(skipped)}")
    print(f"WROTE     {out_path}")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
