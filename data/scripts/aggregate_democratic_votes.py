#!/usr/bin/env python3
"""Aggregate the 56-folder "democratic board" keyword ballots: plurality, runoff, tiers, CSV.

================================================================================
DEPRECATED as a scheduled mechanism — PW-30 (2026-07-03). DO NOT WIRE INTO THE LOOP.
================================================================================
  This aggregator collapses the per-folder keyword-alignment ballots written by
  run_democratic_board.py (each a keyword-regex screen over a vault folder's prose —
  NOT per-director reasoning) into the consensus written to
  extracted/portfolio/democratic_board/democratic_decisions.json. That whole 56-folder
  pipeline was NEVER wired into the daily loop, BY DESIGN, and is scheduled by NOTHING.
  It ran ONCE (cache frozen 2026-06-20 — a FROZEN HISTORICAL ARTIFACT; see the sibling
  README beside that JSON).

  The LIVE mechanism is the cheap 3-folder screen in coln_director_panel.py
  (Munger + Buffett + one model-matched perspective folder, gated by
  MIN_DIRECTOR_NOTES) — NOT this 56-folder aggregate. Per the PW-30 deprecate-not-delete
  decision this module is RETAINED for provenance / one-off manual reproduction only;
  it is intentionally left runnable but must not be scheduled or auto-invoked.
================================================================================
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
import csv
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

DEC = REPO_ROOT / "extracted/portfolio/sell_sweep_decisions.json"
REG = REPO_ROOT / "data/config/board_directors.json"
OUT_DIR = PORTFOLIO_DIR
VOTES_DIR = OUT_DIR / "votes"
QUORUM = 29
RUNOFF_MARGIN = 1  # top two within 1 vote triggers runoff
OPTIONAL_MARGIN = 5  # SELL vs HOLD margin for D_optional

BALLOTS = ("SELL_100", "TRIM_50", "HOLD", "DEFER", "ABSTAIN")
EXECUTE_BALLOTS = frozenset({"SELL_100", "TRIM_50"})


def load_votes(ticker: str, director_slugs: list[str], runoff: bool = False) -> list[dict]:
    votes = []
    for slug in director_slugs:
        suffix = "_runoff.json" if runoff else ".json"
        p = VOTES_DIR / ticker / f"{slug}{suffix.replace('.json', '')}"
        if runoff:
            p = VOTES_DIR / ticker / f"{slug}_runoff.json"
        else:
            p = VOTES_DIR / ticker / f"{slug}.json"
        if not p.exists():
            continue
        votes.append(json.loads(p.read_text()))
    return votes


def tally(votes: list[dict]) -> Counter:
    c = Counter()
    for v in votes:
        b = v.get("ballot", "ABSTAIN")
        if b != "ABSTAIN":
            c[b] += 1
    return c


def winner_from_tally(counts: Counter) -> tuple[str | None, bool]:
    """Return (winning_ballot, needs_runoff)."""
    if not counts:
        return None, False
    ranked = counts.most_common()
    top, top_n = ranked[0]
    if len(ranked) == 1:
        return top, False
    second, second_n = ranked[1]
    if top_n == second_n:
        return None, True
    if top_n - second_n <= RUNOFF_MARGIN:
        return None, True
    return top, False


def ballot_to_action(ballot: str) -> tuple[str, int]:
    if ballot == "SELL_100":
        return "SELL", 100
    if ballot == "TRIM_50":
        return "TRIM", 50
    return "HOLD", 0


def why_strings(votes: list[dict], final: str) -> tuple[str, str]:
    execute = EXECUTE_BALLOTS if final in EXECUTE_BALLOTS else {final}
    against = "HOLD" if final in EXECUTE_BALLOTS else "SELL_100"
    for_v = [v for v in votes if v.get("ballot") in execute][:3]
    against_v = [v for v in votes if v.get("ballot") == against][:3]

    def fmt(vs):
        parts = []
        for v in vs:
            parts.append(f"{v.get('display', v['director'])}: {v.get('claim_excerpt', '')[:80]}")
        return " | ".join(parts) if parts else ""

    return fmt(for_v), fmt(against_v)


def run_runoff(ticker: str, opt_a: str, opt_b: str) -> None:
    subprocess.run(
        [
            sys.executable,
            str(SCRIPT_DIR / "run_democratic_board.py"),
            "--runoff",
            f"{ticker}:{opt_a},{opt_b}",
            "--force",
        ],
        check=True,
        cwd=REPO_ROOT,
    )


def aggregate_ticker(ticker: str, row: dict, facts: dict, director_slugs: list[str]) -> dict:
    votes = load_votes(ticker, director_slugs, runoff=False)
    counts = tally(votes)
    non_abstain = sum(counts.values())

    if non_abstain < QUORUM:
        final = "HOLD"
        tier = "D_split"
        margin = 0
        runoff_triggered = False
    else:
        winner, needs_runoff = winner_from_tally(counts)
        runoff_triggered = needs_runoff
        if needs_runoff:
            ranked = counts.most_common(2)
            opt_a, opt_b = ranked[0][0], ranked[1][0]
            run_runoff(ticker, opt_a, opt_b)
            rv = load_votes(ticker, director_slugs, runoff=True)
            rcounts = tally(rv)
            rw, _ = winner_from_tally(rcounts)
            if rw is None or rcounts.most_common(1)[0][1] == (
                rcounts.most_common(2)[1][1] if len(rcounts) > 1 else -1
            ):
                final = "HOLD"
                tier = "D_split"
            else:
                final = rw
                tier = classify_tier(final, rcounts)
            counts = rcounts
            votes = rv
        else:
            final = winner or "HOLD"
            tier = classify_tier(final, counts)

    ranked = counts.most_common()
    margin = ranked[0][1] - ranked[1][1] if len(ranked) > 1 else ranked[0][1] if ranked else 0

    if tier == "D_execute" and final == "SELL_100":
        hold_n = counts.get("HOLD", 0)
        sell_n = counts.get("SELL_100", 0)
        if sell_n - hold_n < OPTIONAL_MARGIN:
            tier = "D_optional"

    action, sell_pct = ballot_to_action(final)
    units = row.get("units") or 0
    units_to_sell = int(round(units * sell_pct / 100)) if sell_pct else 0
    if sell_pct == 100 and units:
        units_to_sell = units
    elif sell_pct > 0 and units and units_to_sell == 0:
        units_to_sell = 1

    mv = row.get("market_value") or 0
    inr_freed = round(mv * sell_pct / 100, 2) if sell_pct else 0
    avg, live = row.get("avg_cost"), row.get("live_price")
    pnl = round((live - avg) * units_to_sell, 2) if avg and live and units_to_sell else None

    why_for, why_against = why_strings(votes, final)

    return {
        "ticker": ticker,
        "name": row.get("name"),
        "market_value": mv,
        "final_ballot": final,
        "tier": tier,
        "action": action,
        "sell_pct": sell_pct,
        "units": units,
        "units_to_sell": units_to_sell,
        "inr_freed": inr_freed,
        "pnl_if_sold": pnl,
        "vote_margin": margin,
        "vote_counts": dict(counts),
        "quorum": non_abstain,
        "runoff_triggered": runoff_triggered,
        "why_for": why_for,
        "why_against": why_against,
        "pl_pct": row.get("pl_pct"),
        "verdict": facts.get("verdict"),
        "conv": facts.get("conv"),
    }


def classify_tier(ballot: str, counts: Counter) -> str:
    if ballot in EXECUTE_BALLOTS:
        return "D_execute"
    if ballot == "DEFER":
        return "D_defer"
    return "D_hold"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-runoff", action="store_true", help="Do not spawn runoff subprocess")
    args = ap.parse_args()

    if args.skip_runoff:
        global run_runoff
        run_runoff = lambda *a, **k: None  # noqa: E731

    doc = json.loads(DEC.read_text())
    reg = json.loads(REG.read_text())
    slugs = [d["slug"] for d in reg["directors"]]

    results = []
    for row in doc["decisions"]:
        if row.get("sell_pct", 0) <= 0:
            continue
        t = row["ticker"]
        facts_path = OUT_DIR / f"{t}_facts.json"
        facts = json.loads(facts_path.read_text()) if facts_path.exists() else {}
        results.append(aggregate_ticker(t, row, facts, slugs))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_json = OUT_DIR / "democratic_decisions.json"
    out_json.write_text(json.dumps({
        "as_of": datetime.now(timezone.utc).isoformat(),
        "quorum_required": QUORUM,
        "decisions": results,
    }, indent=2))

    # Summary
    execute = [r for r in results if r["tier"] in ("D_execute", "D_optional") and r["sell_pct"] > 0]
    d_exec = [r for r in results if r["tier"] == "D_execute"]
    summary = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "total_candidates": len(results),
        "D_execute": len(d_exec),
        "D_optional": sum(1 for r in results if r["tier"] == "D_optional"),
        "D_hold": sum(1 for r in results if r["tier"] == "D_hold"),
        "D_defer": sum(1 for r in results if r["tier"] == "D_defer"),
        "D_split": sum(1 for r in results if r["tier"] == "D_split"),
        "inr_freed_execute": round(sum(r["inr_freed"] for r in d_exec), 2),
        "pnl_if_sold_execute": round(sum(r["pnl_if_sold"] or 0 for r in d_exec), 2),
    }
    (REPO_ROOT / "extracted/portfolio/democratic_sell_summary.json").write_text(
        json.dumps(summary, indent=2)
    )

    # CSV — D_execute only (core democratic)
    csv_path = REPO_ROOT / "extracted/portfolio/sell_sweep_execution_democratic.csv"
    with csv_path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "ticker", "name", "action", "sell_pct", "units", "units_to_sell",
            "inr_freed", "pnl_if_sold", "pl_pct", "final_ballot", "vote_margin",
            "tier", "why_for", "why_against", "verdict", "conv",
        ])
        for r in sorted(d_exec, key=lambda x: -x["inr_freed"]):
            w.writerow([
                r["ticker"], r["name"], r["action"], r["sell_pct"],
                r["units"], r["units_to_sell"], r["inr_freed"], r["pnl_if_sold"],
                r["pl_pct"], r["final_ballot"], r["vote_margin"], r["tier"],
                r["why_for"][:200], r["why_against"][:200],
                r["verdict"], r["conv"],
            ])

    print(json.dumps(summary, indent=2))
    print(f"wrote {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
