#!/usr/bin/env python3
"""3-director sign-off panel for col-N verdict words on UNVOTED names (Phase 3).

The democratic board (56 directors) only votes the held-sell-sweep set. New /
unvoted names have no consensus row in democratic_decisions.json. Per the plan,
those names get a CHEAP 3-director panel — NOT a full 56-director ballot:

    Charlie Munger  +  Warren Buffett  +  the ONE perspective director whose lens
    matches the dossier's brain_model  (coln_board_align.perspective_for_model).

Each director's ballot is produced by REUSING the existing democratic-board voter
(board_vote.cast_vote -> classify_ballot): equal-weight, vault-scoped retrieval
inside that director's prefix, heuristic SELL_100/TRIM_50/HOLD/DEFER/ABSTAIN. No
new judgment logic — we collapse the three ballots into an EXIT/KEEP/NEUTRAL
directive and ask coln_board_align.word_vs_directive whether the col-N WORD
CONTRADICTS it. The bar is deliberately low: only a clear panel majority that
directly opposes the verdict word fails the gate (a tie / weak / abstaining panel
=> NEUTRAL => aligned). The panel signs OFF; it never re-grades.

REUSE: board_vote.cast_vote (the equal-weight director voter), board_directors.json
(the registry), coln_board_align (EXIT/KEEP/NEUTRAL + word_vs_directive + the
brain_model->perspective map).

The brain consult inside cast_vote hits LanceDB; this module is the only network
touch and runs at most 3 retrievals per unvoted name. Failures degrade to ABSTAIN
(never fabricate a vote); an all-abstain panel => NEUTRAL => aligned (can't refute).
"""
from __future__ import annotations

import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
DIRECTORS_JSON = REPO_ROOT / "data/config/board_directors.json"
WC_JSON = REPO_ROOT / "extracted/portfolio/wc_fv_overlay.json"

sys.path.insert(0, str(SCRIPT_DIR))
import coln_board_align as cba

# Ballots the panel directors can cast (mirrors board_vote.BALLOTS).
_EXIT_BALLOTS = frozenset({"SELL_100", "TRIM_50"})
_KEEP_BALLOTS = frozenset({"HOLD"})


