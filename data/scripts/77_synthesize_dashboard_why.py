#!/usr/bin/env python3
"""77_synthesize_dashboard_why.py — MAKER for the Column-N quick-read.

Turns each dossier into a structured, RAG-GROUNDED `## One-line thesis` block:

    **Verdict:** HOLD (WATCH, conviction 4/5)
    **Best:**  <plain clause — the single best thing about the business> [[slug]]
    **Worst:** <plain clause — the single biggest risk / why-not>        [[slug]]

PIPELINE PER TICKER
  1. Load the dossier (frontmatter + body) via dossier_fm.load_all_dossiers.
     Read verdict_v2, conviction, MoS, required MoS, status, brain_model.
  2. Pull the MOAT/QUALITY prose (## Conviction / moat sections) for the BEST
     angle and the DOWNSIDE prose (## Margin of safety / ## Inversion / kill-
     criteria / "What would make me NOT own it") for the WORST angle from the body.
  3. GROUND each angle in the binding Munger/Buffett brain via 32_consult_brain
     (--corpus binding): best -> step `conviction` (moat/management/owner-earnings);
     worst -> step `inversion` (moat/management/margin-of-safety). Each returns
     cited principles {claim, slug, citation, ...}.
  4. SYNTHESISE the plain-English Best + Worst clauses with the repo's existing
     Azure LLM client (azure_llm.chat — the same client 30_vault_reranker uses).
     The model is constrained HARD: it may ONLY phrase facts present in the dossier
     excerpts + the returned principle claims, and MUST attach >=1 returned slug to
     each clause. If the brain returns no usable principle for an angle, that clause
     is emitted as NEEDS_REVIEW (NEVER fabricated).
  5. WRITE the structured block into the dossier — patching ONLY the
     `## One-line thesis` body (via apply_head_window_grade._patch_one_line_thesis)
     and ONLY the `cites_principles` frontmatter key. verdict_v2 / conviction / iv /
     MoS / kill_criteria are preserved byte-for-byte (synthesis NEVER re-grades).
  6. EMIT extracted/portfolio/why_synthesis/<TICKER>.json.

MODES
  --ticker T     synthesise one name
  --dry-run      compute + emit JSON + print the rendered block, do NOT write the
                 dossier  (DEFAULT this phase)
  --apply        actually write the dossier block (opposite of --dry-run)
  --test         offline self-test on a temp fixture (no network, no vault write)

REUSE: dossier_fm, 32_consult_brain.consult_brain, azure_llm.chat,
apply_head_window_grade (_patch_one_line_thesis + FM round-trip helpers),
coln_verdict_word (the shared verdict-word + block render contract).
NEVER fabricate. NEVER change the verdict_v2/conviction/iv.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
OUT_DIR = REPO_ROOT / "extracted" / "portfolio" / "why_synthesis"

sys.path.insert(0, str(SCRIPT_DIR))

import dossier_fm
import coln_verdict_word as cvw
from apply_head_window_grade import (
    HEAD_LIMIT,
    _patch_one_line_thesis,
    _fm_to_yaml,
    _extract_raw_block,
    PRESERVED_LIST_KEYS,
)


def _load(modname: str, filename: str):
    """Import a digit-prefixed sibling module (same pattern as board_vote.py)."""
    path = SCRIPT_DIR / filename
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# Dossier prose extraction (the ONLY factual substrate the LLM may phrase)
# ---------------------------------------------------------------------------

# Headings that carry the BEST (moat / quality / why-own) story.
_BEST_HEADINGS = (
    "Conviction", "Moat", "What makes it special", "Quality",
    "Why own it", "Competitive advantage", "What the business actually does",
    "The business", "Owner earnings",
)
# Headings that carry the WORST (risk / overpricing / kill) story.
_WORST_HEADINGS = (
    "Margin of safety", "Inversion", "What would make me NOT own it",
    "Risks", "What could go wrong", "Bear case", "Kill criteria",
    "Why not", "Valuation",
)


def _section(body: str, heading: str) -> str:
    """Return the prose under a `## <heading>` section (until the next ## / EOF)."""
    pat = rf"##\s+{re.escape(heading)}[^\n]*\n+([\s\S]*?)(?=\n##\s|\Z)"
    m = re.search(pat, body, re.IGNORECASE)
    return m.group(1).strip() if m else ""


def _gather(body: str, headings: tuple[str, ...], limit: int = 2600) -> str:
    """Concatenate the matched sections (deduped, capped) into one prose blob."""
    seen: set[str] = set()
    chunks: list[str] = []
    for h in headings:
        sec = _section(body, h)
        if sec and sec[:120] not in seen:
            seen.add(sec[:120])
            chunks.append(f"[{h}]\n{sec}")
        if sum(len(c) for c in chunks) > limit:
            break
    blob = "\n\n".join(chunks)
    return blob[:limit]


def _kill_criteria_text(fm_raw: str) -> str:
    """The kill_criteria list items as plain lines (a key downside source)."""
    blk = _extract_raw_block(fm_raw, "kill_criteria")
    if not blk:
        return ""
    items = re.findall(r'^\s+-\s+"?(.+?)"?\s*$', blk, re.MULTILINE)
    return "\n".join(f"- {it}" for it in items[:6])


# ---------------------------------------------------------------------------
# Brain grounding
# ---------------------------------------------------------------------------

def _ground(consult_brain, company: str, model: str, step: str, k: int = 6) -> list[dict]:
    """Return the binding brain's cited principles for one angle (best/worst)."""
    try:
        res = consult_brain(company, model, step, k=k, corpus="binding")
    except Exception as exc:  # noqa: BLE001
        print(f"  [warn] brain consult failed ({step}): {exc}", file=sys.stderr)
        return []
    out = []
    for p in res.get("principles", []):
        slug = p.get("slug")
        if not slug:
            continue
        out.append({
            "claim": p.get("claim", ""),
            "slug": slug,
            "citation": p.get("citation", ""),
            "source_note": p.get("source_note"),
        })
    return out


# ---------------------------------------------------------------------------
# LLM synthesis (constrained: phrase only grounded facts, attach a real slug)
# ---------------------------------------------------------------------------

_SYS = (
    "You write ONE-CLAUSE plain-English quick-reads for a long-term value investor's "
    "dashboard, in the spirit of Buffett & Munger. You are given (a) factual excerpts "
    "from the analyst's own dossier and (b) a numbered list of CITED principles from a "
    "Munger/Buffett knowledge base. Your job: write the single BEST thing and the single "
    "WORST thing about the business, each as ONE short clause a layperson understands.\n\n"
    "HARD RULES:\n"
    "1. Use ONLY facts present in the dossier excerpts or the principle claims. Invent "
    "NOTHING — no numbers, names, or claims that are not in the provided material.\n"
    "2. Each clause MUST be grounded in at least ONE of the numbered principles; return "
    "that principle's exact slug in the matching *_slugs array. Prefer the most on-point "
    "principle(s); you may cite up to 2 per clause.\n"
    "3. If — and only if — NONE of the principles can ground an angle, set that clause to "
    'the exact string "NEEDS_REVIEW" and its slug array to []. Never fabricate to fill it.\n'
    "4. Each clause <= 110 characters, plain words, no markdown, no trailing period, no "
    "ticker, no price target restatement.\n"
    "5. BEST = the durable quality/moat/why-own. WORST = the biggest risk / why-not / "
    "overpricing / kill-trigger.\n\n"
    'Return STRICT JSON only: {"best": "...", "best_slugs": ["..."], '
    '"worst": "...", "worst_slugs": ["..."]}. No prose, no code fences.'
)


def _principle_listing(principles: list[dict]) -> str:
    lines = []
    for i, p in enumerate(principles):
        claim = re.sub(r"\s+", " ", p["claim"]).strip()[:240]
        lines.append(f"[{i}] slug={p['slug']} :: {claim}")
    return "\n".join(lines) if lines else "(none)"


def _synthesize_llm(chat, *, company: str, verdict_v2: str, conviction: int,
                    best_prose: str, worst_prose: str, kill_text: str,
                    best_principles: list[dict], worst_principles: list[dict]) -> dict:
    """ONE Azure call. Returns {best,best_slugs,worst,worst_slugs}.

    Enforces grounding: any returned slug not in the supplied principle sets is
    dropped; a clause left with no valid slug becomes NEEDS_REVIEW."""
    best_slugset = {p["slug"] for p in best_principles}
    worst_slugset = {p["slug"] for p in worst_principles}

    user = (
        f"COMPANY: {company}\n"
        f"ANALYST VERDICT: {verdict_v2} (conviction {conviction}/5)\n\n"
        f"DOSSIER EXCERPTS — BEST / QUALITY:\n{best_prose or '(thin)'}\n\n"
        f"DOSSIER EXCERPTS — RISK / DOWNSIDE:\n{worst_prose or '(thin)'}\n\n"
        f"KILL CRITERIA:\n{kill_text or '(none listed)'}\n\n"
        f"PRINCIPLES FOR THE BEST CLAUSE (cite slugs from here):\n"
        f"{_principle_listing(best_principles)}\n\n"
        f"PRINCIPLES FOR THE WORST CLAUSE (cite slugs from here):\n"
        f"{_principle_listing(worst_principles)}\n\n"
        "Write the BEST and WORST clauses now, as strict JSON."
    )
    raw = chat(
        [{"role": "system", "content": _SYS},
         {"role": "user", "content": user}],
        temperature=0.1, max_tokens=500,
    )
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    m = re.search(r"\{[\s\S]*\}", raw)
    if m:
        raw = m.group(0)
    data = json.loads(raw)

    def _clean(clause, slugs, allowed):
        clause = (clause or "").strip()
        valid = [s for s in (slugs or []) if s in allowed]
        # also accept slugs the model embedded inline as [[slug]]
        for s in cvw.slugs_in(clause):
            if s in allowed and s not in valid:
                valid.append(s)
        clause = cvw.strip_slugs(clause)
        if clause.upper() == cvw.NEEDS_REVIEW or not valid:
            return cvw.NEEDS_REVIEW, []
        return clause[:140], valid[:2]

    best, best_slugs = _clean(data.get("best"), data.get("best_slugs"), best_slugset)
    worst, worst_slugs = _clean(data.get("worst"), data.get("worst_slugs"), worst_slugset)
    return {"best": best, "best_slugs": best_slugs,
            "worst": worst, "worst_slugs": worst_slugs}


# ---------------------------------------------------------------------------
# Dossier write — thesis block + cites_principles ONLY (no re-grade)
# ---------------------------------------------------------------------------

def patch_thesis_and_cites(fp: Path, text: str, thesis_block: str,
                           cites: list[str]) -> str:
    """Return the new dossier text with ONLY the `## One-line thesis` body and the
    `cites_principles` frontmatter key changed. Everything else (verdict_v2,
    conviction, iv, MoS, kill_criteria, every other key) is preserved verbatim.

    Deliberately does NOT call apply_head_window_grade.apply_grade — that validates
    and rewrites a FULL grade (verdict/iv/conviction). We reuse its lower-level
    block-rewrite + FM round-trip helpers instead, so synthesis can never re-grade.
    """
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m:
        raise ValueError(f"No frontmatter in {fp}")
    fm_raw = m.group(1)
    fm = dossier_fm.parse_frontmatter(text)

    # preserve multi-line list blocks (kill_criteria) verbatim
    preserved = {
        k: blk for k in PRESERVED_LIST_KEYS
        if (blk := _extract_raw_block(fm_raw, k))
    }
    body = _patch_one_line_thesis(text[m.end():], thesis_block)
    new_text = "---\n" + _fm_to_yaml(fm, cites, preserved) + "\n---" + body

    # HEAD_LIMIT guard on the edited region (frontmatter + thesis section end).
    tm = re.search(r"## One-line thesis(?:[^\n]*)?\s*\n+[\s\S]*?(?=\n## |\Z)", new_text)
    if tm and tm.end() > HEAD_LIMIT:
        raise ValueError(
            f"{fp.name}: edited head region {tm.end()} > HEAD_LIMIT {HEAD_LIMIT}")
    return new_text


# ---------------------------------------------------------------------------
# Per-ticker synthesis
# ---------------------------------------------------------------------------

def synthesize_one(ticker: str, *, consult_brain, chat, apply: bool,
                   dossiers: dict | None = None) -> dict:
    alld = dossiers if dossiers is not None else dossier_fm.load_all_dossiers()
    if ticker not in alld:
        raise FileNotFoundError(f"No dossier for {ticker}")
    fp, fm, text = alld[ticker]

    verdict_v2 = (fm.get("verdict_v2") or fm.get("verdict") or "").upper()
    conviction = dossier_fm.get_conviction(fm)
    status = fm.get("status")
    mos = dossier_fm.get_mos(fm)
    req = fm.get("required_mos_pct") or dossier_fm.required_mos(conviction)
    company = fm.get("company") or ticker
    model = dossier_fm.normalize_brain_model(fm, text)

    body = dossier_fm._body_only(text)
    fm_raw_m = re.match(r"---\n(.*?)\n---", text, re.S)
    fm_raw = fm_raw_m.group(1) if fm_raw_m else ""

    best_prose = _gather(body, _BEST_HEADINGS)
    worst_prose = _gather(body, _WORST_HEADINGS)
    kill_text = _kill_criteria_text(fm_raw)

    best_principles = _ground(consult_brain, company, model, "conviction")
    worst_principles = _ground(consult_brain, company, model, "inversion")

    syn = _synthesize_llm(
        chat, company=company, verdict_v2=verdict_v2, conviction=conviction,
        best_prose=best_prose, worst_prose=worst_prose, kill_text=kill_text,
        best_principles=best_principles, worst_principles=worst_principles)

    word = cvw.verdict_word(verdict_v2, status=status,
                            margin_of_safety_pct=mos, required_mos_pct=req)

    block = cvw.render_structured_block(
        verdict_v2=verdict_v2, status=status, conviction=conviction,
        margin_of_safety_pct=mos, required_mos_pct=req,
        best=syn["best"], worst=syn["worst"],
        best_slugs=syn["best_slugs"], worst_slugs=syn["worst_slugs"])

    parsed = cvw.parse_structured_block("## One-line thesis\n\n" + block)
    rendered = cvw.render_col_n(parsed)

    # union of cited slugs goes into frontmatter cites_principles (deduped)
    all_slugs = list(dict.fromkeys(syn["best_slugs"] + syn["worst_slugs"]))

    needs_review = []
    if syn["best"] == cvw.NEEDS_REVIEW:
        needs_review.append("best")
    if syn["worst"] == cvw.NEEDS_REVIEW:
        needs_review.append("worst")

    record = {
        "ticker": ticker,
        "company": company,
        "verdict_word": word,
        "verdict_v2": verdict_v2,
        "conviction": conviction,
        "best": syn["best"],
        "worst": syn["worst"],
        "best_slugs": syn["best_slugs"],
        "worst_slugs": syn["worst_slugs"],
        "needs_review": needs_review,
        "rendered_col_n": rendered,
        "rendered_len": len(rendered),
        "structured_block": block,
        "brain_model": model,
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    if apply:
        new_text = patch_thesis_and_cites(fp, text, block, all_slugs)
        fp.write_text(new_text, encoding="utf-8")
        record["written"] = str(fp)
    else:
        # dry-run: still compute the would-be patch so HEAD_LIMIT is exercised
        patch_thesis_and_cites(fp, text, block, all_slugs)
        record["written"] = None

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{ticker}.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return record


def _print_record(rec: dict, *, dry: bool) -> None:
    print("=" * 72)
    print(f"{rec['ticker']}  ({rec['company']})   model={rec['brain_model']}"
          + ("   [DRY-RUN]" if dry else "   [WRITTEN]"))
    print("-" * 72)
    print(rec["structured_block"])
    print("-" * 72)
    print(f"col-N ({rec['rendered_len']} chars): {rec['rendered_col_n']}")
    if rec["needs_review"]:
        print(f"  ⚠ NEEDS_REVIEW: {rec['needs_review']} (no grounding principle)")
    print()


# ---------------------------------------------------------------------------
# Self-test (offline; no network, no vault write) — uses an injected fake brain+LLM
# ---------------------------------------------------------------------------

def _test() -> int:
    import shutil
    import tempfile

    print("=" * 64)
    print("77_synthesize_dashboard_why.py --test (offline fixture)")
    print("=" * 64)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    tmp = Path(tempfile.mkdtemp(prefix="syn77_test_"))
    fp = tmp / "TST.md"
    fp.write_text(
        "---\n"
        "note_type: dossier\nticker: TST\ncompany: Test Compounder Ltd\n"
        "brain_model: consumer-brand\nverdict_v2: WATCH\nconviction_level: 4\n"
        "status: owned\nmargin_of_safety_pct: 22.8\nrequired_mos_pct: 15\n"
        "iv_base: 482\n"
        "kill_criteria:\n"
        '  - "ROCE falls below cost of capital for two years."\n'
        '  - "Brand share erodes structurally."\n'
        "cites_principles:\n"
        '  - "[[old-principle]]"\n'
        "---\n\n"
        "## One-line thesis\n\n"
        "Legacy run-on thesis sentence that should be REPLACED by the structured block.\n\n"
        "## Conviction\n\nWide brand-led moat with ~36% ROCE and net cash; pricing power is durable.\n\n"
        "## Margin of safety\n\nTrades ~30% above a generous IV; quality is not the question, price is.\n\n"
        "## What the business actually does\n\nSells branded consumer staples.\n",
        encoding="utf-8")
    fixture = {"TST": (fp, dossier_fm.parse_frontmatter(fp.read_text()),
                       fp.read_text(encoding="utf-8"))}

    # fake brain: returns principles with resolvable-looking slugs per step
    def fake_consult(company, model, step, k=6, corpus="binding"):
        if step == "conviction":
            return {"principles": [
                {"claim": "A great brand creates durable pricing power.",
                 "slug": "pricing-power-from-brand", "citation": "[[pricing-power-from-brand]]"},
                {"claim": "High return on capital signals a moat.",
                 "slug": "return-on-capital", "citation": "[[return-on-capital]]"}]}
        return {"principles": [
            {"claim": "Overpaying for quality destroys returns.",
             "slug": "price-matters-even-for-quality", "citation": "[[price-matters-even-for-quality]]"}]}

    # fake LLM: returns grounded clauses citing the supplied slugs
    def fake_chat(messages, temperature=0.1, max_tokens=500):
        return json.dumps({
            "best": "wide brand moat with ~36% ROCE and net cash",
            "best_slugs": ["pricing-power-from-brand", "return-on-capital"],
            "worst": "priced ~30% above a generous IV — price is the risk",
            "worst_slugs": ["price-matters-even-for-quality"],
        })

    rec = synthesize_one("TST", consult_brain=fake_consult, chat=fake_chat,
                         apply=False, dossiers=fixture)
    check("dry-run did NOT write the dossier",
          "Legacy run-on thesis" in fp.read_text())
    check("verdict word maps WATCH->WATCH", rec["verdict_word"] == "WATCH")
    check("best grounded (>=1 slug)", len(rec["best_slugs"]) >= 1)
    check("worst grounded (>=1 slug)", len(rec["worst_slugs"]) >= 1)
    check("no NEEDS_REVIEW when grounded", rec["needs_review"] == [])
    check("rendered col-N <= 320", rec["rendered_len"] <= 320)
    check("col-N has best + worst",
          "✅ best:" in rec["rendered_col_n"] and "⚠️ worst:" in rec["rendered_col_n"])
    check("emitted JSON exists", (OUT_DIR / "TST.json").exists())

    # APPLY mode: structured block replaces legacy; verdict/iv/kill preserved
    rec2 = synthesize_one("TST", consult_brain=fake_consult, chat=fake_chat,
                          apply=True, dossiers=fixture)
    written = fp.read_text()
    check("apply wrote structured block", "**Verdict:** WATCH (WATCH, conviction 4/5)" in written)
    check("apply replaced legacy thesis", "Legacy run-on thesis" not in written)
    check("verdict_v2 preserved", "verdict_v2: WATCH" in written)
    check("conviction preserved", "conviction_level: 4" in written)
    check("iv_base preserved", "iv_base: 482" in written)
    check("kill_criteria preserved (both items)",
          "ROCE falls below cost of capital" in written and "Brand share erodes" in written)
    check("cites_principles updated to grounded slugs",
          "pricing-power-from-brand" in written and "old-principle" not in written)
    fm2 = dossier_fm.parse_frontmatter(written)
    check("verdict_word still WATCH after apply", rec2["verdict_word"] == "WATCH")

    # NEEDS_REVIEW path: brain returns no usable principle for worst
    def empty_worst_consult(company, model, step, k=6, corpus="binding"):
        if step == "conviction":
            return {"principles": [
                {"claim": "Moat.", "slug": "return-on-capital", "citation": "x"}]}
        return {"principles": []}   # no worst grounding

    def chat_tries_worst(messages, temperature=0.1, max_tokens=500):
        # model obeys rule 3: no principle -> NEEDS_REVIEW
        return json.dumps({"best": "durable moat", "best_slugs": ["return-on-capital"],
                           "worst": "NEEDS_REVIEW", "worst_slugs": []})

    fixture2 = {"TST": (fp, dossier_fm.parse_frontmatter(fp.read_text()),
                        fp.read_text(encoding="utf-8"))}
    rec3 = synthesize_one("TST", consult_brain=empty_worst_consult, chat=chat_tries_worst,
                          apply=False, dossiers=fixture2)
    check("worst -> NEEDS_REVIEW when ungrounded", "worst" in rec3["needs_review"])
    check("NEEDS_REVIEW clause surfaced verbatim (not fabricated)",
          rec3["worst"] == cvw.NEEDS_REVIEW)

    # anti-fabrication: model returns a slug NOT in the supplied set -> dropped -> NEEDS_REVIEW
    def chat_hallucinates(messages, temperature=0.1, max_tokens=500):
        return json.dumps({"best": "made-up greatness", "best_slugs": ["totally-invented-slug"],
                           "worst": "real risk", "worst_slugs": ["price-matters-even-for-quality"]})
    rec4 = synthesize_one("TST", consult_brain=fake_consult, chat=chat_hallucinates,
                          apply=False, dossiers=fixture2)
    check("hallucinated slug dropped -> best NEEDS_REVIEW",
          "best" in rec4["needs_review"] and rec4["best_slugs"] == [])

    shutil.rmtree(tmp, ignore_errors=True)
    print("=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64)
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Synthesize RAG-grounded col-N quick-reads (MAKER).")
    ap.add_argument("--ticker", help="single ticker; omit to run all dossiers")
    ap.add_argument("--tickers", help="comma-separated list of tickers")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true",
                   help="compute + emit JSON + print, do NOT write the dossier (DEFAULT)")
    g.add_argument("--apply", action="store_true", help="write the structured block to the dossier")
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args(argv)

    if args.test:
        return _test()

    apply = bool(args.apply)        # default: dry-run
    dry = not apply

    cb = _load("consult_brain", "32_consult_brain.py")
    import azure_llm

    alld = dossier_fm.load_all_dossiers()
    if args.ticker:
        targets = [args.ticker]
    elif args.tickers:
        targets = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    else:
        targets = sorted(alld)

    n_ok = 0
    n_nr = 0
    for tk in targets:
        try:
            rec = synthesize_one(tk, consult_brain=cb.consult_brain, chat=azure_llm.chat,
                                 apply=apply, dossiers=alld)
        except Exception as exc:  # noqa: BLE001
            print(f"[skip] {tk}: {exc}", file=sys.stderr)
            continue
        _print_record(rec, dry=dry)
        n_ok += 1
        if rec["needs_review"]:
            n_nr += 1

    print(f"\nsynthesized {n_ok} ticker(s); {n_nr} with a NEEDS_REVIEW clause; "
          f"mode={'DRY-RUN' if dry else 'APPLY'}")
    print(f"JSON -> {OUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
