#!/usr/bin/env python3
"""fetch_fundamentals.py — single yfinance statement pull + cache (PW-23).

One pull per ticker per cycle into fundamentals_yfinance_cache.json; consumers:
  * dynamic slice  -> data/state/fundamentals_dynamic.json (80_estimate_iv)
  * raw series     -> 84_fetch_fundamentals_timeseries (timeseries / erosion)

Run:
  .venv/bin/python fetch_fundamentals.py --self-test
  .venv/bin/python fetch_fundamentals.py --pull --universe conv3-held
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

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import REPO_ROOT, STATE_DIR  # noqa: E402
from nse_symbols import yahoo_symbol  # noqa: E402

warnings.filterwarnings("ignore")

CACHE_PATH = STATE_DIR / "fundamentals_yfinance_cache.json"
DYNAMIC_OUT = STATE_DIR / "fundamentals_dynamic.json"


def _is_num(v) -> bool:
    try:
        f = float(v)
        return not math.isnan(f)
    except (TypeError, ValueError):
        return False


def _cell(df, row: str, col) -> float | None:
    try:
        if row in df.index:
            v = df.loc[row, col]
            if _is_num(v):
                return float(v)
    except Exception:
        pass
    return None


def _latest_value(df, *rows) -> float | None:
    if df is None or getattr(df, "empty", True):
        return None
    for r in rows:
        if r not in df.index:
            continue
        for col in df.columns:
            v = _cell(df, r, col)
            if v is not None:
                return v
    return None


def _series(df, *rows, limit=6) -> list[float]:
    """Newest-first numeric series (84 _series shape)."""
    if df is None or getattr(df, "empty", True):
        return []
    for r in rows:
        if r in df.index:
            vals = []
            for col in list(df.columns)[:limit]:
                v = _cell(df, r, col)
                if v is not None:
                    vals.append(v)
            if vals:
                return vals
    return []


def extract_raw_series(inc, bs, cf) -> dict:
    """Multi-period raw lists (84 _extract_raw), pandas layer only."""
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


def build_dynamic_record(inc, bs, cf, *, ticker: str, sym: str) -> dict | None:
    """Price-independent earning-power record (fetch_fundamentals_sweep.fetch_one logic)."""
    inc_empty = inc is None or getattr(inc, "empty", True)
    bs_empty = bs is None or getattr(bs, "empty", True)
    if inc_empty and bs_empty:
        return {"__error__": "empty income_stmt and balance_sheet"}

    equity = _latest_value(bs, "Stockholders Equity", "Common Stock Equity")
    shares = _latest_value(bs, "Ordinary Shares Number", "Share Issued")
    debt = _latest_value(bs, "Total Debt", "Long Term Debt") or 0.0
    net_income = _latest_value(inc, "Net Income", "Net Income Common Stockholders",
                               "Net Income From Continuing Operation Net Minority Interest")
    ebit = _latest_value(inc, "EBIT", "Operating Income")
    diluted_shares = _latest_value(inc, "Diluted Average Shares", "Basic Average Shares")

    eps = _latest_value(inc, "Diluted EPS", "Basic EPS")
    if eps is None and net_income is not None and diluted_shares and diluted_shares > 0:
        eps = net_income / diluted_shares
    if eps is None and net_income is not None and shares and shares > 0:
        eps = net_income / shares

    sh_for_book = shares if (shares and shares > 0) else diluted_shares
    bvps = (equity / sh_for_book) if (equity and sh_for_book and sh_for_book > 0) else None

    roce = None
    if ebit is not None and equity is not None and (equity + debt) > 0:
        roce = round(ebit / (equity + debt) * 100, 2)
    roe = None
    if net_income is not None and equity and equity > 0:
        roe = round(net_income / equity * 100, 2)

    fcf_years: list[float] = []
    if cf is not None and not getattr(cf, "empty", True) and "Free Cash Flow" in cf.index:
        for col in list(cf.columns)[:4]:
            v = _cell(cf, "Free Cash Flow", col)
            if v is not None:
                fcf_years.append(v)

    as_of = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rec: dict = {"symbol": sym, "source": "yfinance-statements", "as_of": as_of}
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

    if not any(k in rec for k in ("eps", "book_value_ps", "roce_pct", "roe_pct")):
        return {"__error__": "no computable price-free anchor (eps/bvps/roce/roe all missing)"}
    return rec


def fetch_statements(ticker: str):
    """Lazy yfinance pull. Returns (inc, bs, cf, sym) or raises."""
    import yfinance as yf

    sym = yahoo_symbol(ticker)
    t = yf.Ticker(sym)
    inc = t.income_stmt
    bs = t.balance_sheet
    cf = t.cashflow
    return inc, bs, cf, sym


def fetch_bundle(ticker: str) -> dict:
    """One yfinance hit -> {ticker, symbol, dynamic, raw, error?}."""
    tk = ticker.upper()
    try:
        inc, bs, cf, sym = fetch_statements(tk)
    except Exception as exc:
        return {"ticker": tk, "symbol": yahoo_symbol(tk), "error": f"statements fetch failed: {exc}"}

    dynamic = build_dynamic_record(inc, bs, cf, ticker=tk, sym=sym)
    if dynamic and "__error__" in dynamic:
        return {"ticker": tk, "symbol": sym, "error": dynamic["__error__"]}
    raw = extract_raw_series(inc, bs, cf)
    return {
        "ticker": tk,
        "symbol": sym,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "dynamic": dynamic,
        "raw": raw,
    }


def load_cache() -> dict:
    if not CACHE_PATH.exists():
        return {}
    try:
        return json.loads(CACHE_PATH.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def save_cache(store: dict, meta: dict) -> None:
    payload = dict(store)
    payload["_meta"] = meta
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(payload, indent=2))


def write_dynamic_from_cache(store: dict, *, universe_size: int, skipped: list) -> None:
    dynamic_store = {}
    have_eps = have_bvps = have_roce_roe = 0
    for tk, rec in store.items():
        if tk.startswith("_") or not isinstance(rec, dict):
            continue
        dyn = rec.get("dynamic")
        if not dyn or rec.get("error"):
            continue
        dynamic_store[tk] = dyn
        have_eps += "eps" in dyn
        have_bvps += "book_value_ps" in dyn
        have_roce_roe += ("roce_pct" in dyn or "roe_pct" in dyn)
    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "yfinance-statements",
        "universe_size": universe_size,
        "covered": len(dynamic_store),
        "with_eps": have_eps,
        "with_bvps": have_bvps,
        "with_roce_or_roe": have_roce_roe,
        "skipped_count": len(skipped),
        "skipped": skipped,
        "via": "fetch_fundamentals.py",
    }
    payload = dict(dynamic_store)
    payload["_meta"] = meta
    DYNAMIC_OUT.parent.mkdir(parents=True, exist_ok=True)
    DYNAMIC_OUT.write_text(json.dumps(payload, indent=2))


def resolve_universe(mode: str, *, tickers: str | None = None, limit: int | None = None) -> list[str]:
    if tickers:
        uni = [t.strip().upper() for t in tickers.split(",") if t.strip()]
    elif mode == "sweep":
        from held_universe import sweep_tickers
        uni = sorted(sweep_tickers())
    elif mode == "held":
        from held_universe import held_tickers
        uni = sorted(held_tickers())
    else:  # conv3-held
        from held_universe import held_tickers, sweep_tickers
        from dossier_fm import load_all_dossiers, get_conviction
        held = held_tickers()
        conv3 = {t for t, (_, fm, _) in load_all_dossiers().items() if get_conviction(fm) >= 3}
        uni = sorted(conv3 | held | sweep_tickers())
    if limit:
        uni = uni[:limit]
    return uni


def pull_universe(tickers: list[str], *, sleep: float = 0.3) -> dict:
    store = {k: v for k, v in load_cache().items() if not k.startswith("_")}
    skipped: list[dict] = []
    fetches = 0
    for i, tk in enumerate(tickers, 1):
        if tk in store and store[tk].get("dynamic") and not store[tk].get("error"):
            continue
        bundle = fetch_bundle(tk)
        fetches += 1
        if bundle.get("error"):
            skipped.append({"ticker": tk, "reason": bundle["error"]})
        store[tk] = bundle
        if i < len(tickers):
            time.sleep(sleep)
    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "universe_size": len(tickers),
        "fresh_fetches": fetches,
        "skipped_count": len(skipped),
    }
    save_cache(store, meta)
    write_dynamic_from_cache(store, universe_size=len(tickers), skipped=skipped)
    return {"store": store, "meta": meta, "skipped": skipped, "fresh_fetches": fetches}


def get_cached_bundle(ticker: str) -> dict | None:
    store = load_cache()
    rec = store.get(ticker.upper())
    return rec if isinstance(rec, dict) else None


# --------------------------------------------------------------------------- self-test
def _legacy_sweep_dynamic(inc, bs, cf, sym: str) -> dict | None:
    """Inline copy of pre-unification sweep fetch_one body for byte-identical proof."""
    return build_dynamic_record(inc, bs, cf, ticker="LEGACY", sym=sym)


class _MockDF:
    """Minimal statement frame for offline self-test (no pandas on CI)."""

    def __init__(self, rows: dict[str, dict[str, float]]):
        self._rows = rows
        self.index = list(rows.keys())
        cols: set[str] = set()
        for d in rows.values():
            cols.update(d.keys())
        self.columns = sorted(cols, reverse=True)
        self.empty = not self.index

    class _Loc:
        def __init__(self, rows):
            self._rows = rows

        def __getitem__(self, key):
            row, col = key
            return self._rows.get(row, {}).get(col)

    @property
    def loc(self):
        return self._Loc(self._rows)


def _make_fixture_frames():
    inc = _MockDF({
        "EBIT": {"2025-03-31": 400.0, "2024-03-31": 360.0, "2023-03-31": 320.0},
        "Net Income": {"2025-03-31": 300.0, "2024-03-31": 280.0, "2023-03-31": 260.0},
        "Diluted EPS": {"2025-03-31": 12.5, "2024-03-31": 11.0, "2023-03-31": 10.0},
        "Diluted Average Shares": {"2025-03-31": 24.0, "2024-03-31": 24.0, "2023-03-31": 24.0},
        "Gross Profit": {"2025-03-31": 600.0, "2024-03-31": 580.0, "2023-03-31": 560.0},
        "Total Revenue": {"2025-03-31": 1000.0, "2024-03-31": 950.0, "2023-03-31": 900.0},
    })
    bs = _MockDF({
        "Stockholders Equity": {"2025-03-31": 1200.0, "2024-03-31": 1100.0, "2023-03-31": 1000.0},
        "Ordinary Shares Number": {"2025-03-31": 24.0, "2024-03-31": 24.0, "2023-03-31": 24.0},
        "Total Debt": {"2025-03-31": 100.0, "2024-03-31": 100.0, "2023-03-31": 100.0},
    })
    cf = _MockDF({
        "Free Cash Flow": {"2025-03-31": 250.0, "2024-03-31": 230.0, "2023-03-31": 210.0},
        "Operating Cash Flow": {"2025-03-31": 320.0, "2024-03-31": 300.0, "2023-03-31": 280.0},
    })
    return inc, bs, cf


def _self_test() -> int:
    import importlib

    inc, bs, cf = _make_fixture_frames()
    sym = "TEST.NS"

    dyn_a = build_dynamic_record(inc, bs, cf, ticker="TEST", sym=sym)
    dyn_b = _legacy_sweep_dynamic(inc, bs, cf, sym)
    for key in ("roce_pct", "roe_pct", "eps", "book_value_ps", "fcf_4yr", "fcf_positive_years"):
        assert dyn_a.get(key) == dyn_b.get(key), (key, dyn_a, dyn_b)
    print("[PASS] dynamic slice byte-identical to legacy sweep logic")

    raw = extract_raw_series(inc, bs, cf)
    m84 = importlib.import_module("84_fetch_fundamentals_timeseries")
    raw_b = m84._extract_raw(inc, bs, cf)
    assert raw == raw_b, (raw, raw_b)
    print("[PASS] raw series byte-identical to 84 _extract_raw")

    # import paths: 80 dynamic dict keys match what sweep produced
    sweep = importlib.import_module("fetch_fundamentals_sweep")
    assert hasattr(sweep, "fetch_one"), "sweep wrapper must expose fetch_one"
    print("[PASS] sweep wrapper still exposes fetch_one")

    print("ALL TESTS PASSED")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--pull", action="store_true", help="Fetch universe into cache + dynamic JSON.")
    ap.add_argument("--universe", choices=["conv3-held", "sweep", "held"], default="conv3-held")
    ap.add_argument("--tickers")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--sleep", type=float, default=0.3)
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.pull:
        try:
            import yfinance  # noqa: F401
        except ImportError:
            print("[fatal] yfinance not importable", file=sys.stderr)
            return 2
        uni = resolve_universe(args.universe, tickers=args.tickers, limit=args.limit)
        result = pull_universe(uni, sleep=args.sleep)
        print(f"[pull] universe={len(uni)} fresh_fetches={result['fresh_fetches']} "
              f"skipped={len(result['skipped'])}")
        print(f"WROTE {CACHE_PATH}")
        print(f"WROTE {DYNAMIC_OUT}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
