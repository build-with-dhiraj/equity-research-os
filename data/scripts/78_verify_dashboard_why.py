#!/usr/bin/env python3
"""78_verify_dashboard_why.py — CHECKER for the Column-N quick-read (mirrors 72).

MAKER != CHECKER. This script imports NONE of 77_synthesize_dashboard_why's
synthesis code (no prose extraction, no LLM call, no grounding logic). It
RE-DERIVES pass/fail independently by reading state directly:
  * the synthesis records (extracted/portfolio/why_synthesis/<T>.json),
  * the dossier frontmatter + `## One-line thesis` block (re-parsed here),
  * the binding brain (32_consult_brain --corpus binding) to RESOLVE each cited
    slug on disk (the same independent-consult pattern 72 uses),
  * the Recall canary artifact (data/manifests/recall-lancedb-after.json).

It reuses ONLY the repo's shared *mechanical* contracts — coln_verdict_word
(the deterministic verdict-word + render shape) and dossier_fm (frontmatter read)
— exactly as 72 reuses v2_grade_schema. Those are shared GATES, not shared
JUDGMENT; every decision below is recomputed here.

GATES (per synthesized ticker)
  1. Block shape — the dossier's `## One-line thesis` carries a parseable
     **Verdict:**/**Best:**/**Worst:** block, AND its parts agree with the
     emitted JSON (best/worst/slugs match).
  2. Best & Worst presence — each clause is non-empty OR explicitly NEEDS_REVIEW.
  3. Citation resolvability — each non-NEEDS_REVIEW clause carries >=1 vault slug
     that RESOLVES on disk via the binding brain (no fabricated cite). A clause
     whose every slug fails to resolve is a FAIL (the maker should have emitted
     NEEDS_REVIEW instead).
  4. Verdict consistency — the verdict WORD re-derived from the dossier frontmatter
     (verdict_v2 + status + MoS + required MoS) equals the word in the block and in
     the JSON. Synthesis must never have drifted the word from the live verdict_v2.
  5. Render budget — the rendered col-N string is <=320 chars and is not cut
     mid-word (no trailing partial token before an ellipsis).
  7. Board alignment — ADVISORY SIGNAL, NEVER A PUBLICATION VETO (user directive
     2026-06-26). The binding Munger/Buffett CIO (vault) verdict is PRIMARY; the
     56-director board panel is ADVISORY. The checker still RE-DERIVES alignment
     independently (re-loads democratic_decisions.json + re-runs
     coln_board_align.word_vs_directive on the Gate-4 word; it does NOT trust the
     maker's emitted board_aligned) and RECORDS any contradiction (board EXIT + BUY,
     or board KEEP + SELL/AVOID) into the report's board_contradictions map — so the
     contradiction remains a surfaced adjudication item for the user. But a board
     contradiction does NOT append to `fails`: it cannot block verification or col-N
     publication. col-N is published for EVERY row, including AVOID / board-misaligned
     names, showing the binding-CIO verdict; board-contradictions are recorded for
     human adjudication (here + in 81's contradiction report), not blocked.
  8. News consistency — the 📰 segment is REPORTAGE re-derived from the SAME source
     of truth the maker read: the event index (data/state/event_index.sqlite). The
     checker does NOT trust the maker's news_event; it re-reads the latest material
     event for the ticker (coln_news_segment.latest_material_event) and recomputes
     everything:
       (a) NO FABRICATED NEWS — if the JSON records a news_event (or the block/render
           carries a 📰 segment), a REAL material row must exist whose event_date ==
           the 📰 date AND whose re-computed event_id ("TICKER|date|dedup_key") equals
           the recorded event_id. A null news_event with a 📰 in the render (or vice-
           versa) is an internal-inconsistency FAIL. The 📰 date in render == block ==
           news_event.date, or FAIL. The whole 📰 segment is reconstructed from the
           index + the parsed block and must be BYTE-IDENTICAL to the maker's stored
           rendered_col_n. When news_event.polished is False the clause MUST equal the
           deterministic event_to_clause(row); when True only the grounding rule is
           enforced (no digit absent from the source headline, verdict-neutral).
       (b) VERDICT WORD UNCHANGED + FIRST — the render STARTS WITH the Gate-4 word
           (word_re); a 📰 segment must never appear before the verdict word.
       (c) TOTAL RENDER <= 320 with the 📰 segment (re-affirms Gate 5's clamp survives
           the news budget).
     DEGRADE-SAFE: if the event index is unreadable, a name with news_event=null is
     clean (nothing to check); a name WITH a recorded news_event becomes a SOFT FAIL
     (hold, do not publish — mirrors the 'citations unverifiable' pattern). Never raises.

GATE (global)
  6. Recall canary — if a reindex artifact exists, recall_at_k >= 0.95; else
     NOT-EXERCISED (no reindex this run = no Recall risk; never fabricate a number).
     Dry-run synthesis does not reindex, so this is normally NOT-EXERCISED.

STOP CONDITION (boolean; exit 0/1)
  Every synthesized ticker passes gates 1-5 AND Recall != FAIL. An empty synthesis
  set is SUCCESS (nothing to verify != bug).

CLI
  python 78_verify_dashboard_why.py                 # verify the real synthesis dir
  python 78_verify_dashboard_why.py --ticker IGI    # one name
  python 78_verify_dashboard_why.py --syn-dir DIR   # alternate synthesis dir
  python 78_verify_dashboard_why.py --skip-citation # gates 1,2,4,5 + recall only
  python 78_verify_dashboard_why.py --test          # offline self-test

STANDARD LIBRARY + coln_verdict_word + dossier_fm (mechanical) only; the brain
consult is shelled out (independent process), exactly like 72.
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
import json
import re
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SYN_DIR = REPO_ROOT / "extracted" / "portfolio" / "why_synthesis"
RECALL_ARTIFACT = MANIFESTS_DIR / "recall-lancedb-after.json"
VAULT = REPO_ROOT / "vault"

COL_N_MAX = 320             # independent constant; mirrors the extractor clamp
RECALL_FLOOR = 0.95         # independent constant; mirrors the skill's hard floor

sys.path.insert(0, str(SCRIPT_DIR))
import coln_verdict_word as cvw     # shared MECHANICAL contract (like 72's v2_grade_schema)
import coln_board_align as cba      # shared MECHANICAL board contract (re-derived here)
import coln_news_segment as cns     # shared MECHANICAL news contract (event-index re-derivation)
import dossier_fm                   # frontmatter read only


# ---------------------------------------------------------------------------
# Independent dossier read (NOT imported from 77)
# ---------------------------------------------------------------------------
def _thesis_body(text: str) -> str:
    m = re.search(r"## One-line thesis(?:[^\n]*)?\s*\n+([\s\S]*?)(?=\n## |\Z)", text)
    return m.group(1).strip() if m else ""


def _load_syn(syn_dir: Path, only: str | None) -> list[dict]:
    out = []
    for fp in sorted(syn_dir.glob("*.json")):
        if fp.name.startswith("_"):
            continue
        try:
            rec = json.loads(fp.read_text())
        except json.JSONDecodeError:
            continue
        if only and rec.get("ticker", "").upper() != only.upper():
            continue
        out.append(rec)
    return out


# ---------------------------------------------------------------------------
# Independent board-consensus load (NOT imported from 77; re-read from disk)
# ---------------------------------------------------------------------------
_board_cache: dict[str, dict] | None = None


def _board_map(board: dict[str, dict] | None = None) -> dict[str, dict]:
    """The democratic-board consensus, RE-LOADED here (independent of the maker).

    Injectable for the self-test; cached in production. Empty dict if the file is
    absent (then voted-name checks become no-ops and every name relies on the
    maker's recorded panel alignment — the checker never fabricates a consensus)."""
    global _board_cache
    if board is not None:
        return board
    if _board_cache is None:
        _board_cache = cba.load_board()
    return _board_cache


# ---------------------------------------------------------------------------
# Independent slug resolver via the binding brain (mirrors 72._brain_slugs)
# ---------------------------------------------------------------------------
_slug_cache: dict[tuple[str, str], set[str] | None] = {}


def _resolvable_slugs(company: str, model: str) -> set[str] | None:
    """The binding-brain slug set for a ticker, RE-DERIVED here (independent of 77).

    A slug that the binding brain returns is, by construction of 32_consult_brain,
    one whose note resolves on disk (it builds principles only for paths that
    resolve). Returns None on failure (offline/thin) -> caller flags 'cannot verify'.
    Consulted across BOTH angles (conviction + inversion) so a worst-side slug is
    resolvable too. Cached per (company, model)."""
    key = (company, model)
    if key in _slug_cache:
        return _slug_cache[key]
    found: set[str] = set()
    any_ok = False
    for step in ("conviction", "inversion"):
        out = REPO_ROOT / "data" / "state" / f"_verify78_{re.sub(r'[^A-Za-z0-9]', '', company)[:24]}_{step}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, str(SCRIPT_DIR / "32_consult_brain.py"),
               "--company", company or "x", "--model", model or "general",
               "--step", step, "--corpus", "binding-desk", "--json-out", str(out)]
        try:
            subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True,
                           timeout=180, check=True)
            data = json.loads(out.read_text())
            for p in data.get("principles", []):
                if p.get("slug"):
                    found.add(p["slug"])
            any_ok = True
        except Exception:
            pass
        finally:
            try:
                out.unlink()
            except OSError:
                pass
    result = found if any_ok else None
    _slug_cache[key] = result
    return result


