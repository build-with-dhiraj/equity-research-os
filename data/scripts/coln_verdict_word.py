#!/usr/bin/env python3
"""Canonical home for the Column-N quick-read structured block.

This is the ONE place the col-N "Why" contract lives, shared by:
  * 77_synthesize_dashboard_why.py  (MAKER — writes the block into the dossier)
  * extract_dashboard_why.py        (renders the col-N cell from the block)
  * sync_dashboard_extras.js        (mirrors the render in JS)
  * 78_verify_dashboard_why.py      (CHECKER — RE-DERIVES the map independently;
                                     it does NOT import the maker's decision code,
                                     but it MAY use this shared deterministic helper
                                     the same way 72 uses v2_grade_schema — a shared
                                     *mechanical* contract, not a shared *judgment*).

The structured `## One-line thesis` block (canonical text home, brain-indexed,
within HEAD_LIMIT=4000):

    ## One-line thesis

    **Verdict:** HOLD (WATCH, conviction 4/5)
    **Best:** <one plain-English clause> [[principle-slug]]
    **Worst:** <one plain-English clause> [[principle-slug]]

The verdict WORD is DETERMINISTIC from frontmatter (verdict_v2 + status + MoS +
required MoS). Synthesis NEVER changes verdict_v2/conviction/iv — it only maps the
word and rephrases best/worst. See `verdict_word()`.

Pure standard library. No network, no vault, no LLM. Read-only helpers.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Verdict-word mapping (DETERMINISTIC — the only allowed transform of the verdict)
# ---------------------------------------------------------------------------

# The five v2 verdict tiers (mirrors dossier_fm.VALID_VERDICTS; redeclared so this
# module has no import dependency and can be reused by the independent checker).
VALID_VERDICTS_V2 = frozenset({"FOREVER", "COMPOUND", "WATCH", "AVOID", "TOO_HARD"})

# The five plain-English words col-N can show.
PLAIN_WORDS = frozenset({"BUY", "HOLD", "WATCH", "SELL", "AVOID"})

# A position is "owned" only for these exact status values. Everything else in the
# rich status vocabulary (watch, watchlist, researching, draft, graded, ...) is
# NOT owned. This precision matters: AVOID maps to SELL only when owned (you hold
# something the thesis now says to exit) else AVOID (never bought it); FOREVER/
# COMPOUND maps to BUY only when NOT owned and cheap enough, else HOLD.
OWNED_STATUSES = frozenset({"owned", "held"})

# Sentinel emitted by the maker when the brain returns no usable grounding
# principle for an angle. NEVER fabricate — surface this instead.
NEEDS_REVIEW = "NEEDS_REVIEW"


def is_owned(status: str | None) -> bool:
    return (status or "").strip().lower() in OWNED_STATUSES


def _to_float(v, default: float | None = None) -> float | None:
    if v is None or v == "":
        return default
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace(",", "").replace("₹", "").replace("−", "-").replace("%", "").strip()
    try:
        return float(s)
    except ValueError:
        return default


def verdict_word(
    verdict_v2: str | None,
    *,
    status: str | None = None,
    margin_of_safety_pct=None,
    required_mos_pct=None,
) -> str:
    """Map a v2 verdict tier to the plain col-N word. DETERMINISTIC.

    Rules (from the plan / spec):
      FOREVER, COMPOUND -> BUY  if (NOT owned AND MoS >= required MoS) else HOLD
      WATCH             -> WATCH
      AVOID             -> SELL if owned else AVOID
      TOO_HARD          -> WATCH
    Anything unrecognised (blank/None) -> WATCH (safest neutral; never invents BUY).
    """
    v = (verdict_v2 or "").upper().strip()
    owned = is_owned(status)
    if v in ("FOREVER", "COMPOUND"):
        mos = _to_float(margin_of_safety_pct)
        req = _to_float(required_mos_pct)
        cheap_enough = (mos is not None and req is not None and mos >= req)
        return "BUY" if (not owned and cheap_enough) else "HOLD"
    if v == "AVOID":
        return "SELL" if owned else "AVOID"
    if v in ("WATCH", "TOO_HARD"):
        return "WATCH"
    return "WATCH"


# ---------------------------------------------------------------------------
# Structured-block render + parse (the canonical `## One-line thesis` body)
# ---------------------------------------------------------------------------

_SLUG_RE = re.compile(r"\s*\[\[([^\]|]+)(?:\|[^\]]+)?\]\]")
# Matches the three labelled lines, capturing the clause AND any trailing wikilinks.
_VERDICT_LINE = re.compile(r"^\*\*Verdict:\*\*\s*(.+?)\s*$", re.MULTILINE)
_BEST_LINE = re.compile(r"^\*\*Best:\*\*\s*(.+?)\s*$", re.MULTILINE)
_WORST_LINE = re.compile(r"^\*\*Worst:\*\*\s*(.+?)\s*$", re.MULTILINE)
# Inside the Verdict line: "HOLD (WATCH, conviction 4/5)" -> word=HOLD, raw=WATCH, conv=4
_VERDICT_PARTS = re.compile(
    r"^([A-Z]+)\s*\(\s*([A-Z_]+)\s*(?:,\s*conviction\s*([0-9]+)\s*/\s*5)?\s*\)"
)


def has_structured_block(thesis_body: str) -> bool:
    """True if the thesis body carries the **Verdict:**/**Best:**/**Worst:** shape.

    Requires all three labels so a half-migrated note never trips the structured
    path (the extractor falls back to legacy if this is False)."""
    if not thesis_body:
        return False
    return bool(
        _VERDICT_LINE.search(thesis_body)
        and _BEST_LINE.search(thesis_body)
        and _WORST_LINE.search(thesis_body)
    )


def slugs_in(clause: str) -> list[str]:
    """Every [[slug]] (sans display alias) cited inside a clause, in order."""
    return [m.group(1).strip() for m in _SLUG_RE.finditer(clause or "")]


def strip_slugs(clause: str) -> str:
    """Drop trailing/inline [[slug]] cites; collapse leftover whitespace."""
    out = _SLUG_RE.sub("", clause or "")
    return re.sub(r"\s+", " ", out).strip()


def render_structured_block(
    *,
    verdict_v2: str,
    status: str | None,
    conviction: int | None,
    margin_of_safety_pct=None,
    required_mos_pct=None,
    best: str,
    worst: str,
    best_slugs: list[str] | None = None,
    worst_slugs: list[str] | None = None,
) -> str:
    """Render the canonical `## One-line thesis` BODY (the text after the heading).

    The verdict line shows the plain WORD plus the underlying verdict_v2 word +
    conviction in parens, e.g. `HOLD (WATCH, conviction 4/5)`. best/worst are the
    plain clauses; each gets its grounding [[slug]]s appended (deduped, only those
    not already inline in the clause)."""
    word = verdict_word(
        verdict_v2,
        status=status,
        margin_of_safety_pct=margin_of_safety_pct,
        required_mos_pct=required_mos_pct,
    )
    conv_txt = f", conviction {int(conviction)}/5" if conviction else ""
    vline = f"**Verdict:** {word} ({(verdict_v2 or '').upper()}{conv_txt})"

    def _with_slugs(clause: str, slugs: list[str] | None) -> str:
        clause = (clause or "").strip()
        if clause == NEEDS_REVIEW:
            return NEEDS_REVIEW
        already = set(slugs_in(clause))
        extra = [s for s in (slugs or []) if s and s not in already]
        tail = "".join(f" [[{s}]]" for s in dict.fromkeys(extra))
        return clause + tail

    bline = f"**Best:** {_with_slugs(best, best_slugs)}"
    wline = f"**Worst:** {_with_slugs(worst, worst_slugs)}"
    return f"{vline}\n{bline}\n{wline}"


def parse_structured_block(thesis_body: str) -> dict | None:
    """Parse a structured block back into its parts, or None if not structured.

    Returns {verdict_word, verdict_v2, conviction, best, worst,
             best_slugs, worst_slugs} — clauses are returned RAW (slugs intact);
    use strip_slugs() for display."""
    if not has_structured_block(thesis_body):
        return None
    vraw = _VERDICT_LINE.search(thesis_body).group(1).strip()
    best = _BEST_LINE.search(thesis_body).group(1).strip()
    worst = _WORST_LINE.search(thesis_body).group(1).strip()
    word = vraw.split()[0] if vraw else ""
    verdict_v2 = ""
    conviction = None
    mp = _VERDICT_PARTS.match(vraw)
    if mp:
        word = mp.group(1)
        verdict_v2 = mp.group(2)
        conviction = int(mp.group(3)) if mp.group(3) else None
    return {
        "verdict_word": word,
        "verdict_v2": verdict_v2,
        "conviction": conviction,
        "best": best,
        "worst": worst,
        "best_slugs": slugs_in(best),
        "worst_slugs": slugs_in(worst),
    }


# ---------------------------------------------------------------------------
# Col-N cell render (the string that lands in the dashboard cell)
# ---------------------------------------------------------------------------

PLAIN_FROM_WORD = {  # display polish: the cell shows Title-case verbs
    "BUY": "BUY", "HOLD": "HOLD", "WATCH": "WATCH", "SELL": "SELL", "AVOID": "AVOID",
}


def _word_safe_clamp(s: str, max_len: int) -> str:
    """Clamp to max_len WITHOUT cutting mid-word; add an ellipsis if truncated."""
    if len(s) <= max_len:
        return s
    cut = s[: max_len - 1]
    # back up to the last word boundary so we never end on a half word
    sp = cut.rfind(" ")
    if sp > int(max_len * 0.6):   # only honour the boundary if it isn't tiny
        cut = cut[:sp]
    return cut.rstrip(" ,;.·") + "…"


def render_col_n(
    verdict_word_or_block,
    best: str | None = None,
    worst: str | None = None,
    *,
    max_len: int = 320,
) -> str:
    """Render the col-N quick-read string.

    Two call shapes:
      render_col_n(parsed_block_dict)            # from parse_structured_block()
      render_col_n(word, best, worst)            # explicit parts

    Output: `VERDICT · ✅ best: <best> · ⚠️ worst: <worst>` — slugs stripped,
    word mapped to plain, word-safe clamped to max_len.
    """
    if isinstance(verdict_word_or_block, dict):
        blk = verdict_word_or_block
        word = blk.get("verdict_word") or ""
        best = blk.get("best") or ""
        worst = blk.get("worst") or ""
    else:
        word = verdict_word_or_block or ""

    word = PLAIN_FROM_WORD.get(str(word).upper(), str(word).upper())
    b = strip_slugs(best or "")
    w = strip_slugs(worst or "")
    parts = [word]
    if b:
        parts.append(f"✅ best: {b}")
    if w:
        parts.append(f"⚠️ worst: {w}")
    return _word_safe_clamp(" · ".join(parts), max_len)


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------
def _test() -> int:
    print("=" * 64)
    print("coln_verdict_word.py --test")
    print("=" * 64)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    # --- verdict_word map: every branch ---
    # FOREVER not-owned + cheap -> BUY
    check("FOREVER not-owned MoS>=req -> BUY",
          verdict_word("FOREVER", status="watch", margin_of_safety_pct=20, required_mos_pct=10) == "BUY")
    # FOREVER not-owned but NOT cheap -> HOLD
    check("FOREVER not-owned MoS<req -> HOLD",
          verdict_word("FOREVER", status="watch", margin_of_safety_pct=5, required_mos_pct=10) == "HOLD")
    # FOREVER owned -> HOLD (even if cheap)
    check("FOREVER owned -> HOLD",
          verdict_word("FOREVER", status="owned", margin_of_safety_pct=20, required_mos_pct=10) == "HOLD")
    # COMPOUND not-owned + cheap -> BUY
    check("COMPOUND not-owned cheap -> BUY",
          verdict_word("COMPOUND", status="researching", margin_of_safety_pct=30, required_mos_pct=25) == "BUY")
    # WATCH -> WATCH
    check("WATCH -> WATCH", verdict_word("WATCH", status="owned") == "WATCH")
    # AVOID owned -> SELL
    check("AVOID owned -> SELL", verdict_word("AVOID", status="owned") == "SELL")
    # AVOID not-owned -> AVOID
    check("AVOID not-owned -> AVOID", verdict_word("AVOID", status="watch") == "AVOID")
    # TOO_HARD -> WATCH
    check("TOO_HARD -> WATCH", verdict_word("TOO_HARD", status="watch") == "WATCH")
    # blank -> WATCH (never invents BUY)
    check("blank verdict -> WATCH (neutral)", verdict_word("", status="owned") == "WATCH")
    # the 5 real held names this phase proves:
    check("IGI WATCH/owned -> WATCH", verdict_word("WATCH", status="owned", margin_of_safety_pct=22.8, required_mos_pct=15) == "WATCH")
    check("ETERNAL AVOID/owned -> SELL", verdict_word("AVOID", status="owned") == "SELL")
    check("AWL WATCH/owned -> WATCH", verdict_word("WATCH", status="owned") == "WATCH")
    check("RVNL AVOID/watch -> AVOID", verdict_word("AVOID", status="watch") == "AVOID")
    check("MARICO AVOID/watch -> AVOID", verdict_word("AVOID", status="watch") == "AVOID")

    # is_owned precision
    check("is_owned('owned')", is_owned("owned"))
    check("is_owned('held')", is_owned("Held"))
    check("not is_owned('watch')", not is_owned("watch"))
    check("not is_owned('watchlist')", not is_owned("watchlist"))
    check("not is_owned(None)", not is_owned(None))

    # --- render -> parse round trip ---
    block = render_structured_block(
        verdict_v2="WATCH", status="owned", conviction=4,
        margin_of_safety_pct=22.8, required_mos_pct=15,
        best="wide trust-franchise moat, ~36% ROCE, net cash",
        worst="cyclical lab-grown diamond pricing pressure",
        best_slugs=["economic-moats", "return-on-capital"],
        worst_slugs=["cyclicality-risk"],
    )
    print("--- rendered block ---")
    print(block)
    parsed = parse_structured_block(block)
    check("round-trip: structured detected", has_structured_block(block))
    check("round-trip: verdict_word HOLD? no -> WATCH", parsed["verdict_word"] == "WATCH")
    check("round-trip: verdict_v2 WATCH", parsed["verdict_v2"] == "WATCH")
    check("round-trip: conviction 4", parsed["conviction"] == 4)
    check("round-trip: best slugs preserved",
          parsed["best_slugs"] == ["economic-moats", "return-on-capital"])
    check("round-trip: worst slug preserved", parsed["worst_slugs"] == ["cyclicality-risk"])

    # verdict line shows plain WORD + raw verdict_v2
    check("verdict line has plain word + (WATCH...)",
          "**Verdict:** WATCH (WATCH, conviction 4/5)" in block)

    # a FOREVER not-owned cheap renders BUY in the block word
    block2 = render_structured_block(
        verdict_v2="FOREVER", status="watch", conviction=5,
        margin_of_safety_pct=30, required_mos_pct=10,
        best="durable franchise", worst="rich price",
        best_slugs=["economic-moats"], worst_slugs=["margin-of-safety"])
    check("FOREVER not-owned cheap block word = BUY",
          "**Verdict:** BUY (FOREVER, conviction 5/5)" in block2)

    # --- col-N render ---
    cell = render_col_n(parsed)
    print("--- rendered col-N ---")
    print(cell)
    check("col-N starts with WATCH", cell.startswith("WATCH · "))
    check("col-N has ✅ best:", "✅ best: wide trust-franchise moat" in cell)
    check("col-N has ⚠️ worst:", "⚠️ worst: cyclical" in cell)
    check("col-N has NO [[slug]]", "[[" not in cell)
    check("col-N <= 320", len(cell) <= 320)

    # word-safe clamp: never cut mid-word
    long_best = "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa quebec romeo sierra tango uniform victor whiskey xray yankee zulu"
    long_cell = render_col_n("HOLD", long_best, "short worst", max_len=80)
    check("clamped cell <= 80", len(long_cell) <= 80)
    check("clamped cell ends with ellipsis", long_cell.endswith("…"))
    check("clamped cell not cut mid-word",
          all(tok in long_best.split() for tok in
              long_cell.replace("…", "").split("✅ best:")[-1].split())
          )

    # NEEDS_REVIEW passes through render untouched (never fabricated into prose)
    nr_block = render_structured_block(
        verdict_v2="AVOID", status="watch", conviction=2,
        best=NEEDS_REVIEW, worst="overpriced vs IV",
        best_slugs=[], worst_slugs=["margin-of-safety"])
    check("NEEDS_REVIEW best preserved in block", "**Best:** NEEDS_REVIEW" in nr_block)

    # un-migrated (legacy free prose) -> not structured -> None
    check("legacy prose not structured",
          not has_structured_block("IGI is a trust franchise where the brand is the asset."))
    check("parse legacy -> None",
          parse_structured_block("IGI is a trust franchise.") is None)

    print("=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64)
    return 0 if ok else 1


if __name__ == "__main__":
    import sys
    if "--test" in sys.argv:
        raise SystemExit(_test())
    print(__doc__)
