#!/usr/bin/env python3
"""Build per-ticker facts JSON for democratic board (non-binding)."""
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
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from dossier_fm import (
    get_conviction,
    get_iv_triple,
    get_mos,
    get_verdict,
    load_all_dossiers,
    parse_float,
)

DEC = REPO_ROOT / "extracted/portfolio/sell_sweep_decisions.json"
WC = REPO_ROOT / "extracted/portfolio/wc_fv_overlay.json"
OUT_DIR = REPO_ROOT / "extracted/portfolio/democratic_board"


def wc_status(ticker: str, live: float | None, wc: dict) -> dict:
    entry = wc.get("tickers", {}).get(ticker, {})
    hits = ticker in set(wc.get("target_hit_tickers") or [])
    fv = entry.get("fair_value")
    upside = None
    if fv and live and live > 0:
        upside = round((fv / live - 1) * 100, 1)
    return {
        "covered": bool(entry),
        "target_hit": hits,
        "fair_value": fv,
        "upside_to_fv_pct": upside,
    }


def main() -> int:
    if not DEC.exists():
        print(f"missing {DEC}", file=sys.stderr)
        return 1

    doc = json.loads(DEC.read_text())
    wc = json.loads(WC.read_text()) if WC.exists() else {"tickers": {}, "target_hit_tickers": []}
    dossiers = load_all_dossiers()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    tickers = [d["ticker"] for d in doc["decisions"] if d.get("sell_pct", 0) > 0]
    written = 0
    for t in tickers:
        row = next(d for d in doc["decisions"] if d["ticker"] == t)
        path, fm, _text = dossiers.get(t, (None, {}, ""))
        _, iv_base, _ = get_iv_triple(fm, _text) if fm else (0, 0, 0)

        live = row.get("live_price")
        facts = {
            "ticker": t,
            "company": row.get("name") or fm.get("company", t),
            "as_of": datetime.now(timezone.utc).isoformat(),
            "units": row.get("units"),
            "market_value": row.get("market_value"),
            "avg_cost": row.get("avg_cost"),
            "live_price": live,
            "pl_pct": row.get("pl_pct"),
            "pnl_if_sold_full": row.get("pnl_if_sold"),
            "verdict": get_verdict(fm) if fm else row.get("verdict"),
            "conv": get_conviction(fm) if fm else row.get("conv"),
            "mos_pct": get_mos(fm) if fm else row.get("mos_pct"),
            "iv_base": iv_base or row.get("iv_base"),
            "sell_pct_v2": row.get("sell_pct"),
            "dossier_path": str(path.relative_to(ROOT)) if path else row.get("dossier_path"),
            "wc": wc_status(t, float(live) if live else None, wc),
            "note": "Facts only — not authoritative for democratic votes",
        }
        out = OUT_DIR / f"{t}_facts.json"
        out.write_text(json.dumps(facts, indent=2))
        written += 1

    manifest = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "tickers": tickers,
        "count": written,
    }
    (OUT_DIR / "facts_manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"wrote {written} facts files to {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