def _slug_resolves_on_disk(slug: str) -> bool:
    """Belt-and-suspenders: a slug that names a real vault note file resolves.

    Used to ACCEPT a cite the brain consult did not surface (e.g. retrieval drift)
    as long as the principle note genuinely exists in the vault — never to accept a
    cite that resolves NOWHERE."""
    s = slug.strip("[]").split("|")[0].strip()
    if not s:
        return False
    hits = list(VAULT.rglob(f"{s}.md"))
    return len(hits) > 0


# ---------------------------------------------------------------------------
# Gate 6: Recall canary (mirrors 72.gate_recall)
# ---------------------------------------------------------------------------
def gate_recall(artifact: Path = RECALL_ARTIFACT) -> tuple[str, str]:
    if not artifact.exists():
        return "NOT-EXERCISED", "no reindex artifact this run (no Recall risk)"
    try:
        data = json.loads(artifact.read_text())
        recall = float(data.get("recall_at_k"))
    except (json.JSONDecodeError, OSError, TypeError, ValueError) as exc:
        return "FAIL", f"recall artifact unreadable: {exc}"
    if recall < RECALL_FLOOR:
        return "FAIL", f"recall_at_k={recall:.3f} < floor {RECALL_FLOOR} -> signal auto-revert"
    return "PASS", f"recall_at_k={recall:.3f} >= floor {RECALL_FLOOR}"


# ---------------------------------------------------------------------------
# Gate 8: news consistency — independent re-derivation from the event index
# ---------------------------------------------------------------------------
# The 📰 prefix the renderer emits: "📰 <YYYY-MM-DD>: <clause>". We re-find the date
# in the maker's rendered_col_n to confirm render-date == block-date == json-date.
_RENDER_NEWS_RE = re.compile(r"📰\s*(\d{4}-\d{2}-\d{2})\s*:\s*(.*)$")


def _render_news_date(rendered: str) -> str | None:
    """The 📰 date in a rendered col-N string, or None if it has no 📰 segment.

    Independent of the maker's recorded fields — read straight off the render text
    so a fabricated/absent segment is caught by re-parsing what actually shipped."""
    if not rendered or "📰" not in rendered:
        return None
    m = _RENDER_NEWS_RE.search(rendered)
    return m.group(1) if m else None


def _re_derive_event(ticker: str, *, event_db):
    """Re-read the latest material event for `ticker` straight from the event index.

    Returns (row, status):
      * (row, "ok")        — a material row exists (row is an sqlite3.Row / dict).
      * (None, "none")     — index readable but no material event on record.
      * (None, "unreadable") — index missing/unreadable (degrade-safe signal).
    NEVER raises — any sqlite/IO error degrades to "unreadable" so a name with no
    news is unaffected and a name WITH news becomes a soft hold (not a crash)."""
    db = event_db if event_db is not None else cns.DB_FILE
    try:
        if not Path(db).exists():
            return None, "unreadable"
        # _connect_ro returns None when the DB/table can't be opened (degrade signal)
        con = cns._connect_ro(Path(db))
        if con is None:
            return None, "unreadable"
        con.close()
    except Exception:  # noqa: BLE001 — never let the checker crash on a bad index
        return None, "unreadable"
    try:
        row = cns.latest_material_event(ticker, db_path=Path(db))
    except Exception:  # noqa: BLE001
        return None, "unreadable"
    return (row, "ok") if row is not None else (None, "none")


def _expected_event_id(ticker: str, row) -> str:
    """Re-compute the canonical event_id the maker should have recorded, from the
    re-derived row: "TICKER|event_date|dedup_key" (dedup_key falls back to headline,
    exactly as coln_news_segment.news_segment builds it)."""
    event_date = (cns._row_get(row, "event_date", "") or "").strip()
    return f"{ticker.upper()}|{event_date}|{cns._dedup_key(row)}"


def _polished_clause_grounded(clause: str, headline: str) -> bool:
    """A polished clause is acceptable ONLY if it (a) introduces no digit absent from
    the source headline and (b) is verdict-NEUTRAL — the SAME two rules the producer
    enforces (coln_news_segment._digits / _VERDICT_WORDS_RE). Re-checked here so a
    polished clause can never smuggle a foreign number or a recommendation past the
    checker."""
    c = (clause or "").strip()
    if not c:
        return False
    if not cns._digits(c).issubset(cns._digits(headline or "")):
        return False
    if cns._VERDICT_WORDS_RE.search(c):
        return False
    return True


