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

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

from nse_symbols import yahoo_symbol, yahoo_overrides
import fetch_fundamentals as ff  # noqa: E402
NSE_OVERRIDES = yahoo_overrides()  # noqa: E402
import argparse
import json
import math
import sys
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

warnings.filterwarnings("ignore")

STATE_DIR = REPO_ROOT / "data" / "state"
OUT = STATE_DIR / "fundamentals_dynamic.json"

sys.path.insert(0, str(SCRIPT_DIR))

# NSE symbol overrides where the dashboard ticker != "<ticker>.NS" on Yahoo. Each verified
# against the dossier's company name (never guessed — picking the wrong listing would
# fabricate the wrong company's fundamentals). The remaining genuine misses (ALTIUS,
# JAINRESL) have NO populated Yahoo statements under any tried variant -> stay skipped.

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
    """Delegate to fetch_fundamentals (PW-23 unified puller)."""
    bundle = ff.fetch_bundle(ticker)
    if bundle.get("error"):
        return {"__error__": bundle["error"]}
    return bundle.get("dynamic")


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
              "(source <repo>/.venv/bin/activate).", file=sys.stderr)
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
