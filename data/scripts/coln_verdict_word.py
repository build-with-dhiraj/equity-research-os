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

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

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
# Optional fourth labelled line carrying the latest material-event 📰 segment:
#   **News:** 2026-05-26 — secures major defence order
# The date is "YYYY-MM-DD"; the clause follows an em-dash separator. News is
# OPTIONAL — a block without it is still a valid structured block (see
# has_structured_block, which requires only Verdict/Best/Worst).
_NEWS_LINE = re.compile(
    r"^\*\*News:\*\*\s*(\d{4}-\d{2}-\d{2})\s*[—–-]\s*(.+?)\s*$", re.MULTILINE)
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
    news: tuple[str, str] | None = None,
) -> str:
    """Render the canonical `## One-line thesis` BODY (the text after the heading).

    The verdict line shows the plain WORD plus the underlying verdict_v2 word +
    conviction in parens, e.g. `HOLD (WATCH, conviction 4/5)`. best/worst are the
    plain clauses; each gets its grounding [[slug]]s appended (deduped, only those
    not already inline in the clause).

    When `news` is a (date, clause) pair, a FOURTH labelled line is appended:
        **News:** <YYYY-MM-DD> — <clause>
    so the block round-trips through parse_structured_block. News is OPTIONAL: a
    block rendered without it is still a valid structured block."""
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
    lines = [vline, bline, wline]
    if news:
        ndate, nclause = news
        ndate = (ndate or "").strip()
        nclause = strip_slugs(nclause or "").strip()
        if ndate and nclause:
            # 📰 reportage is verdict-neutral; the clause is NOT prefixed with the
            # verdict word. Stored with an em-dash separator the parser expects.
            lines.append(f"**News:** {ndate} — {nclause}")
    return "\n".join(lines)


def parse_structured_block(thesis_body: str) -> dict | None:
    """Parse a structured block back into its parts, or None if not structured.

    Returns {verdict_word, verdict_v2, conviction, best, worst,
             best_slugs, worst_slugs, news_date, news_text} — clauses are returned
    RAW (slugs intact); use strip_slugs() for display. news_date/news_text are
    both None when the optional **News:** line is absent."""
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
    nm = _NEWS_LINE.search(thesis_body)
    news_date = nm.group(1).strip() if nm else None
    news_text = nm.group(2).strip() if nm else None
    return {
        "verdict_word": word,
        "verdict_v2": verdict_v2,
        "conviction": conviction,
        "best": best,
        "worst": worst,
        "best_slugs": slugs_in(best),
        "worst_slugs": slugs_in(worst),
        "news_date": news_date,
        "news_text": news_text,
    }


# ---------------------------------------------------------------------------
# Col-N cell render (the string that lands in the dashboard cell)
# ---------------------------------------------------------------------------

PLAIN_FROM_WORD = {  # display polish: the cell shows Title-case verbs
    "BUY": "BUY", "HOLD": "HOLD", "WATCH": "WATCH", "SELL": "SELL", "AVOID": "AVOID",
}


# ---------------------------------------------------------------------------
# Price-state chip (PW-25 part a) — the SEPARATE price-mechanics chip so a name
# reads e.g. "FOREVER · WAIT". This is already LIVE on the LOCKED dashboard as the
# col-I "Status (live)" FORMULA; this helper is the Python mirror of that exact
# formula so 81 and the PW-25 dry-run can re-derive what col-I shows WITHOUT
# touching the sheet. It keeps the verdict (col-D) and the price-state (col-I)
# as two DISTINCT chips — never merged. (ponytail: mirror the live col-I formula
# verbatim; do NOT invent a new price-state vocabulary.)
#
#   Live col-I formula (verbatim, from the 🎯 Action Dashboard):
#     =IF($D="AVOID","⛔ AVOID",
#        IF($D="FOREVER",
#           IF($G<=$E,"🟢 BUY ZONE → re-grill",
#              IF($G<=$E*1.1,"🟡 APPROACHING","🔒 HOLD / wait price")),
#           IF($G<=$E,"🟢 BUY ZONE → re-grill+verify",
#              IF($G<=$E*1.1,"🟡 APPROACHING","⏳ WAIT"))))
# where $D=verdict, $G=live price, $E=buy-below.
PRICE_STATE_AVOID = "⛔ AVOID"
PRICE_STATE_BUY_ZONE_FOREVER = "🟢 BUY ZONE → re-grill"
PRICE_STATE_BUY_ZONE = "🟢 BUY ZONE → re-grill+verify"
PRICE_STATE_APPROACHING = "🟡 APPROACHING"
PRICE_STATE_HOLD_FOREVER = "🔒 HOLD / wait price"
PRICE_STATE_WAIT = "⏳ WAIT"
PRICE_STATE_UNKNOWN = "—"  # no live price / no buy-below to compare (never fabricated)