def gate_news(rec: dict, parsed: dict, word_re: str, *, event_db) -> list[str]:
    """Gate 8 — return failure strings for the news 📰 segment ([] = clean).

    Re-derives EVERYTHING from the event index (the same source of truth the maker
    read) — it does not trust rec['news_event']. `parsed` is the independently
    re-parsed dossier block; `word_re` is Gate 4's re-derived verdict word; `event_db`
    is the index path (injectable for the self-test). Never raises."""
    tk = rec.get("ticker", "?")
    G = f"{tk}: Gate 8"
    fails: list[str] = []

    ne = rec.get("news_event")
    rendered = rec.get("rendered_col_n", "") or ""
    render_date = _render_news_date(rendered)
    block_date = parsed.get("news_date")
    block_text = parsed.get("news_text")

    # --- (a.0) internal consistency BEFORE touching the index --------------------
    # The render's 📰 presence and the JSON's news_event presence must agree. This is
    # a maker-internal check (no index needed) and is the inconsistency FAIL the spec
    # calls out (render HAS 📰 while news_event is null, or vice-versa).
    if (ne is None) != (render_date is None):
        if ne is None:
            fails.append(f"{G}: render carries a 📰 segment but news_event is null "
                         f"(internal inconsistency)")
        else:
            fails.append(f"{G}: news_event recorded but render has NO 📰 segment "
                         f"(internal inconsistency)")
    # block 📰 line must agree with the render 📰 (both maker-emitted, no index needed)
    if (block_date is None) != (render_date is None):
        fails.append(f"{G}: dossier block 📰 presence != render 📰 presence "
                     f"(block_date={block_date!r}, render_date={render_date!r})")

    # No news anywhere -> nothing to verify (a name with no material event is fine).
    if ne is None and render_date is None and block_date is None:
        return fails

    # (b) VERDICT WORD UNCHANGED AND STILL FIRST — the 📰 segment must not displace it.
    # Re-affirm with the render we actually have (Gate 4 already checks block/JSON word).
    plain = cvw.PLAIN_FROM_WORD.get((word_re or "").upper(), (word_re or "").upper())
    if rendered:
        if not rendered.startswith(plain):
            fails.append(f"{G}: render does not START WITH the verdict word "
                         f"{plain!r} (verdict not first)")
        elif render_date is not None:
            # the verdict word must come BEFORE the 📰 segment in the render
            if rendered.find("📰") <= rendered.find(plain):
                fails.append(f"{G}: 📰 segment appears before the verdict word "
                             f"{plain!r} (verdict displaced)")

    # (c) TOTAL RENDER <= 320 WITH its 📰 segment (re-affirm the budget explicitly).
    if rendered and len(rendered) > COL_N_MAX:
        fails.append(f"{G}: rendered col-N {len(rendered)} > {COL_N_MAX} with news segment")

    # --- date agreement across the three surfaces (where each is present) --------
    json_date = (ne or {}).get("date") if ne else None
    present_dates = {("render", render_date), ("block", block_date), ("json", json_date)}
    present_dates = {(k, v) for (k, v) in present_dates if v is not None}
    distinct = {v for (_, v) in present_dates}
    if len(distinct) > 1:
        fails.append(f"{G}: 📰 date mismatch across surfaces "
                     f"{sorted(present_dates)} (render==block==news_event.date required)")

    # The date we hold the index to: prefer the render's (what actually shipped),
    # then the block's, then the JSON's. (If they disagree we've already FAILed above.)
    claimed_date = render_date or block_date or json_date

    # --- (a) NO FABRICATED NEWS — re-derive the real event from the index --------
    row, status = _re_derive_event(tk, event_db=event_db)

    if status == "unreadable":
        # DEGRADE-SAFE: a name WITH recorded news but an unreadable index is a SOFT
        # FAIL (hold, do not publish) — mirrors Gate 3's 'citations unverifiable'.
        # (A name with no news at all already returned above, so reaching here means
        # there IS a claimed 📰 segment.)
        fails.append(f"{G}: news recorded ({claimed_date}) but event index "
                     f"unreadable — cannot verify, hold do not publish")
        return fails

    if status == "none":
        # The index is readable and has NO material event for this ticker, yet the
        # maker shipped a 📰 segment -> fabricated news.
        fails.append(f"{G}: 📰 segment claims {claimed_date} but the event index has "
                     f"NO material event for {tk} (fabricated news)")
        return fails

    # A real material row exists. Confirm date + identity + byte-identical re-render.
    row_date = (cns._row_get(row, "event_date", "") or "").strip()
    if claimed_date and row_date != claimed_date:
        fails.append(f"{G}: 📰 date {claimed_date} != latest material event "
                     f"date {row_date} in the index (date mismatch)")

    # event_id identity: re-compute from the re-derived row and compare to the maker's.
    if ne is not None:
        expect_id = _expected_event_id(tk, row)
        got_id = ne.get("event_id")
        if got_id != expect_id:
            fails.append(f"{G}: recorded event_id {got_id!r} != re-computed "
                         f"{expect_id!r} (news_event does not match the indexed event)")

    # STRONGEST no-fabrication check: reconstruct the whole 📰 segment from the index +
    # the parsed block and require the maker's stored render to be byte-identical.
    headline = (cns._row_get(row, "headline", "") or "").strip()
    polished = bool((ne or {}).get("polished")) if ne else False
    if not polished:
        # deterministic path: the clause MUST equal event_to_clause(row) exactly, so
        # the independent re-render reproduces the maker's render byte-for-byte.
        det_clause = cns.event_to_clause(row)
        if det_clause and row_date:
            re_block = dict(parsed)
            re_block["news_date"] = row_date
            re_block["news_text"] = det_clause
            re_render = cvw.render_col_n(re_block)
            if rendered and rendered != re_render:
                fails.append(f"{G}: stored col-N != independent re-render from the "
                             f"event index (deterministic clause; fabrication/clause "
                             f"drift)")
        # also pin the block/JSON clause to the deterministic one (no polish claimed)
        if block_text is not None and det_clause and \
                cvw.strip_slugs(block_text) != det_clause:
            fails.append(f"{G}: dossier block clause {block_text!r} != deterministic "
                         f"event_to_clause {det_clause!r} (polished=False)")
        if ne is not None and det_clause and \
                cvw.strip_slugs(ne.get("text") or "") != det_clause:
            fails.append(f"{G}: news_event.text {ne.get('text')!r} != deterministic "
                         f"event_to_clause {det_clause!r} (polished=False)")
    else:
        # polished path: the clause may differ from the deterministic one, but it must
        # be GROUNDED — introduce no digit absent from the source headline, and be
        # verdict-neutral. Check whatever clause shipped (render/block/json).
        clause = block_text or (ne.get("text") if ne else None) or ""
        if clause and not _polished_clause_grounded(cvw.strip_slugs(clause), headline):
            fails.append(f"{G}: polished 📰 clause {clause!r} is not grounded in the "
                         f"source headline (foreign digit or non-neutral)")

    return fails


# ---------------------------------------------------------------------------
# Per-ticker verification
# ---------------------------------------------------------------------------
def _has_midword_cut(s: str) -> bool:
    """Heuristic: a render is mid-word-cut if it ends in an alnum run with no
    terminating ellipsis/punctuation AND exactly hits the cap (the old 120-cut bug).
    A properly clamped string ends with '…' or natural punctuation/letter under cap."""
    if len(s) > COL_N_MAX:
        return True
    # if it ends right at the cap with no ellipsis, that's the truncation signature
    if len(s) == COL_N_MAX and not s.endswith("…"):
        return True
    return False


