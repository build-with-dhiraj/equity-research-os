#!/usr/bin/env python3
"""Parse Wealth Compass WhatsApp export into wc_fv_overlay.json."""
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
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ZIP_PATH = REPO_ROOT / "WhatsApp Chat - The Wealth Compass - Unified.zip"
OUT = REPO_ROOT / "extracted/portfolio/wc_fv_overlay.json"

TICKER_ALIASES = {
    "BAJAJ_AUTO": "BAJAJAUTO",
    "BAJAJ-AUTO": "BAJAJAUTO",
}


def norm_ticker(raw: str) -> str:
    t = raw.strip().upper().replace("-", "_")
    return TICKER_ALIASES.get(t, t.replace("_", ""))


def parse_inr(s: str) -> float | None:
    m = re.search(r"([\d,]+(?:\.\d+)?)", s.replace("₹", ""))
    return float(m.group(1).replace(",", "")) if m else None


def parse_chat(text: str) -> tuple[dict[str, dict], list[dict]]:
    recos: dict[str, dict] = {}
    targets: list[dict] = []

    blocks = re.split(r"\[(?:\d{2}/){2}\d{2},[^\]]+\]", text)
    for block in blocks:
        if "Ticker:" not in block and "Target Achieved" not in block:
            continue

        if "Target Achieved" in block:
            m = re.search(
                r"Our\s+([\w-]+)\s+recommendation.*?Buy\s+@\s+₹([\d,.]+).*?Target\s+₹([\d,.]+).*?achieved\s+today\s+\(([^)]+)\)",
                block,
                re.I | re.S,
            )
            if m:
                ticker = norm_ticker(m.group(1))
                targets.append({
                    "ticker": ticker,
                    "buy_price": parse_inr(m.group(2)),
                    "target_price": parse_inr(m.group(3)),
                    "achieved_date": m.group(4).strip(),
                })
            continue

        tm = re.search(r"Ticker:\s*(\S+)", block)
        if not tm:
            continue
        ticker = norm_ticker(tm.group(1))

        dm = re.search(r"Date:\s*([^\n]+)", block)
        reco_date = dm.group(1).strip() if dm else None

        fv = None
        for pat in (
            r"Fair Value:\s*INR\s*:?\s*INR\s*([\d,.]+)",
            r"Fair Value:\s*INR\s*([\d,.]+)",
        ):
            fm = re.search(pat, block, re.I)
            if fm:
                fv = parse_inr(fm.group(1))
                break

        bb = None
        bm = re.search(r"Buy Strictly Below:\s*INR\s*([\d,.]+)", block, re.I)
        if bm:
            bb = parse_inr(bm.group(1))

        cmp_ = None
        cm = re.search(r"Current Market Price:\s*INR\s*([\d,.]+)", block, re.I)
        if cm:
            cmp_ = parse_inr(cm.group(1))

        upside = None
        um = re.search(r"Potential Upside:\s*([\d.]+)%", block, re.I)
        if um:
            upside = float(um.group(1))

        pos = None
        pm = re.search(r"Position Size:\s*(\d+)%", block, re.I)
        if pm:
            pos = int(pm.group(1))

        entry = {
            "ticker": ticker,
            "reco_date": reco_date,
            "fair_value": fv,
            "buy_below": bb,
            "cmp_at_reco": cmp_,
            "upside_pct_at_reco": upside,
            "position_pct_flp": pos,
            "status": "active",
        }
        if ticker not in recos or (reco_date and reco_date > (recos[ticker].get("reco_date") or "")):
            recos[ticker] = entry

    target_hit = {t["ticker"] for t in targets}
    for t in target_hit:
        if t in recos:
            recos[t]["target_hit"] = True
            recos[t]["status"] = "target_achieved"

    return recos, targets


def main() -> int:
    if not ZIP_PATH.exists():
        print(f"ERROR: missing {ZIP_PATH}", file=__import__("sys").stderr)
        return 1

    with zipfile.ZipFile(ZIP_PATH) as zf:
        chat = zf.read("_chat.txt").decode("utf-8", errors="replace")

    recos, targets = parse_chat(chat)
    doc = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "source": str(ZIP_PATH.name),
        "policy": {
            "defer_threshold_pct": 15,
            "note": "Defer v2 sell when live upside to latest WC FV exceeds threshold",
        },
        "tickers": recos,
        "target_achievements": targets,
        "target_hit_tickers": sorted(target_hit := {t["ticker"] for t in targets}),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=2))
    print(f"wrote {OUT} tickers={len(recos)} target_hits={len(target_hit)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