def price_state_chip(verdict, live_price=None, buy_below=None) -> str:
    """Return the col-I price-state chip for (verdict, live_price, buy_below), replicating
    the LOCKED dashboard's col-I FORMULA EXACTLY. This is the SEPARATE price-mechanics chip
    (BUY ZONE / APPROACHING / WAIT / HOLD / AVOID) — verdict (col-D) stays its own chip, so a
    name reads e.g. "FOREVER · 🔒 HOLD / wait price" or "WATCH · ⏳ WAIT".

    AVOID short-circuits to "⛔ AVOID" (price is irrelevant to a name you won't buy). Otherwise
    the chip is a pure function of (live vs buy-below): in-zone (live<=buy) → BUY ZONE; within
    +10% → APPROACHING; else WAIT (or HOLD for FOREVER). When live price or buy-below is missing
    we return "—" (the formula can't be evaluated) rather than inventing a state.
    """
    v = (verdict or "").upper().strip()
    if v == "AVOID":
        return PRICE_STATE_AVOID
    g = _to_float(live_price)
    e = _to_float(buy_below)
    if g is None or e is None or e <= 0:
        return PRICE_STATE_UNKNOWN
    in_zone = g <= e
    approaching = g <= e * 1.1
    if v == "FOREVER":
        if in_zone:
            return PRICE_STATE_BUY_ZONE_FOREVER
        return PRICE_STATE_APPROACHING if approaching else PRICE_STATE_HOLD_FOREVER
    # WATCH / COMPOUND / TOO_HARD / anything else -> the non-FOREVER branch
    if in_zone:
        return PRICE_STATE_BUY_ZONE
    return PRICE_STATE_APPROACHING if approaching else PRICE_STATE_WAIT

# The 📰 news segment is appended LAST and reserved its own char budget so it can
# never eat the verdict word or the best/worst tail beyond its share. The full
# `📰 <YYYY-MM-DD>: <clause>` prefix (emoji + date + ": ") is always preserved; only
# the CLAUSE is clamped to fit the budget. ~80 leaves room for a meaningful clause
# while keeping the whole cell within max_len (default 320).
NEWS_BUDGET = 80
_NEWS_SEP = " · "          # separator between best/worst and the news segment