def verify_one(rec: dict, *, skip_citation: bool,
               dossiers: dict | None = None,
               resolver=None,
               board: dict[str, dict] | None = None,
               event_db=None) -> list[str]:
    """Return a list of failure strings for one synthesized ticker ([] = pass).

    `event_db` is the event-index path Gate 8 re-derives news from; it defaults to
    coln_news_segment.DB_FILE and is injectable for the offline self-test (same
    threading pattern as `board=` and `resolver=`)."""
    fails: list[str] = []
    tk = rec.get("ticker", "?")

    alld = dossiers if dossiers is not None else dossier_fm.load_all_dossiers()
    if tk not in alld:
        return [f"{tk}: no dossier found for synthesized ticker"]
    fp, fm, text = alld[tk]

    # Gate 1: block shape + agreement with JSON
    body = _thesis_body(text)
    parsed = cvw.parse_structured_block("## One-line thesis\n\n" + body)
    if parsed is None:
        fails.append(f"{tk}: dossier '## One-line thesis' is not a structured "
                     f"**Verdict:**/**Best:**/**Worst:** block")
        return fails       # nothing else is checkable without the block
    j_best = (rec.get("best") or "").strip()
    j_worst = (rec.get("worst") or "").strip()
    if cvw.strip_slugs(parsed["best"]) != cvw.strip_slugs(j_best):
        fails.append(f"{tk}: block BEST disagrees with synthesis JSON")
    if cvw.strip_slugs(parsed["worst"]) != cvw.strip_slugs(j_worst):
        fails.append(f"{tk}: block WORST disagrees with synthesis JSON")

    # Gate 2: presence (non-empty OR NEEDS_REVIEW)
    for ang, clause in (("best", j_best), ("worst", j_worst)):
        if not clause:
            fails.append(f"{tk}: {ang} clause empty (must be a clause or NEEDS_REVIEW)")

    # Gate 4: verdict consistency — re-derive from frontmatter, compare both ways
    conv = dossier_fm.get_conviction(fm)
    req = fm.get("required_mos_pct") or dossier_fm.required_mos(conv)
    word_re = cvw.verdict_word(
        (fm.get("verdict_v2") or fm.get("verdict") or "").upper(),
        status=fm.get("status"),
        margin_of_safety_pct=dossier_fm.get_mos(fm),
        required_mos_pct=req)
    if rec.get("verdict_word") != word_re:
        fails.append(f"{tk}: JSON verdict_word={rec.get('verdict_word')} != "
                     f"re-derived {word_re} (verdict drift)")
    if parsed["verdict_word"] != word_re:
        fails.append(f"{tk}: block verdict word={parsed['verdict_word']} != "
                     f"re-derived {word_re}")
    # verdict_v2 in the block must equal the live frontmatter verdict_v2 (no re-grade)
    live_v2 = (fm.get("verdict_v2") or fm.get("verdict") or "").upper()
    if parsed["verdict_v2"] and parsed["verdict_v2"] != live_v2:
        fails.append(f"{tk}: block verdict_v2={parsed['verdict_v2']} != frontmatter {live_v2}")

    # Gate 5: render budget
    rendered = rec.get("rendered_col_n", "")
    # independently re-render too, and confirm the maker's stored render matches
    re_rendered = cvw.render_col_n(parsed)
    if rendered and rendered != re_rendered:
        fails.append(f"{tk}: stored col-N != independent re-render")
    target = rendered or re_rendered
    if len(target) > COL_N_MAX:
        fails.append(f"{tk}: col-N {len(target)} > {COL_N_MAX} chars")
    if _has_midword_cut(target):
        fails.append(f"{tk}: col-N appears cut mid-word (no clean clamp)")

    # Gate 8: news consistency — RE-DERIVED independently from the event index.
    # The checker re-reads the latest material event for the ticker and recomputes
    # the 📰 date / event_id / whole segment, then compares to the maker's render +
    # news_event (no-fabrication), re-affirms the verdict word is first and the
    # render <=320 with the segment. Degrade-safe; never raises.
    fails += gate_news(rec, parsed, word_re, event_db=event_db)

    # Gate 7: board alignment — ADVISORY SIGNAL, NEVER A PUBLICATION VETO.
    # The binding Munger/Buffett CIO (vault) verdict is PRIMARY; the 56-director
    # board panel is ADVISORY. A board contradiction is COMPUTED + RECORDED here so
    # it remains a surfaced adjudication item for the user (see evaluate()'s
    # board_contradictions + 81's contradiction report) — but it does NOT append to
    # `fails`, so it cannot block verification or col-N publication. (User directive
    # 2026-06-26: analyse AVOID / board-misaligned names exactly like any other stock.)
    # The checker still RE-DERIVES alignment independently (it does not trust the
    # maker's emitted board_aligned), exactly as Gate 4 re-derives the verdict word —
    # the result is recorded, not enforced.
    bmap = _board_map(board)
    bres = cba.board_aligned(tk, word_re, bmap)
    rec["_board_aligned_re"] = bres["aligned"]      # re-derived alignment (None if unvoted)
    rec["_board_basis_re"] = bres["board_basis"]
    # NOTE: no fails.append here. Voted-name contradictions, maker board-gate drift,
    # and unvoted-panel contradictions are all RECORDED (above + in evaluate()),
    # never blocking — the board never vetoes col-N.

    # Gate 3: citation resolvability (skipped offline)
    if not skip_citation:
        company = fm.get("company") or tk
        model = dossier_fm.normalize_brain_model(fm, text)
        resolve = resolver or _resolvable_slugs
        allowed = resolve(company, model)
        for ang, clause, slugs in (
                ("best", j_best, rec.get("best_slugs") or []),
                ("worst", j_worst, rec.get("worst_slugs") or [])):
            if clause == cvw.NEEDS_REVIEW:
                # legitimately ungrounded — must carry NO slug (consistency)
                if slugs:
                    fails.append(f"{tk}: {ang}=NEEDS_REVIEW but carries slugs {slugs}")
                continue
            if not slugs:
                fails.append(f"{tk}: {ang} clause has NO citation slug (must ground or NEEDS_REVIEW)")
                continue
            # also assert the block carries the same slugs as the JSON
            block_slugs = parsed[f"{ang}_slugs"]
            if set(block_slugs) != set(slugs):
                fails.append(f"{tk}: {ang} block slugs {block_slugs} != JSON {slugs}")
            if allowed is None:
                fails.append(f"{tk}: {ang} citations unverifiable (brain consult "
                             f"unavailable) — hold, do not publish")
                continue
            resolvable = [s for s in slugs if s in allowed or _slug_resolves_on_disk(s)]
            if not resolvable:
                fails.append(f"{tk}: {ang} cites only UNRESOLVABLE slugs {slugs} "
                             f"(should be NEEDS_REVIEW, never fabricated)")
    return fails


def evaluate(syn_dir: Path, *, only: str | None, skip_citation: bool,
             dossiers: dict | None = None, resolver=None,
             records: list[dict] | None = None,
             board: dict[str, dict] | None = None,
             event_db=None) -> dict:
    recs = records if records is not None else _load_syn(syn_dir, only)
    per_ticker: dict[str, list[str]] = {}
    for rec in recs:
        per_ticker[rec.get("ticker", "?")] = verify_one(
            rec, skip_citation=skip_citation, dossiers=dossiers, resolver=resolver,
            board=board, event_db=event_db)
    recall_status, recall_detail = gate_recall()
    all_fails = [f for fl in per_ticker.values() for f in fl]
    stop_done = (not all_fails) and recall_status != "FAIL"
    return {
        "n": len(recs),
        "per_ticker": per_ticker,
        "fails": all_fails,
        "recall_status": recall_status,
        "recall_detail": recall_detail,
        "needs_review": {r["ticker"]: r.get("needs_review", [])
                         for r in recs if r.get("needs_review")},
        # Board contradictions are RECORDED for human adjudication (advisory), never
        # blocking. We surface BOTH the maker's emitted contradiction AND the checker's
        # INDEPENDENTLY re-derived one (_board_aligned_re, set in verify_one) so a
        # contradiction is captured even though it no longer gates publication.
        "board_contradictions": {
            r["ticker"]: (r.get("_board_basis_re") or r.get("board_basis"))
            for r in recs
            if (r.get("_board_aligned_re") is False) or (r.get("board_aligned") is False)},
        "stop_done": stop_done,
    }


