#!/usr/bin/env python3
"""Batch round-1 democratic board votes with checkpoint/resume."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
sys.path.insert(0, str(SCRIPT_DIR))

from board_vote import cast_vote  # noqa: E402

DEC = REPO_ROOT / "extracted/portfolio/sell_sweep_decisions.json"
REG = REPO_ROOT / "data/config/board_directors.json"
WC = REPO_ROOT / "extracted/portfolio/wc_fv_overlay.json"
OUT_DIR = REPO_ROOT / "extracted/portfolio/democratic_board"
VOTES_DIR = OUT_DIR / "votes"


def vote_path(ticker: str, director: str, runoff: bool = False) -> Path:
    if runoff:
        return VOTES_DIR / ticker / f"{director}_runoff.json"
    return VOTES_DIR / ticker / f"{director}.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit-tickers", type=int, default=0)
    ap.add_argument("--limit-directors", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--runoff", default=None, help="TICKER:OPT_A,OPT_B")
    args = ap.parse_args()

    doc = json.loads(DEC.read_text())
    reg = json.loads(REG.read_text())
    wc = json.loads(WC.read_text())
    directors = reg["directors"]
    if args.limit_directors:
        directors = directors[: args.limit_directors]

    tickers = [d["ticker"] for d in doc["decisions"] if d.get("sell_pct", 0) > 0]
    if args.limit_tickers:
        tickers = tickers[: args.limit_tickers]

    runoff_map: dict[str, tuple[str, str]] = {}
    if args.runoff:
        for part in args.runoff.split(";"):
            t, opts = part.split(":", 1)
            a, b = opts.split(",", 1)
            runoff_map[t.strip()] = (a.strip(), b.strip())

    done = skipped = errors = 0
    for ticker in tickers:
        facts_path = OUT_DIR / f"{ticker}_facts.json"
        if not facts_path.exists():
            print(f"skip {ticker}: no facts", file=sys.stderr)
            continue
        facts = json.loads(facts_path.read_text())
        VOTES_DIR.joinpath(ticker).mkdir(parents=True, exist_ok=True)
        runoff = runoff_map.get(ticker)

        for d in directors:
            slug = d["slug"]
            out = vote_path(ticker, slug, runoff=bool(runoff))
            if out.exists() and not args.force:
                skipped += 1
                continue
            try:
                result = cast_vote(ticker, d, facts, wc, runoff=runoff)
                out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
                done += 1
            except Exception as e:
                errors += 1
                print(f"ERR {ticker}/{slug}: {e}", file=sys.stderr)

    status = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "tickers": len(tickers),
        "directors": len(directors),
        "votes_written": done,
        "skipped": skipped,
        "errors": errors,
    }
    (OUT_DIR / "run_status.json").write_text(json.dumps(status, indent=2))
    print(json.dumps(status, indent=2))
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