def _news_segment_str(news: tuple[str, str] | None) -> str:
    """Build the `📰 <date>: <clause>` segment, word-safe-clamping ONLY the clause to
    NEWS_BUDGET (the emoji + date + ': ' prefix is never cut). Returns "" if `news`
    is None/empty."""
    if not news:
        return ""
    date, clause = news
    date = (date or "").strip()
    clause = strip_slugs(clause or "").strip()
    if not date or not clause:
        return ""
    prefix = f"📰 {date}: "
    # the clause may use at most (NEWS_BUDGET - len(prefix)) chars; clamp word-safe.
    room = NEWS_BUDGET - len(prefix)
    if room < 1:                       # pathological; never cut the date prefix
        return prefix.rstrip()
    if len(clause) > room:
        clause = _word_safe_clamp(clause, room)
    return prefix + clause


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
    news: tuple[str, str] | None = None,
) -> str:
    """Render the col-N quick-read string.

    Two call shapes:
      render_col_n(parsed_block_dict)            # from parse_structured_block()
      render_col_n(word, best, worst)            # explicit parts

    Output (no news):    `VERDICT · ✅ best: <best> · ⚠️ worst: <worst>`
    Output (with news):  `VERDICT · ✅ best: <best> · ⚠️ worst: <worst> · 📰 <YYYY-MM-DD>: <clause>`

    Slugs stripped, word mapped to plain, total word-safe clamped to max_len.

    `news` is a (date, clause) pair. When the dict call-shape carries `news_date`
    and `news_text`, they are used unless an explicit `news=` overrides them — so
    `render_col_n(parsed_block)` renders the 📰 segment automatically.

    BUDGET (the invariant): the verdict WORD stays FIRST and is NEVER truncated;
    the 📰 segment gets up to NEWS_BUDGET chars (its date prefix is never cut, only
    the clause clamps); the verdict+best+worst portion is clamped FIRST to leave
    room, so appending the news keeps the TOTAL <= max_len. Truncation, when
    needed, eats the BEST/WORST tail — never the verdict word, never the news date.
    """
    if isinstance(verdict_word_or_block, dict):
        blk = verdict_word_or_block
        word = blk.get("verdict_word") or ""
        best = blk.get("best") or ""
        worst = blk.get("worst") or ""
        # dict-carried news (from parse_structured_block) unless explicitly overridden
        if news is None:
            nd, nt = blk.get("news_date"), blk.get("news_text")
            if nd and nt:
                news = (nd, nt)
    else:
        word = verdict_word_or_block or ""

    word = PLAIN_FROM_WORD.get(str(word).upper(), str(word).upper())
    b = strip_slugs(best or "")
    w = strip_slugs(worst or "")

    news_seg = _news_segment_str(news)

    # Assemble verdict + best + worst FIRST.
    parts = [word]
    if b:
        parts.append(f"✅ best: {b}")
    if w:
        parts.append(f"⚠️ worst: {w}")
    head = " · ".join(parts)

    if not news_seg:
        # No news -> behave EXACTLY as before (byte-identical regression path).
        return _word_safe_clamp(head, max_len)

    # Reserve room for the news segment + its separator, clamp the head to fit,
    # then append news LAST. The word is never cut (it's first in `head`, and the
    # budget always leaves more than the word's length given a sane max_len), and
    # the news date prefix is never cut (only the clause clamps inside the budget).
    reserved = len(news_seg) + len(_NEWS_SEP)
    head_budget = max_len - reserved
    if head_budget < len(word):
        # Degenerate (tiny max_len): protect the verdict word + full news segment,
        # drop best/worst entirely rather than ever cutting the word or the date.
        return f"{word}{_NEWS_SEP}{news_seg}"
    head = _word_safe_clamp(head, head_budget)
    return f"{head}{_NEWS_SEP}{news_seg}"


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

    # -----------------------------------------------------------------------
    # Phase 2 — news-aware col-N (the 📰 segment + char budget)
    # -----------------------------------------------------------------------
    # news ABSENT -> byte-identical to the old render (regression guard).
    old_render = render_col_n("WATCH", "wide moat, net cash", "cyclical pricing")
    new_render_no_news = render_col_n("WATCH", "wide moat, net cash", "cyclical pricing",
                                      news=None)
    check("news=None render byte-identical to old render",
          new_render_no_news == old_render)

    # news PRESENT -> col-N ends with `· 📰 <date>: ...`, verdict word still first.
    cell_news = render_col_n("WATCH", "wide moat, net cash", "cyclical pricing",
                             news=("2026-05-26", "secures major defence order"))
    check("news render starts with the verdict word", cell_news.startswith("WATCH · "))
    check("news render ends with · 📰 2026-05-26: ...",
          " · 📰 2026-05-26: " in cell_news and cell_news.rstrip().split("📰")[-1].startswith(" 2026-05-26:"))
    check("news render total <= 320", len(cell_news) <= 320)
    print("--- col-N WITH news ---")
    print(cell_news)

    # TRUNCATION PROTECTS THE INVARIANT: very long best+worst + a news pair.
    long_best2 = ("alpha bravo charlie delta echo foxtrot golf hotel india juliet "
                  "kilo lima mike november oscar papa quebec romeo sierra tango "
                  "uniform victor whiskey xray yankee zulu one two three four five")
    long_worst2 = ("siege artillery bombard catapult trebuchet ballista mangonel "
                   "onager scorpion springald culverin falconet mortar howitzer")
    trunc = render_col_n("AVOID", long_best2, long_worst2,
                         news=("2026-05-22", "secures $1.11 bn deal"))
    check("(a) truncated total <= 320", len(trunc) <= 320)
    check("(b) verdict word intact and first", trunc.startswith("AVOID · "))
    check("(c) full 📰 <date>: prefix survives (date not cut)",
          "📰 2026-05-22: " in trunc)
    check("(d) it's the best/worst that got clamped (… before the · 📰)",
          "…" in trunc.split("· 📰")[0] and trunc.split("· 📰")[0].rstrip().endswith("…"))
    print("--- col-N truncation invariant ---")
    print(trunc)

    # NO-CONTRADICTION INVARIANT: a glowing news clause does NOT change the verdict.
    contra = render_col_n("AVOID", "thin moat", "overpriced vs IV",
                          news=("2026-05-22", "secures $1.11 bn deal"))
    check("glowing news + AVOID still starts with AVOID", contra.startswith("AVOID · "))
    check("news clause present but verdict unchanged",
          "📰 2026-05-22: secures $1.11 bn deal" in contra)

    # news CLAUSE itself over-budget -> clause word-safe-clamped, date prefix kept.
    long_clause = ("secures a very large multi year framework supply agreement across "
                   "several divisions and geographies worth a substantial sum")
    clamp_news = render_col_n("WATCH", "moat", "risk",
                              news=("2026-06-10", long_clause))
    seg_only = clamp_news.split("· 📰")[-1]
    check("clamped news segment within NEWS_BUDGET (+ leading space)",
          len(seg_only.strip()) <= NEWS_BUDGET)
    check("clamped news still carries full date prefix", "📰 2026-06-10: " in clamp_news)

    # dict call-shape carries news via news_date/news_text.
    blk_news = render_structured_block(
        verdict_v2="WATCH", status="owned", conviction=4,
        margin_of_safety_pct=22.8, required_mos_pct=15,
        best="wide trust-franchise moat", worst="cyclical pricing pressure",
        best_slugs=["economic-moats"], worst_slugs=["cyclicality-risk"],
        news=("2026-05-26", "secures major defence order"))
    check("block has **News:** line",
          "**News:** 2026-05-26 — secures major defence order" in blk_news)
    parsed_news = parse_structured_block(blk_news)
    check("round-trip: news_date recovered", parsed_news["news_date"] == "2026-05-26")
    check("round-trip: news_text recovered",
          parsed_news["news_text"] == "secures major defence order")
    cell_from_dict = render_col_n(parsed_news)
    check("render_col_n(parsed dict) renders the 📰 segment",
          "📰 2026-05-26: secures major defence order" in cell_from_dict)

    # a block WITHOUT a News line still parses (news_date/text None) + is structured.
    blk_no_news = render_structured_block(
        verdict_v2="WATCH", status="owned", conviction=4,
        best="moat", worst="risk", best_slugs=["economic-moats"],
        worst_slugs=["cyclicality-risk"])
    check("block without News still has_structured_block",
          has_structured_block(blk_no_news))
    parsed_no_news = parse_structured_block(blk_no_news)
    check("no-News block: news_date None", parsed_no_news["news_date"] is None)
    check("no-News block: news_text None", parsed_no_news["news_text"] is None)
    check("**News:** absent from a no-news block", "**News:**" not in blk_no_news)
    check("render_col_n(no-news dict) renders NO 📰",
          "📰" not in render_col_n(parsed_no_news))

    # -----------------------------------------------------------------------
    # PW-25 — price-state chip (the SEPARATE col-I chip, "verdict · price-state")
    # Mirrors the live col-I formula exactly; the two-chip read must stay distinct.
    # -----------------------------------------------------------------------
    # AVOID short-circuits regardless of price.
    check("AVOID -> ⛔ AVOID (price irrelevant)",
          price_state_chip("AVOID", live_price=100, buy_below=200) == PRICE_STATE_AVOID)
    # WATCH branch: in-zone / approaching / wait
    check("WATCH in-zone (live<=buy) -> BUY ZONE (verify)",
          price_state_chip("WATCH", live_price=90, buy_below=100) == PRICE_STATE_BUY_ZONE)
    check("WATCH within +10% -> APPROACHING",
          price_state_chip("WATCH", live_price=105, buy_below=100) == PRICE_STATE_APPROACHING)
    check("WATCH above +10% -> WAIT",
          price_state_chip("WATCH", live_price=200, buy_below=100) == PRICE_STATE_WAIT)
    # FOREVER branch: distinct BUY ZONE / HOLD strings
    check("FOREVER in-zone -> BUY ZONE → re-grill (FOREVER variant)",
          price_state_chip("FOREVER", live_price=90, buy_below=100) == PRICE_STATE_BUY_ZONE_FOREVER)
    check("FOREVER above +10% -> HOLD / wait price (FOREVER variant)",
          price_state_chip("FOREVER", live_price=300, buy_below=100) == PRICE_STATE_HOLD_FOREVER)
    check("FOREVER within +10% -> APPROACHING",
          price_state_chip("FOREVER", live_price=108, buy_below=100) == PRICE_STATE_APPROACHING)
    # missing price / buy-below -> "—" (never fabricated), and AVOID still overrides.
    check("WATCH with no live price -> — (unknown, not fabricated)",
          price_state_chip("WATCH", live_price=None, buy_below=100) == PRICE_STATE_UNKNOWN)
    check("WATCH with no buy-below -> — (unknown)",
          price_state_chip("WATCH", live_price=100, buy_below=None) == PRICE_STATE_UNKNOWN)
    # the two-chip read a name shows: "<verdict> · <price-state>" — chips stay DISTINCT.
    two_chip = f"IGI: WATCH · {price_state_chip('WATCH', 373, 410)}"
    check("two-chip read keeps verdict + price-state distinct (IGI WATCH · BUY ZONE)",
          two_chip == "IGI: WATCH · 🟢 BUY ZONE → re-grill+verify")
    print("--- IGI two-chip read (verdict · price-state) ---")
    print(two_chip)

    print("=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64)
    return 0 if ok else 1


if __name__ == "__main__":
    import sys
    if "--test" in sys.argv:
        raise SystemExit(_test())
    print(__doc__)
