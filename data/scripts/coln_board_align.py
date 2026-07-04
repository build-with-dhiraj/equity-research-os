#!/usr/bin/env python3
"""Canonical home for the Column-N BOARD-ALIGNMENT contract (Phase 3).

This is the ONE place the deterministic "does the col-N verdict WORD contradict
the board?" map lives, shared — exactly like coln_verdict_word — by:
  * 77_synthesize_dashboard_why.py  (MAKER — emits `board_aligned`/`board_basis`)
  * 78_verify_dashboard_why.py      (CHECKER — RE-DERIVES the gate independently;
                                     it imports this shared *mechanical* contract
                                     the same way it already imports coln_verdict_word
                                     and v2_grade_schema — a shared GATE, not a shared
                                     JUDGMENT. The checker re-loads the board file and
                                     re-runs `board_aligned()` itself.)

WHAT "BOARD APPROVED" MEANS HERE (lightweight — per the plan)
  The existing democratic board (aggregate_democratic_votes.py) writes a consensus
  per held name to:

      extracted/portfolio/democratic_board/democratic_decisions.json

  schema (per decision):
      {ticker, name, final_ballot, tier, action, sell_pct, vote_counts, ...}
        tier in {D_execute, D_optional, D_hold, D_defer, D_split}
        final_ballot in {SELL_100, TRIM_50, HOLD, DEFER, ABSTAIN}
        action in {SELL, TRIM, HOLD}

  The col-N verdict WORD (from coln_verdict_word.verdict_word) is one of
  {BUY, HOLD, WATCH, SELL, AVOID}.

  ALIGNMENT (a CHECK, not a re-grade — we never flip the verdict):
    * board says EXIT  (tier D_execute/D_optional, ballot SELL_100/TRIM_50,
      action SELL/TRIM)  =>  col-N word must NOT be BUY.
      (SELL / AVOID / WATCH / HOLD are all acceptable — the board is at most as
      bullish as HOLD, so a BUY directly contradicts it.)
    * board says KEEP  (tier D_hold, ballot HOLD, action HOLD)  =>  col-N word
      must NOT be SELL or AVOID. (BUY / HOLD / WATCH acceptable.)
    * board DEFER / SPLIT (no firm directive) => no constraint -> ALIGNED.

  A direct contradiction => board_aligned: False -> the maker tags it and the
  checker FAILS the gate (route to NEEDS_REVIEW; never silently publish).

  For names with NO board decision (new names), this module does NOT decide — the
  caller runs the cheap 3-director panel (panel_aligned) and feeds its directive
  back through `word_vs_directive`.

Pure standard library. No network, no vault, no LLM. Read-only helpers.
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

import json
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

# The real consensus artifact (aggregate_democratic_votes.py OUT_DIR).
# NOTE: this is the ACTUAL path. The plan text referenced
# extracted/portfolio/democratic_decisions.json, but aggregate_democratic_votes.py
# writes to extracted/portfolio/democratic_board/democratic_decisions.json.
BOARD_DECISIONS = REPO_ROOT / "extracted/portfolio/democratic_board/democratic_decisions.json"

# The three abstract directives a board (or panel) consensus collapses to.
EXIT = "EXIT"     # board wants out (sell/trim)
KEEP = "KEEP"     # board wants to hold
NEUTRAL = "NEUTRAL"  # defer / split / no firm directive

# Tiers / ballots / actions that mean "get out".
_EXIT_TIERS = frozenset({"D_execute", "D_optional"})
_EXIT_BALLOTS = frozenset({"SELL_100", "TRIM_50"})
_EXIT_ACTIONS = frozenset({"SELL", "TRIM"})
# Tiers / ballots / actions that mean "keep holding".
_KEEP_TIERS = frozenset({"D_hold"})
_KEEP_BALLOTS = frozenset({"HOLD"})
_KEEP_ACTIONS = frozenset({"HOLD"})
# Tiers that carry no firm directive.
_NEUTRAL_TIERS = frozenset({"D_defer", "D_split"})

# col-N words that are "bullish" (a BUY recommendation).
_BULLISH_WORDS = frozenset({"BUY"})
# col-N words that are "bearish" (an exit recommendation).
_BEARISH_WORDS = frozenset({"SELL", "AVOID"})


# ---------------------------------------------------------------------------
# Board file loading + per-ticker decision lookup
# ---------------------------------------------------------------------------

def load_board(path: Path | str | None = None) -> dict[str, dict]:
    """Return {TICKER: decision_row} from the democratic board file.

    Empty dict if the file is missing/unreadable (callers then fall back to the
    3-director panel for every name; never fabricate a consensus)."""
    p = Path(path) if path else BOARD_DECISIONS
    if not p.exists():
        return {}
    try:
        doc = json.loads(p.read_text())
    except (json.JSONDecodeError, OSError):
        return {}
    out: dict[str, dict] = {}
    for row in doc.get("decisions", []):
        tk = (row.get("ticker") or "").upper().strip()
        if tk:
            out[tk] = row
    return out


def decision_directive(row: dict | None) -> str | None:
    """Collapse a board decision row to EXIT / KEEP / NEUTRAL.

    Returns None when there is NO row (no prior vote) — the caller must run the
    3-director panel. Reads tier first (authoritative), then falls back to
    final_ballot / action so a row written by any board version still maps."""
    if not row:
        return None
    tier = (row.get("tier") or "").strip()
    if tier in _EXIT_TIERS:
        return EXIT
    if tier in _KEEP_TIERS:
        return KEEP
    if tier in _NEUTRAL_TIERS:
        return NEUTRAL
    # tier absent/unknown -> fall back to ballot, then action
    ballot = (row.get("final_ballot") or "").strip().upper()
    if ballot in _EXIT_BALLOTS:
        return EXIT
    if ballot in _KEEP_BALLOTS:
        return KEEP
    if ballot in ("DEFER", "ABSTAIN"):
        return NEUTRAL
    action = (row.get("action") or "").strip().upper()
    if action in _EXIT_ACTIONS:
        return EXIT
    if action in _KEEP_ACTIONS:
        return KEEP
    return NEUTRAL


def word_vs_directive(verdict_word: str | None, directive: str | None) -> tuple[bool, str]:
    """The CORE deterministic check: does the col-N WORD contradict a directive?

    Returns (aligned, reason). DETERMINISTIC. Used identically by the maker
    (emit) and the checker (gate).

      directive EXIT  -> word must NOT be bullish (BUY)        else contradiction
      directive KEEP  -> word must NOT be bearish (SELL/AVOID) else contradiction
      directive NEUTRAL/None -> always aligned (no firm directive to contradict)
    """
    w = (verdict_word or "").upper().strip()
    if directive == EXIT:
        if w in _BULLISH_WORDS:
            return False, f"board says EXIT but col-N word is {w} (a buy recommendation)"
        return True, f"board says EXIT; col-N word {w} does not contradict (not a buy)"
    if directive == KEEP:
        if w in _BEARISH_WORDS:
            return False, f"board says KEEP but col-N word is {w} (an exit recommendation)"
        return True, f"board says KEEP; col-N word {w} does not contradict (not an exit)"
    # NEUTRAL or unknown directive: nothing firm to contradict
    return True, "board directive is neutral/absent; no constraint on the verdict word"


# ---------------------------------------------------------------------------
# Convenience: full board-alignment decision for a ticker WITH a board row
# ---------------------------------------------------------------------------

def board_aligned(
    ticker: str,
    verdict_word: str | None,
    board: dict[str, dict] | None = None,
) -> dict:
    """Resolve board alignment for a ticker that HAS a board decision.

    Returns {has_decision, aligned, directive, reason, board_basis}. When the
    ticker has NO board row, has_decision is False and aligned is None — the
    caller must invoke the 3-director panel.
    """
    bmap = board if board is not None else load_board()
    row = bmap.get((ticker or "").upper().strip())
    if row is None:
        return {
            "has_decision": False,
            "aligned": None,
            "directive": None,
            "reason": "no board decision on file for this ticker (run 3-director panel)",
            "board_basis": None,
        }
    directive = decision_directive(row)
    aligned, reason = word_vs_directive(verdict_word, directive)
    tier = row.get("tier")
    ballot = row.get("final_ballot")
    counts = row.get("vote_counts")
    basis = f"democratic_board consensus tier={tier} ballot={ballot}"
    if isinstance(counts, dict) and counts:
        basis += " votes=" + ",".join(f"{k}:{v}" for k, v in counts.items())
    return {
        "has_decision": True,
        "aligned": aligned,
        "directive": directive,
        "reason": reason,
        "board_basis": basis,
    }


# ---------------------------------------------------------------------------
# brain_model -> perspective-director slug (for the 3-director panel)
# ---------------------------------------------------------------------------

# The plan: panel = Munger + Buffett + "the one perspective director matching the
# dossier's brain_model". The perspective layer is voice-based, not model-tagged,
# so we map each v2 brain_model to the perspective voice whose lens best fits it.
# These are all real slugs present in data/config/board_directors.json (perspective
# layer). The mapping is intentionally conservative and documented.
MODEL_TO_PERSPECTIVE: dict[str, str] = {
    # branded consumer compounders -> the quality/consumer-franchise voice
    "consumer-brand": "saurabh-mukherjea",
    # cyclicals / commodity processors -> the cycle-aware capital-cycle voice
    "commodity-cyclical": "howard-marks",
    # PSU / utility / regulated -> the value-discipline / behavioural voice
    "utility-psu": "vishal-khandelwal",
    # capital goods / industrials -> the India growth-capex voice
    "capital-goods": "gaurav-tambade",
    # platforms / marketplaces / exchanges -> the disruption/quality-growth voice
    "platform": "soic",
    # banks / NBFCs -> the financials-focused voice
    "bank": "sajal-kapoor",
    # insurers -> nearest financials voice (no dedicated insurance perspective)
    "insurance": "sajal-kapoor",
    # everything else -> the most generalist Buffett-aligned perspective
    "general": "guy-spier",
}


def perspective_for_model(brain_model: str | None,
                          available: set[str] | None = None) -> str:
    """Pick the perspective-director slug matching a brain_model.

    `available` (if given) is the set of slugs that actually exist in the
    directors registry; the chosen slug is verified against it, else we fall back
    to a guaranteed-present generalist (warren-buffett is always a director)."""
    bm = (brain_model or "general").split("(")[0].strip().lower()
    slug = MODEL_TO_PERSPECTIVE.get(bm, MODEL_TO_PERSPECTIVE["general"])
    if available is not None and slug not in available:
        # graceful fall-back chain to something guaranteed in the registry
        for cand in ("guy-spier", "saurabh-mukherjea", "warren-buffett"):
            if cand in available:
                return cand
    return slug


# Deterministic fall-back chain for the model-matched (3rd) panel seat when the
# primary perspective folder is too THIN to screen (PW-30 MIN_DIRECTOR_NOTES gate,
# enforced in coln_director_panel.panel_members). Order: the model's primary
# perspective first, then the generalist chain, then EVERY other perspective folder
# alphabetically (a fully deterministic, registry-independent tail).
_PERSPECTIVE_FALLBACK_TAIL: tuple[str, ...] = ("guy-spier", "saurabh-mukherjea")


def perspective_candidates_for_model(
    brain_model: str | None,
    available: set[str] | None = None,
) -> list[str]:
    """Ordered, de-duplicated perspective-slug candidates for the 3rd panel seat.

    Returns the model's primary perspective slug FIRST, then a DETERMINISTIC
    fall-back chain (generalist voices, then all remaining MODEL_TO_PERSPECTIVE
    values alphabetically). The caller (coln_director_panel) walks this list and
    picks the first candidate that (a) exists in the registry AND (b) has
    >= MIN_DIRECTOR_NOTES markdown files under its path_prefix. If `available` is
    given, candidates absent from it are dropped up front. Mentor seats (Munger /
    Buffett) are NOT part of this list — they are fixed and never gated."""
    primary = perspective_for_model(brain_model, available=available)
    ordered: list[str] = [primary]
    for cand in _PERSPECTIVE_FALLBACK_TAIL:
        if cand not in ordered:
            ordered.append(cand)
    for cand in sorted(set(MODEL_TO_PERSPECTIVE.values())):
        if cand not in ordered:
            ordered.append(cand)
    if available is not None:
        ordered = [c for c in ordered if c in available]
    return ordered


# ---------------------------------------------------------------------------
# Self-test (offline; pure logic, no board file / network)
# ---------------------------------------------------------------------------
def _test() -> int:
    print("=" * 64)
    print("coln_board_align.py --test")
    print("=" * 64)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    # --- directive collapse ---
    check("D_execute -> EXIT", decision_directive({"tier": "D_execute"}) == EXIT)
    check("D_optional -> EXIT", decision_directive({"tier": "D_optional"}) == EXIT)
    check("D_hold -> KEEP", decision_directive({"tier": "D_hold"}) == KEEP)
    check("D_defer -> NEUTRAL", decision_directive({"tier": "D_defer"}) == NEUTRAL)
    check("D_split -> NEUTRAL", decision_directive({"tier": "D_split"}) == NEUTRAL)
    check("no row -> None", decision_directive(None) is None)
    # ballot fallback when tier missing
    check("ballot SELL_100 -> EXIT (no tier)",
          decision_directive({"final_ballot": "SELL_100"}) == EXIT)
    check("ballot HOLD -> KEEP (no tier)",
          decision_directive({"final_ballot": "HOLD"}) == KEEP)
    # action fallback when tier+ballot missing
    check("action SELL -> EXIT (action only)",
          decision_directive({"action": "SELL"}) == EXIT)

    # --- core word-vs-directive contradiction matrix ---
    # EXIT directive
    check("EXIT + BUY -> contradiction", word_vs_directive("BUY", EXIT)[0] is False)
    check("EXIT + SELL -> aligned", word_vs_directive("SELL", EXIT)[0] is True)
    check("EXIT + WATCH -> aligned", word_vs_directive("WATCH", EXIT)[0] is True)
    check("EXIT + HOLD -> aligned", word_vs_directive("HOLD", EXIT)[0] is True)
    check("EXIT + AVOID -> aligned", word_vs_directive("AVOID", EXIT)[0] is True)
    # KEEP directive
    check("KEEP + SELL -> contradiction", word_vs_directive("SELL", KEEP)[0] is False)
    check("KEEP + AVOID -> contradiction", word_vs_directive("AVOID", KEEP)[0] is False)
    check("KEEP + BUY -> aligned", word_vs_directive("BUY", KEEP)[0] is True)
    check("KEEP + HOLD -> aligned", word_vs_directive("HOLD", KEEP)[0] is True)
    check("KEEP + WATCH -> aligned", word_vs_directive("WATCH", KEEP)[0] is True)
    # NEUTRAL / None directive: never contradicts
    check("NEUTRAL + BUY -> aligned", word_vs_directive("BUY", NEUTRAL)[0] is True)
    check("NEUTRAL + SELL -> aligned", word_vs_directive("SELL", NEUTRAL)[0] is True)
    check("None directive + BUY -> aligned", word_vs_directive("BUY", None)[0] is True)

    # --- board_aligned() end to end on an injected board map ---
    bmap = {
        "MARICO": {"ticker": "MARICO", "tier": "D_execute", "final_ballot": "SELL_100",
                   "action": "SELL", "vote_counts": {"SELL_100": 40, "HOLD": 10}},
        "RVNL": {"ticker": "RVNL", "tier": "D_hold", "final_ballot": "HOLD",
                 "action": "HOLD", "vote_counts": {"HOLD": 40, "SELL_100": 12}},
        "AWL": {"ticker": "AWL", "tier": "D_execute", "final_ballot": "SELL_100",
                "action": "SELL"},
    }
    # MARICO board EXIT, col-N AVOID (its real word) -> aligned
    r = board_aligned("MARICO", "AVOID", bmap)
    check("MARICO (board EXIT) + AVOID -> aligned & has_decision",
          r["has_decision"] and r["aligned"] is True and r["directive"] == EXIT)
    check("MARICO board_basis names the tier", "D_execute" in r["board_basis"])
    # MARICO board EXIT, but if col-N were BUY -> contradiction
    check("MARICO (board EXIT) + BUY -> contradiction",
          board_aligned("MARICO", "BUY", bmap)["aligned"] is False)
    # RVNL board KEEP, col-N WATCH -> aligned
    check("RVNL (board KEEP) + WATCH -> aligned",
          board_aligned("RVNL", "WATCH", bmap)["aligned"] is True)
    # RVNL board KEEP, col-N AVOID -> contradiction
    check("RVNL (board KEEP) + AVOID -> contradiction",
          board_aligned("RVNL", "AVOID", bmap)["aligned"] is False)
    # AWL board EXIT, col-N WATCH -> aligned (its real word)
    check("AWL (board EXIT) + WATCH -> aligned",
          board_aligned("AWL", "WATCH", bmap)["aligned"] is True)
    # a ticker NOT in the board -> has_decision False, aligned None (panel needed)
    r2 = board_aligned("IGI", "WATCH", bmap)
    check("IGI (no board row) -> has_decision False, aligned None",
          r2["has_decision"] is False and r2["aligned"] is None)

    # --- perspective mapping ---
    check("consumer-brand -> saurabh-mukherjea",
          perspective_for_model("consumer-brand") == "saurabh-mukherjea")
    check("commodity-cyclical -> howard-marks",
          perspective_for_model("commodity-cyclical") == "howard-marks")
    check("platform -> soic", perspective_for_model("platform") == "soic")
    check("utility-psu -> vishal-khandelwal",
          perspective_for_model("utility-psu") == "vishal-khandelwal")
    check("unknown model -> general voice (guy-spier)",
          perspective_for_model("zzz-unknown") == "guy-spier")
    check("brain_model with suffix parsed",
          perspective_for_model("consumer-brand (fmcg)") == "saurabh-mukherjea")
    # availability fallback
    check("unavailable slug -> registry fallback",
          perspective_for_model("platform", available={"warren-buffett"}) == "warren-buffett")

    # --- perspective_candidates_for_model: ordered, deterministic, primary-first ---
    cands = perspective_candidates_for_model("platform")
    check("candidates: primary (soic) is first for platform", cands[0] == "soic")
    check("candidates: de-duplicated (no repeats)", len(cands) == len(set(cands)))
    check("candidates: include the generalist fall-backs",
          "guy-spier" in cands and "saurabh-mukherjea" in cands)
    check("candidates: deterministic across calls",
          perspective_candidates_for_model("platform") == cands)
    check("candidates: bank primary (sajal-kapoor) is first for bank",
          perspective_candidates_for_model("bank")[0] == "sajal-kapoor")
    # availability filter drops absent slugs but keeps order
    av = {"soic", "guy-spier"}
    filt = perspective_candidates_for_model("platform", available=av)
    check("candidates: availability filter keeps only present slugs, order intact",
          filt == ["soic", "guy-spier"])

    # --- load_board on a missing file -> empty (never throws) ---
    check("load_board(missing) -> {}", load_board("/nonexistent/board.json") == {})

    print("=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64)
    return 0 if ok else 1


if __name__ == "__main__":
    import sys
    if "--test" in sys.argv:
        raise SystemExit(_test())
    print(__doc__)