def print_report(rep: dict) -> None:
    print("=" * 72)
    print("78_verify_dashboard_why — CHECKER")
    print("=" * 72)
    print(f"synthesized records: {rep['n']}")
    for tk, fl in sorted(rep["per_ticker"].items()):
        print(f"  [{'PASS' if not fl else 'FAIL'}] {tk}"
              + (f"  ({len(fl)} issue(s))" if fl else ""))
        for f in fl:
            print(f"        - {f}")
    rs = rep["recall_status"]
    tag = "PASS" if rs in ("PASS", "NOT-EXERCISED") else "FAIL"
    print(f"  [{tag}] Recall canary: {rs} — {rep['recall_detail']}")
    if rep["needs_review"]:
        print("-" * 72)
        print("NEEDS_REVIEW (ungrounded/contradicting clauses — expected, gated, not a bug):")
        for tk, angs in rep["needs_review"].items():
            print(f"        - {tk}: {angs}")
    if rep.get("board_contradictions"):
        print("-" * 72)
        print("BOARD CONTRADICTIONS (verdict word vs board — route to human review):")
        for tk, basis in rep["board_contradictions"].items():
            print(f"        - {tk}: {basis}")
    print("-" * 72)
    print(f"STOP CONDITION: {'DONE ✅' if rep['stop_done'] else 'NOT DONE ⏳'}")
    print("=" * 72)