def _load_board_vote():
    """Import board_vote.py lazily (it pulls in LanceDB at import time)."""
    path = SCRIPT_DIR / "board_vote.py"
    spec = importlib.util.spec_from_file_location("board_vote", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_registry() -> dict[str, dict]:
    reg = json.loads(DIRECTORS_JSON.read_text())
    return {d["slug"]: d for d in reg["directors"]}


def panel_members(brain_model: str | None, registry: dict[str, dict]) -> list[dict]:
    """Munger + Buffett + the brain_model-matched perspective director.

    De-duplicated and verified against the registry; any missing slug is simply
    dropped (the panel still has the two mentors at minimum)."""
    available = set(registry)
    persp = cba.perspective_for_model(brain_model, available=available)
    slugs: list[str] = []
    for s in ("charlie-munger", "warren-buffett", persp):
        if s in registry and s not in slugs:
            slugs.append(s)
    return [registry[s] for s in slugs]


def _facts_for(ticker: str, *, company: str, verdict_v2: str, conviction: int,
               mos_pct: float | None, market_value: float | None,
               pl_pct: float | None) -> dict:
    """Minimal facts dict board_vote.cast_vote / build_query expect.

    We feed the dossier's OWN verdict/conviction/MoS so the directors' fact-nudges
    (board_vote.classify_ballot) see the same picture the maker did — but the
    retrieval (each director's vault prose) does the real talking."""
    return {
        "ticker": ticker,
        "company": company or ticker,
        "verdict": (verdict_v2 or "").upper(),
        "conv": conviction,
        "mos_pct": mos_pct,
        "market_value": market_value or 0,
        "pl_pct": pl_pct,
        "live_price": None,
    }


def collapse_panel(ballots: list[str]) -> tuple[str, str]:
    """Collapse <=3 director ballots into an EXIT / KEEP / NEUTRAL directive.

    Rule (conservative — the panel only SIGNS OFF, so we declare a directive only
    on a real lean):
      * EXIT  if exit-votes (SELL_100/TRIM_50) strictly outnumber keep-votes (HOLD)
      * KEEP  if keep-votes strictly outnumber exit-votes
      * NEUTRAL otherwise (tie, all-DEFER, all-ABSTAIN, or mixed-with-no-majority)
    DEFER/ABSTAIN are explicitly non-directional (they neither exit nor keep)."""
    c = Counter(ballots)
    exit_n = sum(c[b] for b in _EXIT_BALLOTS)
    keep_n = sum(c[b] for b in _KEEP_BALLOTS)
    tally = ",".join(f"{b}:{n}" for b, n in c.items()) or "(no votes)"
    if exit_n > keep_n:
        return cba.EXIT, f"panel leans EXIT ({tally})"
    if keep_n > exit_n:
        return cba.KEEP, f"panel leans KEEP ({tally})"
    return cba.NEUTRAL, f"panel is non-directional ({tally})"


def run_panel(
    ticker: str,
    verdict_word: str,
    *,
    company: str,
    brain_model: str | None,
    verdict_v2: str = "",
    conviction: int = 2,
    mos_pct: float | None = None,
    market_value: float | None = None,
    pl_pct: float | None = None,
    cast_vote=None,
    registry: dict[str, dict] | None = None,
    wc_overlay: dict | None = None,
) -> dict:
    """Run the 3-director panel for ONE unvoted name and check the verdict word.

    Returns {aligned, directive, reason, board_basis, ballots}. `cast_vote`,
    `registry`, `wc_overlay` are injectable for the offline self-test; in
    production they default to the real board voter / registry / WC overlay.
    """
    reg = registry if registry is not None else _load_registry()
    members = panel_members(brain_model, reg)

    if cast_vote is None:
        cast_vote = _load_board_vote().cast_vote
    if wc_overlay is None:
        try:
            wc_overlay = json.loads(WC_JSON.read_text())
        except (OSError, json.JSONDecodeError):
            wc_overlay = {"tickers": {}, "target_hit_tickers": []}

    facts = _facts_for(ticker, company=company, verdict_v2=verdict_v2,
                       conviction=conviction, mos_pct=mos_pct,
                       market_value=market_value, pl_pct=pl_pct)

    ballots: list[str] = []
    detail: list[str] = []
    for d in members:
        try:
            vote = cast_vote(ticker, d, facts, wc_overlay)
            b = vote.get("ballot", "ABSTAIN")
        except Exception as exc:  # noqa: BLE001
            b = "ABSTAIN"
            print(f"  [warn] panel director {d.get('slug')} failed: {exc}",
                  file=sys.stderr)
        ballots.append(b)
        detail.append(f"{d.get('display', d.get('slug'))}={b}")

    directive, why = collapse_panel(ballots)
    aligned, reason = cba.word_vs_directive(verdict_word, directive)
    basis = f"3-director panel [{', '.join(detail)}] -> {why}"
    return {
        "aligned": aligned,
        "directive": directive,
        "reason": reason,
        "board_basis": basis,
        "ballots": detail,
    }


# ---------------------------------------------------------------------------
# Self-test (offline; injected fake cast_vote + registry — no network/LanceDB)
# ---------------------------------------------------------------------------
def _test() -> int:
    print("=" * 64)
    print("coln_director_panel.py --test (offline)")
    print("=" * 64)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    fake_reg = {
        "charlie-munger": {"slug": "charlie-munger", "display": "Charlie Munger"},
        "warren-buffett": {"slug": "warren-buffett", "display": "Warren Buffett"},
        "soic": {"slug": "soic", "display": "Soic"},
        "saurabh-mukherjea": {"slug": "saurabh-mukherjea", "display": "Saurabh Mukherjea"},
        "guy-spier": {"slug": "guy-spier", "display": "Guy Spier"},
    }

    # panel membership: platform -> munger + buffett + soic
    members = panel_members("platform", fake_reg)
    check("panel has exactly 3 members", len(members) == 3)
    check("panel includes munger + buffett",
          {m["slug"] for m in members} >= {"charlie-munger", "warren-buffett"})
    check("panel includes brain_model perspective (platform->soic)",
          any(m["slug"] == "soic" for m in members))

    # collapse logic
    check("2 SELL vs 1 HOLD -> EXIT",
          collapse_panel(["SELL_100", "SELL_100", "HOLD"])[0] == cba.EXIT)
    check("2 HOLD vs 1 SELL -> KEEP",
          collapse_panel(["HOLD", "HOLD", "SELL_100"])[0] == cba.KEEP)
    check("1 SELL vs 1 HOLD vs 1 DEFER -> NEUTRAL (tie)",
          collapse_panel(["SELL_100", "HOLD", "DEFER"])[0] == cba.NEUTRAL)
    check("all ABSTAIN -> NEUTRAL",
          collapse_panel(["ABSTAIN", "ABSTAIN", "ABSTAIN"])[0] == cba.NEUTRAL)
    check("TRIM counts as exit",
          collapse_panel(["TRIM_50", "TRIM_50", "HOLD"])[0] == cba.EXIT)

    # run_panel end-to-end with an injected cast_vote
    def all_hold(ticker, director, facts, wc, **kw):
        return {"ballot": "HOLD", "director": director["slug"]}

    def all_sell(ticker, director, facts, wc, **kw):
        return {"ballot": "SELL_100", "director": director["slug"]}

    # panel says KEEP; col-N WATCH -> aligned
    r = run_panel("IGI", "WATCH", company="IGI Ltd", brain_model="platform",
                  cast_vote=all_hold, registry=fake_reg, wc_overlay={})
    check("panel KEEP + WATCH -> aligned",
          r["aligned"] is True and r["directive"] == cba.KEEP)
    # panel says KEEP; col-N AVOID -> contradiction
    r = run_panel("IGI", "AVOID", company="IGI Ltd", brain_model="platform",
                  cast_vote=all_hold, registry=fake_reg, wc_overlay={})
    check("panel KEEP + AVOID -> contradiction (gate would fail)",
          r["aligned"] is False)
    # panel says EXIT; col-N BUY -> contradiction
    r = run_panel("XYZ", "BUY", company="XYZ Ltd", brain_model="platform",
                  cast_vote=all_sell, registry=fake_reg, wc_overlay={})
    check("panel EXIT + BUY -> contradiction", r["aligned"] is False)
    # panel says EXIT; col-N WATCH -> aligned
    r = run_panel("XYZ", "WATCH", company="XYZ Ltd", brain_model="platform",
                  cast_vote=all_sell, registry=fake_reg, wc_overlay={})
    check("panel EXIT + WATCH -> aligned", r["aligned"] is True)

    # a director that throws -> ABSTAIN, panel degrades to NEUTRAL -> aligned
    def buffett_throws(ticker, director, facts, wc, **kw):
        if director["slug"] == "warren-buffett":
            raise RuntimeError("brain down")
        return {"ballot": "ABSTAIN", "director": director["slug"]}

    r = run_panel("ABC", "BUY", company="ABC", brain_model="general",
                  cast_vote=buffett_throws, registry=fake_reg, wc_overlay={})
    check("director failure -> ABSTAIN -> NEUTRAL -> aligned (can't refute)",
          r["aligned"] is True and r["directive"] == cba.NEUTRAL)
    check("basis records the per-director ballots", "Charlie Munger=" in r["board_basis"])

    print("=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64)
    return 0 if ok else 1


if __name__ == "__main__":
    if "--test" in sys.argv:
        raise SystemExit(_test())
    print(__doc__)
