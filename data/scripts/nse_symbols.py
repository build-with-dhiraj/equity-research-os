#!/usr/bin/env python3
"""nse_symbols.py — single NSE / yfinance / screener alias authority (PW-22).

Loads data/config/nse_symbol_overrides.json. All alias lookups go through here.
"""
from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import CONFIG_DIR  # noqa: E402

_OVERRIDES_PATH = CONFIG_DIR / "nse_symbol_overrides.json"


@lru_cache(maxsize=1)
def _load() -> dict:
    data = json.loads(_OVERRIDES_PATH.read_text(encoding="utf-8"))
    out: dict[str, dict[str, str]] = {}
    for key in ("nse_symbol", "screener_slug", "dashboard_ticker", "yahoo_suffix",
                "bse_suffix", "held_company_name"):
        raw = data.get(key) or {}
        if key == "bse_suffix":
            out[key] = {str(k): str(v) for k, v in raw.items()}
        elif key == "held_company_name":
            out[key] = {str(k): str(v).upper() for k, v in raw.items()}
        else:
            out[key] = {str(k).upper(): str(v).upper() for k, v in raw.items()}
    return out


def nse_symbol(ticker: str) -> str:
    """Dashboard ticker -> NSE API symbol (bare, no .NS)."""
    t = ticker.upper()
    return _load()["nse_symbol"].get(t, t)


def screener_slug(ticker: str) -> str:
    """Dashboard ticker -> screener.in company slug."""
    t = ticker.upper()
    return _load()["screener_slug"].get(t, t)


def dashboard_ticker(label: str) -> str:
    """Dashboard cell label -> canonical dossier ticker (e.g. IGIL -> IGI)."""
    u = label.upper()
    return _load()["dashboard_ticker"].get(u, u)


def yahoo_symbol(ticker: str) -> str:
    """Dashboard ticker -> yfinance symbol with .NS suffix."""
    t = ticker.upper()
    return _load()["yahoo_suffix"].get(t, f"{t}.NS")


def bse_suffix(isin_or_code: str) -> str | None:
    """Optional BSE suffix override for yfinance (e.g. 543225 -> .BO)."""
    return _load()["bse_suffix"].get(str(isin_or_code))


def held_company_alias(company_name: str) -> str | None:
    """INDmoney company display name -> dashboard ticker, or None."""
    return _load()["held_company_name"].get(company_name.strip())



# Back-compat dict views for migrated call sites

def yahoo_overrides() -> dict[str, str]:
    return dict(_load()["yahoo_suffix"])


def nse_symbol_aliases() -> dict[str, str]:
    return dict(_load()["nse_symbol"])


def screener_slug_aliases() -> dict[str, str]:
    return dict(_load()["screener_slug"])


def dashboard_ticker_aliases() -> dict[str, str]:
    return dict(_load()["dashboard_ticker"])


def held_company_aliases() -> dict[str, str]:
    return dict(_load()["held_company_name"])


def _self_test() -> int:
    ok = True

    def check(label: str, cond: bool) -> None:
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    # IGI ↔ IGIL round-trip (the PW-10 inverted-pair fix)
    check("IGI nse_symbol -> IGIL", nse_symbol("IGI") == "IGIL")
    check("IGI screener_slug -> IGIL", screener_slug("IGI") == "IGIL")
    check("IGI yahoo -> IGIL.NS", yahoo_symbol("IGI") == "IGIL.NS")
    check("IGIL dashboard_ticker -> IGI", dashboard_ticker("IGIL") == "IGI")
    check("IGI round-trip: dashboard_ticker(nse_symbol(IGI)) == IGI",
          dashboard_ticker(nse_symbol("IGI")) == "IGI")
    check("IGIL round-trip: nse_symbol(dashboard_ticker(IGIL)) == IGIL",
          nse_symbol(dashboard_ticker("IGIL")) == "IGIL")
    check("ZOMATO yahoo -> ETERNAL.NS", yahoo_symbol("ZOMATO") == "ETERNAL.NS")
    check("M&M yahoo preserved", yahoo_symbol("M&M") == "M&M.NS")
    check("unknown ticker yahoo adds .NS", yahoo_symbol("RELIANCE") == "RELIANCE.NS")
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(_self_test())