# ---------------------------------------------------------------------------
# Self-test (offline; injected resolver, no network)
# ---------------------------------------------------------------------------
def _test() -> int:
    import shutil
    import tempfile

    print("=" * 64)
    print("78_verify_dashboard_why.py --test (offline)")
    print("=" * 64)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    tmp = Path(tempfile.mkdtemp(prefix="verify78_test_"))

    # a well-formed dossier carrying a structured block (verdict WATCH/owned -> WATCH)
    good_fp = tmp / "GUD.md"
    good_block = cvw.render_structured_block(
        verdict_v2="WATCH", status="owned", conviction=4,
        margin_of_safety_pct=22.8, required_mos_pct=15,
        best="wide brand moat with high ROCE", worst="priced above a generous IV",
        best_slugs=["return-on-capital"], worst_slugs=["price-matters"])
    good_fp.write_text(
        "---\nticker: GUD\ncompany: Good Co\nbrain_model: consumer-brand\n"
        "verdict_v2: WATCH\nconviction_level: 4\nstatus: owned\n"
        "margin_of_safety_pct: 22.8\nrequired_mos_pct: 15\n---\n\n"
        "## One-line thesis\n\n" + good_block + "\n\n## Business\n\nx\n",
        encoding="utf-8")
    parsed_good = cvw.parse_structured_block("## One-line thesis\n\n" + good_block)
    rec_good = {
        "ticker": "GUD", "company": "Good Co", "verdict_word": "WATCH",
        "verdict_v2": "WATCH", "conviction": 4,
        "best": "wide brand moat with high ROCE", "worst": "priced above a generous IV",
        "best_slugs": ["return-on-capital"], "worst_slugs": ["price-matters"],
        "needs_review": [], "rendered_col_n": cvw.render_col_n(parsed_good),
    }
    dossiers = {"GUD": (good_fp, dossier_fm.parse_frontmatter(good_fp.read_text()),
                        good_fp.read_text())}

    # injected resolver: both slugs resolvable
    def good_resolver(company, model):
        return {"return-on-capital", "price-matters"}

    # Phase 3: inject an EMPTY board into every legacy test so the board gate is a
    # no-op for these synthetic tickers (they have no consensus row); dedicated
    # board-gate tests follow below.
    NB = {}  # empty board map

    fails = verify_one(rec_good, skip_citation=False, dossiers=dossiers,
                       resolver=good_resolver, board=NB)
    check("well-formed grounded ticker passes all gates", fails == [])

    # FAIL: verdict drift — JSON says BUY but frontmatter WATCH -> WATCH
    rec_drift = dict(rec_good); rec_drift["verdict_word"] = "BUY"
    fails = verify_one(rec_drift, skip_citation=False, dossiers=dossiers,
                       resolver=good_resolver, board=NB)
    check("verdict drift -> FAIL", any("verdict drift" in f for f in fails))

    # FAIL: unresolvable citation (slug not in resolver AND not on disk)
    rec_bad_cite = dict(rec_good)
    rec_bad_cite["best_slugs"] = ["totally-made-up-slug"]
    # rebuild a dossier block that carries the same bad slug so block==JSON, isolating the resolve fail
    bad_block = cvw.render_structured_block(
        verdict_v2="WATCH", status="owned", conviction=4,
        margin_of_safety_pct=22.8, required_mos_pct=15,
        best="wide brand moat with high ROCE", worst="priced above a generous IV",
        best_slugs=["totally-made-up-slug"], worst_slugs=["price-matters"])
    bad_fp = tmp / "BAD.md"
    bad_fp.write_text(
        "---\nticker: BAD\ncompany: Bad Co\nbrain_model: consumer-brand\n"
        "verdict_v2: WATCH\nconviction_level: 4\nstatus: owned\n"
        "margin_of_safety_pct: 22.8\nrequired_mos_pct: 15\n---\n\n"
        "## One-line thesis\n\n" + bad_block + "\n\n## Business\n\nx\n", encoding="utf-8")
    d2 = {"BAD": (bad_fp, dossier_fm.parse_frontmatter(bad_fp.read_text()), bad_fp.read_text())}
    rec_bad_cite["ticker"] = "BAD"; rec_bad_cite["company"] = "Bad Co"
    rec_bad_cite["rendered_col_n"] = cvw.render_col_n(cvw.parse_structured_block("## One-line thesis\n\n"+bad_block))
    fails = verify_one(rec_bad_cite, skip_citation=False, dossiers=d2,
                       resolver=lambda c, m: {"price-matters"}, board=NB)  # made-up slug NOT resolvable
    check("unresolvable citation -> FAIL", any("UNRESOLVABLE" in f for f in fails))

    # PASS: NEEDS_REVIEW worst with no slugs is allowed
    nr_block = cvw.render_structured_block(
        verdict_v2="AVOID", status="watch", conviction=2,
        best="durable franchise", worst=cvw.NEEDS_REVIEW,
        best_slugs=["return-on-capital"], worst_slugs=[])
    nr_fp = tmp / "NRV.md"
    nr_fp.write_text(
        "---\nticker: NRV\ncompany: NR Co\nbrain_model: general\n"
        "verdict_v2: AVOID\nconviction_level: 2\nstatus: watch\n"
        "required_mos_pct: 40\n---\n\n## One-line thesis\n\n" + nr_block + "\n\n## X\n\nx\n",
        encoding="utf-8")
    d3 = {"NRV": (nr_fp, dossier_fm.parse_frontmatter(nr_fp.read_text()), nr_fp.read_text())}
    parsed_nr = cvw.parse_structured_block("## One-line thesis\n\n" + nr_block)
    rec_nr = {"ticker": "NRV", "company": "NR Co", "verdict_word": "AVOID",
              "verdict_v2": "AVOID", "conviction": 2,
              "best": "durable franchise", "worst": cvw.NEEDS_REVIEW,
              "best_slugs": ["return-on-capital"], "worst_slugs": [],
              "needs_review": ["worst"], "rendered_col_n": cvw.render_col_n(parsed_nr)}
    fails = verify_one(rec_nr, skip_citation=False, dossiers=d3,
                       resolver=lambda c, m: {"return-on-capital"}, board=NB)
    check("NEEDS_REVIEW worst (no slugs) passes", fails == [])

    # FAIL: NEEDS_REVIEW but carries slugs (inconsistent)
    rec_nr_bad = dict(rec_nr); rec_nr_bad["worst_slugs"] = ["sneaky-slug"]
    fails = verify_one(rec_nr_bad, skip_citation=False, dossiers=d3,
                       resolver=lambda c, m: {"return-on-capital", "sneaky-slug"}, board=NB)
    check("NEEDS_REVIEW + slugs -> FAIL", any("NEEDS_REVIEW but carries slugs" in f for f in fails))

    # FAIL: legacy (un-migrated) dossier has no structured block
    leg_fp = tmp / "LEG.md"
    leg_fp.write_text(
        "---\nticker: LEG\ncompany: Legacy Co\nverdict_v2: WATCH\nstatus: owned\n---\n\n"
        "## One-line thesis\n\nA legacy run-on prose thesis with no structure.\n", encoding="utf-8")
    d4 = {"LEG": (leg_fp, dossier_fm.parse_frontmatter(leg_fp.read_text()), leg_fp.read_text())}
    rec_leg = {"ticker": "LEG", "company": "Legacy Co", "verdict_word": "WATCH",
               "best": "x", "worst": "y", "best_slugs": [], "worst_slugs": [],
               "needs_review": [], "rendered_col_n": "WATCH"}
    fails = verify_one(rec_leg, skip_citation=True, dossiers=d4, board=NB)
    check("legacy dossier (no block) -> FAIL", any("not a structured" in f for f in fails))

    # FAIL: col-N over 320
    rec_long = dict(rec_good); rec_long["rendered_col_n"] = "WATCH · " + "x" * 400
    fails = verify_one(rec_long, skip_citation=True, dossiers=dossiers, board=NB)
    check("col-N > 320 -> FAIL (stored render mismatch caught)",
          any(("> 320" in f) or ("re-render" in f) for f in fails))

    # evaluate(): empty set is DONE (success)
    rep_empty = evaluate(tmp, only=None, skip_citation=True, dossiers={}, records=[], board=NB)
    check("empty synthesis set -> stop_done True (empty = success)",
          rep_empty["stop_done"] is True and rep_empty["n"] == 0)

    # evaluate(): one good record -> DONE
    rep_good = evaluate(tmp, only=None, skip_citation=False, dossiers=dossiers,
                        resolver=good_resolver, records=[rec_good], board=NB)
    check("one all-pass record -> stop_done True", rep_good["stop_done"] is True)

    # evaluate(): one failing record -> NOT DONE
    rep_bad = evaluate(tmp, only=None, skip_citation=False, dossiers=dossiers,
                       resolver=good_resolver, records=[rec_drift], board=NB)
    check("one failing record -> stop_done False", rep_bad["stop_done"] is False)

    # -----------------------------------------------------------------------
    # Phase 3 — board alignment (Gate 7): ADVISORY SIGNAL, NEVER A PUBLICATION VETO
    # (user directive 2026-06-26). RE-DERIVED independently here, RECORDED not enforced.
    # -----------------------------------------------------------------------
    # Build a dossier whose word maps to SELL (AVOID + owned) and a board that says
    # KEEP -> a board CONTRADICTION. With a VALID synthesis it must STILL verify clean
    # (no fail), and the contradiction must be RECORDED for human adjudication.
    bw_block = cvw.render_structured_block(
        verdict_v2="AVOID", status="owned", conviction=2,
        best="durable franchise", worst="overpriced vs IV",
        best_slugs=["return-on-capital"], worst_slugs=["price-matters"])
    bw_fp = tmp / "BRDSELL.md"
    bw_fp.write_text(
        "---\nticker: BRDSELL\ncompany: Board Sell Co\nbrain_model: general\n"
        "verdict_v2: AVOID\nconviction_level: 2\nstatus: owned\n"
        "required_mos_pct: 40\n---\n\n## One-line thesis\n\n" + bw_block + "\n\n## X\n\nx\n",
        encoding="utf-8")
    bw_parsed = cvw.parse_structured_block("## One-line thesis\n\n" + bw_block)
    bw_dossiers = {"BRDSELL": (bw_fp, dossier_fm.parse_frontmatter(bw_fp.read_text()),
                              bw_fp.read_text())}
    # The maker may still tag board_aligned False + route 'board' to needs_review — but
    # neither of those is a publication blocker for col-N (79 keys off best/worst only).
    bw_rec = {"ticker": "BRDSELL", "company": "Board Sell Co", "verdict_word": "SELL",
              "verdict_v2": "AVOID", "conviction": 2,
              "best": "durable franchise", "worst": "overpriced vs IV",
              "best_slugs": ["return-on-capital"], "worst_slugs": ["price-matters"],
              "needs_review": ["board"], "board_aligned": False,
              "board_basis": "democratic_board consensus tier=D_hold ballot=HOLD",
              "rendered_col_n": cvw.render_col_n(bw_parsed)}
    keep_board = {"BRDSELL": {"ticker": "BRDSELL", "tier": "D_hold",
                              "final_ballot": "HOLD", "action": "HOLD",
                              "vote_counts": {"HOLD": 40, "SELL_100": 5}}}
    fails = verify_one(bw_rec, skip_citation=False, dossiers=bw_dossiers,
                       resolver=lambda c, m: {"return-on-capital", "price-matters"},
                       board=keep_board)
    # CORE REGRESSION (directive): a board contradiction WITH a valid synthesis does NOT
    # block — Gate 7 records the contradiction but appends nothing to fails.
    check("board KEEP + SELL word (valid synthesis) -> NO fail (board never vetoes)",
          fails == [])
    check("board contradiction is RE-DERIVED + recorded on the record (advisory signal)",
          bw_rec.get("_board_aligned_re") is False)

    # Same dossier+word but board says EXIT (D_execute) -> SELL is aligned -> no fail,
    # and the re-derived alignment is True (no contradiction to record).
    exit_board = {"BRDSELL": {"ticker": "BRDSELL", "tier": "D_execute",
                              "final_ballot": "SELL_100", "action": "SELL",
                              "vote_counts": {"SELL_100": 40, "HOLD": 5}}}
    bw_rec_ok = dict(bw_rec); bw_rec_ok["needs_review"] = []; bw_rec_ok["board_aligned"] = True
    bw_rec_ok["board_basis"] = "democratic_board consensus tier=D_execute ballot=SELL_100"
    fails = verify_one(bw_rec_ok, skip_citation=False, dossiers=bw_dossiers,
                       resolver=lambda c, m: {"return-on-capital", "price-matters"},
                       board=exit_board)
    check("board EXIT + SELL word -> aligned, no fail",
          fails == [] and bw_rec_ok.get("_board_aligned_re") is True)

    # evaluate() RECORDS the board contradiction for adjudication, but it does NOT flip
    # stop_done (a board contradiction is no longer a fail — col-N still publishes).
    rep_board = evaluate(tmp, only=None, skip_citation=False, dossiers=bw_dossiers,
                         resolver=lambda c, m: {"return-on-capital", "price-matters"},
                         records=[bw_rec], board=keep_board)
    check("evaluate() board contradiction -> stop_done STILL True (advisory, not a fail)",
          rep_board["stop_done"] is True)
    check("evaluate() RECORDS the board_contradiction basis for human adjudication",
          "BRDSELL" in rep_board["board_contradictions"])
    # the checker records the contradiction even via its INDEPENDENT re-derivation when
    # the maker did NOT flag it (board_aligned True but it actually contradicts KEEP).
    bw_rec_unflagged = dict(bw_rec); bw_rec_unflagged["board_aligned"] = True
    bw_rec_unflagged["needs_review"] = []
    rep_board2 = evaluate(tmp, only=None, skip_citation=False, dossiers=bw_dossiers,
                          resolver=lambda c, m: {"return-on-capital", "price-matters"},
                          records=[bw_rec_unflagged], board=keep_board)
    check("checker re-derives + records a contradiction the maker left unflagged",
          "BRDSELL" in rep_board2["board_contradictions"]
          and rep_board2["stop_done"] is True)

    # -----------------------------------------------------------------------
    # Phase 2 (P2.5) — Gate 8: news consistency, RE-DERIVED from the event index.
    # -----------------------------------------------------------------------
    # A temp event index (REAL schema) seeded by coln_news_segment._build_test_db:
    #   BELT  -> latest material = 2026-05-26 DEAL, headline
    #            "Belt Co Secures Major Defence Orders worth Rs 608 crore"
    #            deterministic clause "Rs 608 crore deal";
    #            event_id "BELT|2026-05-26|Belt Co Secures Major Defence Orders worth Rs 608 crore"
    #   DEALBN-> 2026-05-22 "$1.11 Billion deal"
    #   NOISEONLY -> only INFO/NOISE (no material event)
    n_db = tmp / "events_gate8.sqlite"
    cns._build_test_db(n_db)

    BELT_DATE = "2026-05-26"
    BELT_CLAUSE = "Rs 608 crore deal"          # deterministic event_to_clause(row)
    BELT_HEADLINE = "Belt Co Secures Major Defence Orders worth Rs 608 crore"
    BELT_EID = f"BELT|{BELT_DATE}|{BELT_HEADLINE}"

    def _news_dossier(tk, *, verdict_v2="WATCH", status="owned", conviction=4,
                      mos=22.8, req=15, news=None):
        """Build a structured-block dossier (optionally with a **News:** line) and
        return (dossiers_map, parsed_block, base_record_fields). The render is built
        the SAME way 77 builds it: render_col_n(parsed, news=news)."""
        blk = cvw.render_structured_block(
            verdict_v2=verdict_v2, status=status, conviction=conviction,
            margin_of_safety_pct=mos, required_mos_pct=req,
            best="wide moat with high ROCE", worst="priced above a generous IV",
            best_slugs=["return-on-capital"], worst_slugs=["price-matters"],
            news=news)
        fpx = tmp / f"{tk}.md"
        fpx.write_text(
            f"---\nticker: {tk}\ncompany: {tk} Co\nbrain_model: general\n"
            f"verdict_v2: {verdict_v2}\nconviction_level: {conviction}\nstatus: {status}\n"
            f"margin_of_safety_pct: {mos}\nrequired_mos_pct: {req}\n---\n\n"
            "## One-line thesis\n\n" + blk + "\n\n## Business\n\nx\n", encoding="utf-8")
        dmap = {tk: (fpx, dossier_fm.parse_frontmatter(fpx.read_text()), fpx.read_text())}
        parsed_blk = cvw.parse_structured_block("## One-line thesis\n\n" + blk)
        base = {
            "ticker": tk, "company": f"{tk} Co", "verdict_word": "WATCH",
            "verdict_v2": verdict_v2, "conviction": conviction,
            "best": "wide moat with high ROCE", "worst": "priced above a generous IV",
            "best_slugs": ["return-on-capital"], "worst_slugs": ["price-matters"],
            "needs_review": [], "rendered_col_n": cvw.render_col_n(parsed_blk, news=news),
        }
        return dmap, parsed_blk, base

    g8_resolver = lambda c, m: {"return-on-capital", "price-matters"}

    # (1) PASS: block + JSON news_event + rendered 📰 all match a real indexed event.
    d_ok, _p_ok, base_ok = _news_dossier("BELT", news=(BELT_DATE, BELT_CLAUSE))
    rec_ok = dict(base_ok)
    rec_ok["news_event"] = {"date": BELT_DATE, "text": BELT_CLAUSE, "event_id": BELT_EID,
                            "event_type": "DEAL", "severity": "MATERIAL", "polished": False}
    fails = verify_one(rec_ok, skip_citation=False, dossiers=d_ok,
                       resolver=g8_resolver, board={}, event_db=n_db)
    check("Gate 8 (1) PASS: block+JSON+render all match the indexed event",
          fails == [] and "📰" in rec_ok["rendered_col_n"])

    # (2) FAIL (fabricated news): JSON date with NO matching event row in the index.
    #     Use NOISEONLY (index has only INFO rows -> no material event for it), but a
    #     news_event is recorded + a 📰 rendered -> fabricated.
    d_fab, _p_fab, base_fab = _news_dossier("NOISEONLY", news=("2026-06-02", "made up event"))
    rec_fab = dict(base_fab)
    rec_fab["news_event"] = {"date": "2026-06-02", "text": "made up event",
                             "event_id": "NOISEONLY|2026-06-02|made up event",
                             "event_type": "DEAL", "severity": "MATERIAL", "polished": False}
    fails = verify_one(rec_fab, skip_citation=False, dossiers=d_fab,
                       resolver=g8_resolver, board={}, event_db=n_db)
    check("Gate 8 (2) FAIL: fabricated news (no matching event row)",
          any("fabricated news" in f for f in fails))

    # (3) FAIL (event_id mismatch): date matches the row but recorded event_id wrong.
    d_eid, _p_eid, base_eid = _news_dossier("BELT", news=(BELT_DATE, BELT_CLAUSE))
    rec_eid = dict(base_eid)
    rec_eid["news_event"] = {"date": BELT_DATE, "text": BELT_CLAUSE,
                             "event_id": f"BELT|{BELT_DATE}|WRONG-DEDUP-KEY",
                             "event_type": "DEAL", "severity": "MATERIAL", "polished": False}
    fails = verify_one(rec_eid, skip_citation=False, dossiers=d_eid,
                       resolver=g8_resolver, board={}, event_db=n_db)
    check("Gate 8 (3) FAIL: event_id mismatch vs re-computed id",
          any("event_id" in f and "re-computed" in f for f in fails))

    # (4) FAIL (date mismatch across render/block/json): render says 2026-05-26 but
    #     the block's **News:** line says 2026-05-21. Hand-build the render so it
    #     disagrees with the block (the maker's render must equal block; here we force
    #     the inconsistency the gate must catch).
    d_dm, _p_dm, base_dm = _news_dossier("BELT", news=("2026-05-21", BELT_CLAUSE))
    rec_dm = dict(base_dm)
    # override the stored render to claim a DIFFERENT 📰 date than the block carries
    rec_dm["rendered_col_n"] = (
        "WATCH · ✅ best: wide moat with high ROCE · ⚠️ worst: priced above a "
        f"generous IV · 📰 {BELT_DATE}: {BELT_CLAUSE}")
    rec_dm["news_event"] = {"date": BELT_DATE, "text": BELT_CLAUSE, "event_id": BELT_EID,
                            "event_type": "DEAL", "severity": "MATERIAL", "polished": False}
    fails = verify_one(rec_dm, skip_citation=False, dossiers=d_dm,
                       resolver=g8_resolver, board={}, event_db=n_db)
    check("Gate 8 (4) FAIL: 📰 date mismatch across render/block/json",
          any("date mismatch across surfaces" in f for f in fails))

    # (5) FAIL (verdict displaced / not first): hand-built render where 📰 precedes the
    #     verdict word, so the render does NOT start with word_re.
    d_disp, _p_disp, base_disp = _news_dossier("BELT", news=(BELT_DATE, BELT_CLAUSE))
    rec_disp = dict(base_disp)
    rec_disp["rendered_col_n"] = (
        f"📰 {BELT_DATE}: {BELT_CLAUSE} · WATCH · ✅ best: wide moat with high ROCE "
        "· ⚠️ worst: priced above a generous IV")
    rec_disp["news_event"] = {"date": BELT_DATE, "text": BELT_CLAUSE, "event_id": BELT_EID,
                              "event_type": "DEAL", "severity": "MATERIAL", "polished": False}
    fails = verify_one(rec_disp, skip_citation=False, dossiers=d_disp,
                       resolver=g8_resolver, board={}, event_db=n_db)
    check("Gate 8 (5) FAIL: verdict word not first / 📰 displaces it",
          any("verdict not first" in f or "verdict displaced" in f for f in fails))

    # (6) FAIL (render > 320 WITH news): reuse the >320 fixture but append a 📰 segment.
    d_long, _p_long, base_long = _news_dossier("BELT", news=(BELT_DATE, BELT_CLAUSE))
    rec_long = dict(base_long)
    rec_long["rendered_col_n"] = (
        "WATCH · " + "x" * 360 + f" · 📰 {BELT_DATE}: {BELT_CLAUSE}")
    rec_long["news_event"] = {"date": BELT_DATE, "text": BELT_CLAUSE, "event_id": BELT_EID,
                              "event_type": "DEAL", "severity": "MATERIAL", "polished": False}
    fails = verify_one(rec_long, skip_citation=False, dossiers=d_long,
                       resolver=g8_resolver, board={}, event_db=n_db)
    check("Gate 8 (6) FAIL: render > 320 with news segment",
          any("Gate 8" in f and "> 320" in f and "news segment" in f for f in fails))

    # (7) PASS: news_event=null + no 📰 in render -> Gate 8 clean (nothing to verify).
    d_non, _p_non, base_non = _news_dossier("BELT", news=None)
    rec_non = dict(base_non)
    rec_non["news_event"] = None
    fails = verify_one(rec_non, skip_citation=False, dossiers=d_non,
                       resolver=g8_resolver, board={}, event_db=n_db)
    check("Gate 8 (7) PASS: null news_event + no 📰 -> clean",
          fails == [] and "📰" not in rec_non["rendered_col_n"])

    # (8) FAIL (internal inconsistency): render HAS a 📰 segment but news_event is null.
    d_inc, _p_inc, base_inc = _news_dossier("BELT", news=(BELT_DATE, BELT_CLAUSE))
    rec_inc = dict(base_inc)
    rec_inc["news_event"] = None            # render carries 📰 but JSON says no event
    fails = verify_one(rec_inc, skip_citation=False, dossiers=d_inc,
                       resolver=g8_resolver, board={}, event_db=n_db)
    check("Gate 8 (8) FAIL: render has 📰 but news_event null (inconsistency)",
          any("internal inconsistency" in f for f in fails))

    # (9) polished=True: a clause that differs from the deterministic one.
    #     (9a) grounded (no foreign digit, neutral) -> PASS.
    polished_ok = "secures Rs 608 crore defence order"   # neutral, digits {608} in headline
    d_pol, _p_pol, base_pol = _news_dossier("BELT", news=(BELT_DATE, polished_ok))
    rec_pol = dict(base_pol)
    rec_pol["news_event"] = {"date": BELT_DATE, "text": polished_ok, "event_id": BELT_EID,
                             "event_type": "DEAL", "severity": "MATERIAL", "polished": True}
    fails = verify_one(rec_pol, skip_citation=False, dossiers=d_pol,
                       resolver=g8_resolver, board={}, event_db=n_db)
    check("Gate 8 (9a) PASS: polished clause, grounded (no foreign digit, neutral)",
          fails == [])
    #     (9b) polished clause smuggling a FOREIGN digit (₹9999cr not in headline) -> FAIL.
    polished_bad = "secures Rs 9999 crore order"
    d_polb, _p_polb, base_polb = _news_dossier("BELT", news=(BELT_DATE, polished_bad))
    rec_polb = dict(base_polb)
    rec_polb["news_event"] = {"date": BELT_DATE, "text": polished_bad, "event_id": BELT_EID,
                              "event_type": "DEAL", "severity": "MATERIAL", "polished": True}
    fails = verify_one(rec_polb, skip_citation=False, dossiers=d_polb,
                       resolver=g8_resolver, board={}, event_db=n_db)
    check("Gate 8 (9b) FAIL: polished clause smuggles a foreign digit",
          any("not grounded" in f for f in fails))

    # (10) degrade-safe (missing event db):
    #      (10a) news_event=null + missing db -> Gate 8 clean (no crash).
    missing_db = tmp / "no_such_event_index.sqlite"
    d_dgn, _p_dgn, base_dgn = _news_dossier("BELT", news=None)
    rec_dgn = dict(base_dgn); rec_dgn["news_event"] = None
    fails = verify_one(rec_dgn, skip_citation=False, dossiers=d_dgn,
                       resolver=g8_resolver, board={}, event_db=missing_db)
    check("Gate 8 (10a) degrade-safe: null news + missing db -> clean (no crash)",
          fails == [])
    #      (10b) news_event non-null + missing db -> SOFT FAIL (held, not crash).
    d_dgy, _p_dgy, base_dgy = _news_dossier("BELT", news=(BELT_DATE, BELT_CLAUSE))
    rec_dgy = dict(base_dgy)
    rec_dgy["news_event"] = {"date": BELT_DATE, "text": BELT_CLAUSE, "event_id": BELT_EID,
                             "event_type": "DEAL", "severity": "MATERIAL", "polished": False}
    fails = verify_one(rec_dgy, skip_citation=False, dossiers=d_dgy,
                       resolver=g8_resolver, board={}, event_db=missing_db)
    check("Gate 8 (10b) degrade-safe: news + missing db -> soft FAIL (hold, no crash)",
          any("unreadable" in f and "hold do not publish" in f for f in fails))

    # evaluate() threads event_db through to Gate 8: a fabricated-news record flips
    # stop_done False (proves the param reaches verify_one via evaluate()).
    rep_g8 = evaluate(tmp, only=None, skip_citation=False, dossiers=d_fab,
                      resolver=g8_resolver, records=[rec_fab], board={}, event_db=n_db)
    check("Gate 8 evaluate() threads event_db -> fabricated news flips stop_done False",
          rep_g8["stop_done"] is False)

    shutil.rmtree(tmp, ignore_errors=True)
    print("=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64)
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Verify col-N quick-read synthesis (CHECKER).")
    ap.add_argument("--syn-dir", default=str(SYN_DIR))
    ap.add_argument("--ticker", default=None, help="verify a single ticker")
    ap.add_argument("--skip-citation", action="store_true",
                    help="shape/verdict/render gates + recall only (offline)")
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args(argv)

    if args.test:
        return _test()

    rep = evaluate(Path(args.syn_dir), only=args.ticker,
                   skip_citation=args.skip_citation)
    print_report(rep)
    return 0 if rep["stop_done"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
