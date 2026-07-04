#!/usr/bin/env python3
"""3-folder KEYWORD-ALIGNMENT SCREEN for col-N verdict words on UNVOTED names (Phase 3).

WHAT THIS ACTUALLY IS (honest mechanism description — PW-30)
  This is an ADVISORY keyword-alignment screen, NOT a panel of experts reasoning
  about a stock. "Director" = a vault folder; a "ballot" = the output of a
  deterministic keyword-regex screen (board_vote.classify_ballot) run over the
  top-few atomics retrieved from inside that folder's path_prefix. Nothing here
  deliberates, argues, or forms a view — it counts SELL/HOLD/DEFER/TRIM keyword
  hits in retrieved prose. The three folder-ballots are collapsed into an
  EXIT/KEEP/NEUTRAL directive and coln_board_align.word_vs_directive checks only
  whether the col-N verdict WORD directly CONTRADICTS that directive.

THE SCOPED-BACKGROUND ("56-director board") IS A FROZEN HISTORICAL ARTIFACT
  The full 56-folder keyword screen ran ONCE (extracted/portfolio/democratic_board/
  democratic_decisions.json, generated 2026-06-20) and is scheduled by NOTHING —
  its scheduled driver is DEPRECATED (PW-30; see run_democratic_board.py /
  aggregate_democratic_votes.py banners). The LIVE mechanism is THIS cheap 3-folder
  screen over UNVOTED names — NOT a full 56-folder ballot:

    Charlie Munger  +  Warren Buffett  +  the ONE model-matched perspective folder
    (coln_board_align.perspective_for_model), gated by MIN_DIRECTOR_NOTES so a
    too-thin folder never fills the third seat (falls back, else runs 2-seat).

  The two mentor folders are FIXED seats; the third (model-matched) seat is the
  only variable one and is subject to the thin-corpus gate below.

  The bar is deliberately low: only a clear majority of the folder-ballots that
  directly opposes the verdict word fails the gate (a tie / weak / abstaining
  screen => NEUTRAL => aligned). This screen only FLAGS a contradiction for human
  review; it NEVER re-grades and NEVER vetoes col-N publication (advisory only).

REUSE: board_vote.cast_vote (the equal-weight per-folder keyword screen),
board_directors.json (the folder registry), coln_board_align (EXIT/KEEP/NEUTRAL +
word_vs_directive + the brain_model->perspective map).

The retrieval inside cast_vote hits LanceDB; this module is the only network touch
and runs at most 3 retrievals per unvoted name. Failures degrade to ABSTAIN (never
fabricate a ballot); an all-abstain screen => NEUTRAL => aligned (can't refute).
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

import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DIRECTORS_JSON = REPO_ROOT / "data/config/board_directors.json"
WC_JSON = REPO_ROOT / "extracted/portfolio/wc_fv_overlay.json"

sys.path.insert(0, str(SCRIPT_DIR))
import coln_board_align as cba

# Ballots the panel directors can cast (mirrors board_vote.BALLOTS).
_EXIT_BALLOTS = frozenset({"SELL_100", "TRIM_50"})
_KEEP_BALLOTS = frozenset({"HOLD"})

# THIN-CORPUS GATE (PW-30). The keyword-alignment screen is only meaningful if the
# folder it screens actually contains prose. The model-matched (3rd) seat may ONLY
# be filled by a perspective folder whose path_prefix holds AT LEAST this many
# markdown files (counted recursively — notes live under atomic/ and raw/ subdirs,
# and board_vote scopes retrieval with `vault_path LIKE 'prefix%'`, so the recursive
# count is the semantically-correct measure of "notes available to this folder").
# A too-thin folder is dropped in favour of the next eligible perspective folder
# (deterministic order from coln_board_align.perspective_candidates_for_model); if
# none qualify, the screen runs as a 2-seat panel (Munger + Buffett) with a logged
# note. The two mentor folders are FIXED seats and are NEVER subject to this gate
# (per PW-27 they hold >1,000 notes each — the gate is about the variable 3rd seat).
MIN_DIRECTOR_NOTES = 5


def _count_director_notes(director: dict) -> int:
    """Cheap recursive count of markdown files under a director folder's path_prefix.

    Counted at seat-selection time (a single glob, no new state). Returns 0 when the
    director has no path_prefix (e.g. the WC pseudo-director) or the folder is absent.
    Paths in the registry are repo-relative (e.g. 'vault/perspectives/soic/')."""
    prefix = director.get("path_prefix")
    if not prefix:
        return 0
    p = Path(prefix)
    if not p.is_absolute():
        p = REPO_ROOT / prefix
    if not p.exists():
        return 0
    return sum(1 for _ in p.rglob("*.md"))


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


def panel_members(
    brain_model: str | None,
    registry: dict[str, dict],
    *,
    note_counter=None,
    min_notes: int = MIN_DIRECTOR_NOTES,
) -> list[dict]:
    """Munger + Buffett (FIXED seats) + one model-matched perspective folder (GATED).

    The two mentor folders are fixed seats and are added unconditionally (verified
    present in the registry; never gated). The THIRD seat is the model-matched
    perspective folder, subject to the PW-30 thin-corpus gate: it is filled by the
    FIRST candidate from coln_board_align.perspective_candidates_for_model whose
    folder holds >= `min_notes` markdown files. If the primary is too thin we fall
    back to the next eligible perspective folder (deterministic order); if NONE
    qualify, we return a 2-seat panel (the two mentors) and log the degrade.

    `note_counter(director_dict) -> int` is injectable for the offline self-test;
    in production it defaults to a cheap recursive markdown glob under path_prefix.
    De-duplicated and verified against the registry throughout."""
    if note_counter is None:
        note_counter = _count_director_notes

    available = set(registry)
    slugs: list[str] = []
    for s in ("charlie-munger", "warren-buffett"):
        if s in registry and s not in slugs:
            slugs.append(s)

    # Third (model-matched) seat — walk the deterministic candidate chain and take
    # the first eligible folder that clears the thin-corpus gate.
    chosen = None
    skipped_thin: list[str] = []
    for cand in cba.perspective_candidates_for_model(brain_model, available=available):
        if cand in slugs:  # already a fixed seat (e.g. a mentor as a fall-back)
            continue
        n = note_counter(registry[cand])
        if n >= min_notes:
            chosen = cand
            break
        skipped_thin.append(f"{cand}({n})")

    if chosen is not None:
        slugs.append(chosen)
        if skipped_thin:
            print(f"  [board] 3rd seat: skipped thin folder(s) "
                  f"[{', '.join(skipped_thin)}] (< {min_notes} notes) -> using "
                  f"'{chosen}' ({note_counter(registry[chosen])} notes)",
                  file=sys.stderr)
    else:
        print(f"  [board] no perspective folder cleared the >= {min_notes}-note gate "
              f"for brain_model={brain_model!r} "
              f"(tried [{', '.join(skipped_thin) or 'none'}]); running a 2-seat "
              f"panel (Munger + Buffett only).", file=sys.stderr)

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
    """Collapse <=3 keyword-screen folder-ballots into an EXIT / KEEP / NEUTRAL directive.

    Rule (conservative — this screen only FLAGS a contradiction for review, so we
    declare a directive only on a real lean):
      * EXIT  if exit-ballots (SELL_100/TRIM_50) strictly outnumber keep-ballots (HOLD)
      * KEEP  if keep-ballots strictly outnumber exit-ballots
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
    note_counter=None,
) -> dict:
    """Run the 3-folder keyword-alignment screen for ONE unvoted name and check the word.

    Returns {aligned, directive, reason, board_basis, ballots}. Advisory only — a
    contradiction is FLAGGED for review, never used to re-grade or veto col-N.
    `cast_vote`, `registry`, `wc_overlay`, `note_counter` are injectable for the
    offline self-test; in production they default to the real per-folder keyword
    screen / registry / WC overlay / recursive note glob. The 3rd (model-matched)
    seat is subject to the MIN_DIRECTOR_NOTES thin-corpus gate (see panel_members).
    """
    reg = registry if registry is not None else _load_registry()
    members = panel_members(brain_model, reg, note_counter=note_counter)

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
        "sajal-kapoor": {"slug": "sajal-kapoor", "display": "Sajal Kapoor"},
    }

    # Injected note-counter for the offline test (fake dirs have no real vault).
    # Give every fake folder a healthy count so the gate passes by default; the
    # thin-folder / 2-seat cases below inject their OWN sparse counters.
    fat_notes = {s: 20 for s in fake_reg}

    def counter(reg_notes):
        return lambda d: reg_notes.get(d["slug"], 0)

    # panel membership: platform -> munger + buffett + soic (all folders fat enough)
    members = panel_members("platform", fake_reg, note_counter=counter(fat_notes))
    check("panel has exactly 3 members (all folders clear the note gate)",
          len(members) == 3)
    check("panel includes munger + buffett",
          {m["slug"] for m in members} >= {"charlie-munger", "warren-buffett"})
    check("panel includes brain_model perspective (platform->soic)",
          any(m["slug"] == "soic" for m in members))

    # THIN-CORPUS GATE (PW-30) — the model-matched primary is too thin, so the 3rd
    # seat falls back to the next eligible perspective folder (deterministic order).
    # platform primary = soic(4 < 5, thin); guy-spier is next in the fall-back chain
    # and is fat -> it takes the 3rd seat. Munger/Buffett unaffected.
    thin_soic = {"charlie-munger": 20, "warren-buffett": 20, "soic": 4,
                 "guy-spier": 20, "saurabh-mukherjea": 20, "sajal-kapoor": 20}
    members = panel_members("platform", fake_reg, note_counter=counter(thin_soic))
    slugs = {m["slug"] for m in members}
    check("thin primary (soic=4) -> 3rd seat falls back to an eligible perspective",
          len(members) == 3 and "soic" not in slugs
          and {"charlie-munger", "warren-buffett"} <= slugs)
    check("thin-fallback still yields a 3-member panel with a real perspective seat",
          len(slugs - {"charlie-munger", "warren-buffett"}) == 1)

    # 2-SEAT DEGRADE (PW-30) — EVERY perspective folder is too thin, so no 3rd seat
    # qualifies and the screen degrades to a 2-seat panel (Munger + Buffett only).
    all_thin = {"charlie-munger": 20, "warren-buffett": 20, "soic": 1,
                "guy-spier": 2, "saurabh-mukherjea": 3, "sajal-kapoor": 0}
    members = panel_members("platform", fake_reg, note_counter=counter(all_thin))
    slugs = {m["slug"] for m in members}
    check("all perspective folders thin -> 2-seat panel (Munger + Buffett only)",
          len(members) == 2 and slugs == {"charlie-munger", "warren-buffett"})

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

    # run_panel end-to-end with an injected keyword-screen (fat counter -> 3 seats)
    fat = counter(fat_notes)

    def all_hold(ticker, director, facts, wc, **kw):
        return {"ballot": "HOLD", "director": director["slug"]}

    def all_sell(ticker, director, facts, wc, **kw):
        return {"ballot": "SELL_100", "director": director["slug"]}

    # screen says KEEP; col-N WATCH -> aligned
    r = run_panel("IGI", "WATCH", company="IGI Ltd", brain_model="platform",
                  cast_vote=all_hold, registry=fake_reg, wc_overlay={}, note_counter=fat)
    check("screen KEEP + WATCH -> aligned",
          r["aligned"] is True and r["directive"] == cba.KEEP)
    # screen says KEEP; col-N AVOID -> contradiction
    r = run_panel("IGI", "AVOID", company="IGI Ltd", brain_model="platform",
                  cast_vote=all_hold, registry=fake_reg, wc_overlay={}, note_counter=fat)
    check("screen KEEP + AVOID -> contradiction (gate would fail)",
          r["aligned"] is False)
    # screen says EXIT; col-N BUY -> contradiction
    r = run_panel("XYZ", "BUY", company="XYZ Ltd", brain_model="platform",
                  cast_vote=all_sell, registry=fake_reg, wc_overlay={}, note_counter=fat)
    check("screen EXIT + BUY -> contradiction", r["aligned"] is False)
    # screen says EXIT; col-N WATCH -> aligned
    r = run_panel("XYZ", "WATCH", company="XYZ Ltd", brain_model="platform",
                  cast_vote=all_sell, registry=fake_reg, wc_overlay={}, note_counter=fat)
    check("screen EXIT + WATCH -> aligned", r["aligned"] is True)

    # a folder-screen that throws -> ABSTAIN, screen degrades to NEUTRAL -> aligned
    def buffett_throws(ticker, director, facts, wc, **kw):
        if director["slug"] == "warren-buffett":
            raise RuntimeError("brain down")
        return {"ballot": "ABSTAIN", "director": director["slug"]}

    r = run_panel("ABC", "BUY", company="ABC", brain_model="general",
                  cast_vote=buffett_throws, registry=fake_reg, wc_overlay={},
                  note_counter=fat)
    check("folder-screen failure -> ABSTAIN -> NEUTRAL -> aligned (can't refute)",
          r["aligned"] is True and r["directive"] == cba.NEUTRAL)
    check("basis records the per-folder ballots", "Charlie Munger=" in r["board_basis"])

    # run_panel end-to-end 2-SEAT DEGRADE — all perspective folders thin, so only the
    # two mentor folders screen; 2 SELL -> EXIT still checks the word. (PW-30)
    r = run_panel("DEF", "BUY", company="DEF", brain_model="platform",
                  cast_vote=all_sell, registry=fake_reg, wc_overlay={},
                  note_counter=counter(all_thin))
    check("2-seat degrade: 2 mentor SELL -> EXIT, + BUY -> contradiction flagged",
          r["aligned"] is False and r["directive"] == cba.EXIT
          and len(r["ballots"]) == 2)

    print("=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64)
    return 0 if ok else 1


if __name__ == "__main__":
    if "--test" in sys.argv:
        raise SystemExit(_test())
    print(__doc__)
