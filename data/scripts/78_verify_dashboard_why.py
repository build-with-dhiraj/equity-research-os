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
  7. Board alignment — the verdict WORD must not CONTRADICT the democratic-board
     consensus. RE-DERIVED here independently: the checker re-loads
     democratic_decisions.json and re-runs coln_board_align.word_vs_directive on
     the word re-derived in Gate 4 (it does NOT trust the maker's emitted
     board_aligned — it recomputes it, exactly like Gate 4 recomputes the word).
     * voted name (has a consensus row): contradiction (board EXIT + BUY, or
       board KEEP + SELL/AVOID) => FAIL.
     * unvoted name (3-director panel): the checker cannot cheaply re-run the
       panel (LanceDB), so it CONFIRMS the maker did not publish a contradiction —
       i.e. the JSON's board_aligned must be True (a maker that recorded
       board_aligned False here would already have routed 'board' to NEEDS_REVIEW).
     A FAIL marks the name for human review (never silently published).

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

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
SYN_DIR = REPO_ROOT / "extracted" / "portfolio" / "why_synthesis"
DOSSIER_DIR = REPO_ROOT / "vault" / "research" / "dossiers"
MANIFEST_DIR = REPO_ROOT / "data" / "manifests"
RECALL_ARTIFACT = MANIFEST_DIR / "recall-lancedb-after.json"
VAULT = REPO_ROOT / "vault"

COL_N_MAX = 320             # independent constant; mirrors the extractor clamp
RECALL_FLOOR = 0.95         # independent constant; mirrors the skill's hard floor

sys.path.insert(0, str(SCRIPT_DIR))
import coln_verdict_word as cvw     # shared MECHANICAL contract (like 72's v2_grade_schema)
import coln_board_align as cba      # shared MECHANICAL board contract (re-derived here)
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
               "--step", step, "--corpus", "binding", "--json-out", str(out)]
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
               board: dict[str, dict] | None = None) -> list[str]:
    """Return a list of failure strings for one synthesized ticker ([] = pass)."""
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

    # Gate 7: board alignment — RE-DERIVED independently from the board file.
    # The checker does NOT trust the maker's emitted board_aligned; it recomputes
    # it for voted names (re-load consensus + re-run word_vs_directive on word_re),
    # exactly as Gate 4 recomputes the verdict word.
    bmap = _board_map(board)
    bres = cba.board_aligned(tk, word_re, bmap)
    if bres["has_decision"]:
        # voted name: a direct contradiction is a hard FAIL (route to human review)
        if not bres["aligned"]:
            fails.append(f"{tk}: verdict word {word_re} CONTRADICTS board "
                         f"({bres['board_basis']}) — {bres['reason']}")
        # and the maker must have recorded the same alignment it now re-derives
        if rec.get("board_aligned") is not None and \
                bool(rec.get("board_aligned")) != bool(bres["aligned"]):
            fails.append(f"{tk}: maker board_aligned={rec.get('board_aligned')} != "
                         f"re-derived {bres['aligned']} (board-gate drift)")
    else:
        # unvoted name: the checker can't cheaply re-run the LanceDB 3-director
        # panel, so it CONFIRMS the maker did not publish a contradiction. A maker
        # that found a panel contradiction records board_aligned False (and routes
        # 'board' to NEEDS_REVIEW) — publishing that without review is the failure.
        if rec.get("board_aligned") is False:
            fails.append(f"{tk}: 3-director panel found a contradiction "
                         f"(board_aligned False: {rec.get('board_basis')}) — "
                         f"must go to human review, not be published")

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
             board: dict[str, dict] | None = None) -> dict:
    recs = records if records is not None else _load_syn(syn_dir, only)
    per_ticker: dict[str, list[str]] = {}
    for rec in recs:
        per_ticker[rec.get("ticker", "?")] = verify_one(
            rec, skip_citation=skip_citation, dossiers=dossiers, resolver=resolver,
            board=board)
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
        "board_contradictions": {
            r["ticker"]: r.get("board_basis")
            for r in recs if r.get("board_aligned") is False},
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
    # Phase 3 — board-alignment gate (Gate 7), RE-DERIVED independently here
    # -----------------------------------------------------------------------
    # Build a dossier whose word maps to SELL (AVOID + owned) and a board that says
    # KEEP -> the checker must FAIL on contradiction even if the maker JSON lied.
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
    check("board KEEP + SELL word -> Gate 7 FAIL (contradiction)",
          any("CONTRADICTS board" in f for f in fails))

    # Same dossier+word but board says EXIT (D_execute) -> SELL is aligned -> PASS
    exit_board = {"BRDSELL": {"ticker": "BRDSELL", "tier": "D_execute",
                              "final_ballot": "SELL_100", "action": "SELL",
                              "vote_counts": {"SELL_100": 40, "HOLD": 5}}}
    bw_rec_ok = dict(bw_rec); bw_rec_ok["needs_review"] = []; bw_rec_ok["board_aligned"] = True
    bw_rec_ok["board_basis"] = "democratic_board consensus tier=D_execute ballot=SELL_100"
    fails = verify_one(bw_rec_ok, skip_citation=False, dossiers=bw_dossiers,
                       resolver=lambda c, m: {"return-on-capital", "price-matters"},
                       board=exit_board)
    check("board EXIT + SELL word -> Gate 7 PASS (aligned)",
          not any("CONTRADICTS board" in f for f in fails))

    # board-gate DRIFT: maker recorded board_aligned True but it actually contradicts
    bw_rec_lie = dict(bw_rec); bw_rec_lie["board_aligned"] = True
    bw_rec_lie["needs_review"] = []
    fails = verify_one(bw_rec_lie, skip_citation=False, dossiers=bw_dossiers,
                       resolver=lambda c, m: {"return-on-capital", "price-matters"},
                       board=keep_board)
    check("maker lied board_aligned True on a contradiction -> FAIL (drift + contradiction)",
          any("CONTRADICTS board" in f for f in fails)
          and any("board-gate drift" in f for f in fails))

    # unvoted name: maker recorded a panel contradiction (board_aligned False) but
    # published anyway -> Gate 7 FAIL (must go to human review).
    uv_rec = dict(bw_rec_ok); uv_rec["ticker"] = "BRDSELL"; uv_rec["board_aligned"] = False
    uv_rec["board_basis"] = "3-director panel [...] EXIT contradiction"
    fails = verify_one(uv_rec, skip_citation=False, dossiers=bw_dossiers,
                       resolver=lambda c, m: {"return-on-capital", "price-matters"},
                       board={})  # empty board -> unvoted path
    check("unvoted panel contradiction published -> Gate 7 FAIL",
          any("panel found a contradiction" in f for f in fails))

    # evaluate() surfaces board contradictions + flips stop_done to False
    rep_board = evaluate(tmp, only=None, skip_citation=False, dossiers=bw_dossiers,
                         resolver=lambda c, m: {"return-on-capital", "price-matters"},
                         records=[bw_rec], board=keep_board)
    check("evaluate() board contradiction -> stop_done False",
          rep_board["stop_done"] is False)
    check("evaluate() records the board_contradiction basis",
          "BRDSELL" in rep_board["board_contradictions"])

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
