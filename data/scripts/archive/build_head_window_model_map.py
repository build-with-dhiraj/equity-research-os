#!/usr/bin/env python3
"""Build brain_model + live price map for head-window upgrade targets."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dossier_fm import load_all_dossiers, normalize_brain_model, parse_float

SCOPE = REPO_ROOT / "extracted/portfolio/head_window_upgrade_scope.json"
OUT = REPO_ROOT / "extracted/portfolio/head_window_model_map.json"

VAL_HINTS = {
    "bank": "justified-P/B",
    "insurance": "PE embedded value",
    "commodity-cyclical": "mid-cycle-EPS",
    "utility-psu": "DCF",
    "platform": "reverse-DCF",
    "capital-goods": "DCF",
    "consumer-brand": "DCF",
    "general": "DCF",
}


def fetch_live_prices(tickers: list[str]) -> dict[str, float | None]:
    try:
        import yfinance as yf
    except ImportError:
        return {t: None for t in tickers}

    out: dict[str, float | None] = {}
    for i, t in enumerate(tickers):
        sym = "ETERNAL.NS" if t == "ZOMATO" else f"{t}.NS"
        try:
            hist = yf.Ticker(sym).history(period="5d")
            if hist.empty:
                out[t] = None
            else:
                out[t] = round(float(hist["Close"].iloc[-1]), 2)
        except Exception:
            out[t] = None
        if i % 20 == 19:
            time.sleep(0.3)
    return out


def main():
    scope = json.loads(SCOPE.read_text())
    targets = scope["all_targets"]
    all_d = load_all_dossiers()
    live = fetch_live_prices(targets)

    rows = {}
    for t in targets:
        if t not in all_d:
            rows[t] = {"error": "no_dossier"}
            continue
        fp, fm, text = all_d[t]
        model = normalize_brain_model(fm, text)
        dossier_price = parse_float(fm.get("current_price"))
        lp = live.get(t)
        stale = False
        if lp and dossier_price and dossier_price > 0:
            stale = abs(lp - dossier_price) / dossier_price > 0.05
        rows[t] = {
            "ticker": t,
            "dossier_path": str(fp.relative_to(ROOT)),
            "brain_model": model,
            "val_method": VAL_HINTS.get(model, "DCF"),
            "company": fm.get("company") or t,
            "dossier_price": dossier_price,
            "live_price": lp,
            "price_stale": stale,
        }

    OUT.write_text(json.dumps(rows, indent=2))
    stale_n = sum(1 for r in rows.values() if r.get("price_stale"))
    print(f"mapped {len(rows)} tickers, stale_price={stale_n}, wrote {OUT}")


if __name__ == "__main__":
    main()
