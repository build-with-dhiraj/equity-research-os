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

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import argparse
import importlib.util
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
OUT_DIR = PORTFOLIO_DIR
LEDGER = REPO_ROOT / "data" / "state" / "upgrade_progress.json"

sys.path.insert(0, str(SCRIPT_DIR))

import dossier_fm
import coln_verdict_word as cvw
import coln_news_segment as cns         # Phase 2: latest-material-event 📰 segment (read-only)
import coln_board_align as cba          # Phase 3: deterministic board-alignment contract
import coln_director_panel as cdp       # Phase 3: 3-director panel for unvoted names
from apply_head_window_grade import (
    HEAD_LIMIT,
    _patch_one_line_thesis,
    _fm_to_yaml,
    _extract_raw_block,
    _preserved_blocks,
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
# NOTE: matched by _section as a case-insensitive PREFIX, tolerating an optional
# leading section number (e.g. "## 2. Moat (quality gate)"). So "Moat" also
# matches "## 2. Moat …", and "What the business actually does" matches
# "## What the business actually does (in plain terms)". The watchlist dossiers
# use two extra templates (numbered v2 stages + the "6-filter walk-through" prose)
# that the original held-only set did not, so those headings are added here.
_BEST_HEADINGS = (
    "Conviction", "Moat", "What makes it special", "Quality",
    "Why own it", "Competitive advantage", "What the business actually does",
    "The business", "Business", "Owner earnings", "Owner-earnings",
    # watchlist-template substrate (numbered v2 stage + prose templates)
    "The 6-filter walk-through", "Bull case",
    "Management & ownership", "Management & honesty", "Management",
    "Capital allocation", "Capital Allocation",
)
# Headings that carry the WORST (risk / overpricing / kill) story.
_WORST_HEADINGS = (
    "Margin of safety", "Inversion", "What would make me NOT own it",
    "Risks", "What could go wrong", "Bear case", "Kill criteria",
    "Why not", "Valuation",
    # watchlist-template substrate: the price/IV story and the red-flag/forensic story
    "Intrinsic value", "Price vs value",
    "Red flags", "Comment-thread red flags", "Comment-thread / disconfirming red flags",
    "Governance / Forensic Screen", "Forensic verdict", "Honesty flags",
    "Sell logic", "Sell /",
)


def _section(body: str, heading: str) -> str:
    """Return the prose under a `## <heading>` section (until the next ## / EOF).

    Matches the heading as a case-insensitive PREFIX and tolerates an optional
    leading section number ("## 2. Moat …", "## 6. Margin of safety & buy-below …")
    so the numbered v2 dossier template is recognised the same as the prose one."""
    pat = rf"##\s+(?:\d+[.)]?\s*)?{re.escape(heading)}[^\n]*\n+([\s\S]*?)(?=\n##\s|\Z)"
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
# Phase 3 — price-driven WORST detection (faithfulness fix)
# ---------------------------------------------------------------------------

def _filter_status(fm: dict, *keys: str) -> str | None:
    """First present filter value among `keys`, lowercased (or None)."""
    for k in keys:
        v = fm.get(k)
        if v is not None and str(v).strip() != "":
            return str(v).strip().lower()
    return None


def is_price_driven_worst(fm: dict, mos, req) -> bool:
    """True when a name's WATCH/AVOID is driven by PRICE/VALUATION, not business
    quality — so the WORST clause should call out OVERVALUATION, not a secondary
    business risk.

    Condition (all must hold):
      * the margin-of-safety filter and/or the opportunity-cost filter FAIL
        (filter_5_margin_of_safety / filter_6_opportunity_cost), AND
      * the core quality/moat filters PASS — i.e. the business is NOT the problem
        (moat passes AND owner-earnings/quality is not itself failing), AND
      * MoS is MATERIALLY below required MoS (a real price gap, not a rounding miss).

    This deliberately EXCLUDES names where moat/quality also fail (e.g. AWL: moat
    fail; ETERNAL: moat partial + owner-earnings fail) — there the business IS
    (part of) the worst, so we don't force a price narrative onto it."""
    f5 = _filter_status(fm, "filter_5_margin_of_safety")
    f6 = _filter_status(fm, "filter_6_opportunity_cost")
    price_filter_fails = (f5 == "fail") or (f6 == "fail")
    if not price_filter_fails:
        return False

    # moat must PASS (not fail, not partial) — the moat is intact
    moat = _filter_status(fm, "filter_2_moat", "filter_2_moat_pricing_power")
    if moat != "pass":
        return False

    # owner-earnings / quality must NOT be failing (pass or partial is fine — the
    # franchise economics are not the binding problem)
    oe = _filter_status(fm, "filter_3_owner_earnings", "filter_3_management",
                        "filter_4_quality")
    if oe == "fail":
        return False

    # the price gap must be material: MoS meaningfully short of required MoS
    m = cvw._to_float(mos)
    r = cvw._to_float(req)
    if m is None or r is None:
        return False
    # "materially below" = at least 5 percentage points short of the required MoS
    return m < (r - 5.0)


# A standing fallback margin-of-safety / price-discipline principle slug for the
# price-driven worst clause. Used ONLY if the inversion consult surfaces no
# price/valuation principle of its own AND this slug genuinely resolves in the
# vault (verified by the maker before use — never fabricated). Buffett/Graham
# margin-of-safety is the canonical price-discipline principle.
_PRICE_DISCIPLINE_CANDIDATES = (
    "margin-of-safety",
    "price-is-what-you-pay-value-is-what-you-get",
    "margin-of-safety-essential-in-utility-and-investment-decisions",
    "be-fearful-when-others-are-greedy",
    "avoid-overpaying-even-for-quality",
)
# keywords that mark a returned principle as price/valuation-relevant
_PRICE_PRINCIPLE_RE = re.compile(
    r"\b(margin of safety|overpay|overvalu|over.?priced|price you pay|"
    r"intrinsic value|valuation|too expensive|pay up|rich (price|valuation)|"
    r"discount to|fair value|cheap)\b",
    re.I,
)


# ---------------------------------------------------------------------------
# Brain grounding
# ---------------------------------------------------------------------------

def _ground(consult_brain, company: str, model: str, step: str, k: int = 6) -> list[dict]:
    """Return the binding brain's cited principles for one angle (best/worst)."""
    try:
        res = consult_brain(company, model, step, k=k, corpus="binding-desk")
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


def _slug_resolves(slug: str) -> bool:
    """True if `slug` names a real vault note file (belt-and-suspenders before we
    offer a fallback price-discipline principle for grounding). NEVER fabricate a
    cite — a fallback slug is only usable if it genuinely resolves on disk."""
    s = (slug or "").strip("[]").split("|")[0].strip()
    if not s:
        return False
    vault = REPO_ROOT / "vault"
    try:
        return any(vault.rglob(f"{s}.md"))
    except OSError:
        return False


def _has_price_principle(principles: list[dict]) -> bool:
    """Does the worst-principle set already carry a price/valuation principle?"""
    return any(_PRICE_PRINCIPLE_RE.search(p.get("claim", "") or "")
               or _PRICE_PRINCIPLE_RE.search(p.get("slug", "") or "")
               for p in principles)


def ensure_price_principle(worst_principles: list[dict],
                           consult_brain, company: str, model: str) -> list[dict]:
    """For a PRICE-DRIVEN name, make sure a margin-of-safety / price-discipline
    principle is available to ground the WORST clause — so the model can phrase
    'priced above intrinsic value' and still cite a real vault slug.

    Order of preference (all grounded, never fabricated):
      1. a price/valuation principle the inversion consult already returned;
      2. a margin-of-safety re-consult (step='sizing'/'inversion' bias) that
         surfaces one;
      3. a known price-discipline slug that genuinely RESOLVES on disk.
    If none can be found, we return the set unchanged — the clause then either
    grounds on whatever exists or becomes NEEDS_REVIEW (the maker never invents)."""
    if _has_price_principle(worst_principles):
        return worst_principles

    # (2) a focused re-consult for a price-discipline principle
    for step in ("sizing", "inversion"):
        try:
            extra = _ground(consult_brain, company, model, step)
        except Exception:  # noqa: BLE001
            extra = []
        for p in extra:
            if (_PRICE_PRINCIPLE_RE.search(p.get("claim", "") or "")
                    or _PRICE_PRINCIPLE_RE.search(p.get("slug", "") or "")):
                return worst_principles + [p]

    # (3) a guaranteed-on-disk price-discipline fallback
    for cand in _PRICE_DISCIPLINE_CANDIDATES:
        if _slug_resolves(cand):
            return worst_principles + [{
                "claim": ("Price discipline: do not overpay even for a wonderful "
                          "business — demand a margin of safety to intrinsic value."),
                "slug": cand,
                "citation": f"[[{cand}]]",
                "source_note": None,
            }]
    return worst_principles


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
                    best_principles: list[dict], worst_principles: list[dict],
                    price_driven: bool = False) -> dict:
    """ONE Azure call. Returns {best,best_slugs,worst,worst_slugs}.

    Enforces grounding: any returned slug not in the supplied principle sets is
    dropped; a clause left with no valid slug becomes NEEDS_REVIEW.

    When `price_driven` is True (the dossier's margin-of-safety / opportunity-cost
    filter fails while moat+quality pass), the WORST clause is STEERED to the
    binding reason — OVERVALUATION / 'priced above intrinsic value' — grounded in a
    margin-of-safety price-discipline principle, instead of a secondary business
    risk. The BEST clause is unchanged (still the genuine business strength)."""
    best_slugset = {p["slug"] for p in best_principles}
    worst_slugset = {p["slug"] for p in worst_principles}

    price_directive = ""
    if price_driven:
        price_directive = (
            "\n\nIMPORTANT — THIS NAME'S PROBLEM IS PRICE, NOT THE BUSINESS:\n"
            "The analyst's margin-of-safety / opportunity-cost test FAILS while the "
            "moat and quality tests PASS. The single WORST thing is therefore that "
            "the stock is OVERVALUED — priced above a generous estimate of intrinsic "
            "value, so the margin of safety is inadequate. Write the WORST clause "
            "about OVERVALUATION / price being above intrinsic value (quality is not "
            "the question, price is). Ground it in one of the margin-of-safety / "
            "price-discipline principles in the WORST list. Do NOT make the WORST a "
            "secondary business/product risk for this name."
        )

    user = (
        f"COMPANY: {company}\n"
        f"ANALYST VERDICT: {verdict_v2} (conviction {conviction}/5)\n\n"
        f"DOSSIER EXCERPTS — BEST / QUALITY:\n{best_prose or '(thin)'}\n\n"
        f"DOSSIER EXCERPTS — RISK / DOWNSIDE:\n{worst_prose or '(thin)'}\n\n"
        f"KILL CRITERIA:\n{kill_text or '(none listed)'}\n\n"
        f"PRINCIPLES FOR THE BEST CLAUSE (cite slugs from here):\n"
        f"{_principle_listing(best_principles)}\n\n"
        f"PRINCIPLES FOR THE WORST CLAUSE (cite slugs from here):\n"
        f"{_principle_listing(worst_principles)}"
        f"{price_directive}\n\n"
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

    # preserve every block the flat fm dict cannot round-trip (inline lists +
    # multi-line list blocks such as kill_criteria/tags) verbatim
    preserved = _preserved_blocks(fm_raw, fm)
    body = _patch_one_line_thesis(text[m.end():], thesis_block)
    new_text = "---\n" + _fm_to_yaml(fm, cites, preserved) + "\n---" + body

    # HEAD_LIMIT guard on the edited region (frontmatter + thesis section end).
    tm = re.search(r"## One-line thesis(?:[^\n]*)?\s*\n+[\s\S]*?(?=\n## |\Z)", new_text)
    if tm and tm.end() > HEAD_LIMIT:
        raise ValueError(
            f"{fp.name}: edited head region {tm.end()} > HEAD_LIMIT {HEAD_LIMIT}")
    return new_text


# ---------------------------------------------------------------------------
# Phase 3 — board-alignment orchestration (consensus first, panel for new names)
# ---------------------------------------------------------------------------

def _board_check(ticker: str, verdict_word: str, *, fm: dict, model: str,
                 mos, conviction: int, verdict_v2: str, company: str,
                 board: dict[str, dict] | None = None,
                 panel_runner=None) -> dict:
    """Resolve board alignment for ONE ticker.

    1. If the democratic board has a consensus row for the ticker, check the
       verdict word against it (coln_board_align.board_aligned).
    2. Otherwise (no prior vote) run the cheap 3-director panel
       (coln_director_panel.run_panel) and check against its directive.

    Returns {aligned, board_basis, source, directive}. `board` and `panel_runner`
    are injectable for the offline self-test (no board file / no LanceDB)."""
    bmap = board if board is not None else cba.load_board()
    res = cba.board_aligned(ticker, verdict_word, bmap)
    if res["has_decision"]:
        return {
            "aligned": bool(res["aligned"]),
            "board_basis": res["board_basis"],
            "source": "democratic_board",
            "directive": res["directive"],
        }

    # No board row -> 3-director panel.
    runner = panel_runner if panel_runner is not None else cdp.run_panel
    try:
        pan = runner(
            ticker, verdict_word, company=company, brain_model=model,
            verdict_v2=verdict_v2, conviction=conviction,
            mos_pct=cvw._to_float(mos))
    except Exception as exc:  # noqa: BLE001
        # panel infra unavailable -> do NOT fabricate alignment; mark aligned True
        # only because we cannot refute (NEUTRAL semantics) but record the failure.
        print(f"  [warn] 3-director panel failed for {ticker}: {exc}", file=sys.stderr)
        return {
            "aligned": True,
            "board_basis": f"3-director panel unavailable ({exc}); no contradiction asserted",
            "source": "panel_unavailable",
            "directive": cba.NEUTRAL,
        }
    return {
        "aligned": bool(pan["aligned"]),
        "board_basis": pan["board_basis"],
        "source": "director_panel",
        "directive": pan["directive"],
    }


# ---------------------------------------------------------------------------
# Per-ticker synthesis
# ---------------------------------------------------------------------------

def synthesize_one(ticker: str, *, consult_brain, chat, apply: bool,
                   dossiers: dict | None = None,
                   board: dict[str, dict] | None = None,
                   panel_runner=None,
                   out_dir: Path | None = None,
                   news_polish: bool = False,
                   news_fn=None) -> dict:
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

    # Phase 2 — latest material-event 📰 segment (DISPLAY only; never re-grades, never
    # changes a verdict). Read-only against the event-index. Default polish=False:
    # the deterministic clause is the shipping path. Degrade-safe: ANY failure ->
    # news=None (synthesis must never break because of news).
    news_seg = None      # (date, clause) for the renderers, or None
    news_event = None    # the JSON record, or None
    try:
        _news_call = news_fn if news_fn is not None else cns.news_segment
        _ns = _news_call(ticker, polish=news_polish,
                         chat=(chat if news_polish else None))
        if _ns is not None:
            _date, _clause, _meta = _ns
            news_seg = (_date, _clause)
            news_event = {
                "date": _date,
                "text": _clause,
                "event_id": _meta.get("event_id"),
                "event_type": _meta.get("event_type"),
                "severity": _meta.get("severity"),
                "polished": _meta.get("polished", False),
            }
    except Exception as exc:  # noqa: BLE001 — news must never abort synthesis
        print(f"  [warn] news segment failed for {ticker}: {exc}", file=sys.stderr)
        news_seg = None
        news_event = None

    # Phase 3 — price-driven WORST: when MoS/opportunity-cost fail but moat+quality
    # pass, the binding worst reason is OVERVALUATION. Steer the clause AND make a
    # margin-of-safety price-discipline principle available to ground it.
    price_driven = is_price_driven_worst(fm, mos, req)
    if price_driven:
        worst_principles = ensure_price_principle(
            worst_principles, consult_brain, company, model)

    syn = _synthesize_llm(
        chat, company=company, verdict_v2=verdict_v2, conviction=conviction,
        best_prose=best_prose, worst_prose=worst_prose, kill_text=kill_text,
        best_principles=best_principles, worst_principles=worst_principles,
        price_driven=price_driven)

    word = cvw.verdict_word(verdict_v2, status=status,
                            margin_of_safety_pct=mos, required_mos_pct=req)

    block = cvw.render_structured_block(
        verdict_v2=verdict_v2, status=status, conviction=conviction,
        margin_of_safety_pct=mos, required_mos_pct=req,
        best=syn["best"], worst=syn["worst"],
        best_slugs=syn["best_slugs"], worst_slugs=syn["worst_slugs"],
        news=news_seg)

    # The parsed block carries news_date/news_text, so render_col_n(parsed) emits the
    # 📰 segment automatically. Pass news= explicitly too as a belt-and-suspenders so
    # the col-N carries it even if the block omitted the line (e.g. empty clause).
    parsed = cvw.parse_structured_block("## One-line thesis\n\n" + block)
    rendered = cvw.render_col_n(parsed, news=news_seg)

    # union of cited slugs goes into frontmatter cites_principles (deduped)
    all_slugs = list(dict.fromkeys(syn["best_slugs"] + syn["worst_slugs"]))

    needs_review = []
    if syn["best"] == cvw.NEEDS_REVIEW:
        needs_review.append("best")
    if syn["worst"] == cvw.NEEDS_REVIEW:
        needs_review.append("worst")

    # Phase 3 — board-alignment check (lightweight): the verdict WORD must not
    # contradict the democratic-board consensus; unvoted names get a 3-director
    # panel. A contradiction -> board_aligned False -> 78 routes to NEEDS_REVIEW.
    board_res = _board_check(
        ticker, word, fm=fm, model=model, mos=mos, conviction=conviction,
        verdict_v2=verdict_v2, company=company, board=board,
        panel_runner=panel_runner)
    if not board_res["aligned"]:
        needs_review.append("board")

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
        "news_event": news_event,        # Phase 2: latest material event, else None
        "price_driven_worst": price_driven,
        "board_aligned": board_res["aligned"],
        "board_basis": board_res["board_basis"],
        "board_source": board_res["source"],
        "board_directive": board_res["directive"],
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    # HEAD_LIMIT handling: a handful of dossiers carry a large `[!warning] Dossier
    # snapshot` callout between the frontmatter and `## One-line thesis`, so the head
    # region (frontmatter → end-of-thesis) is already near the limit and inserting the
    # block tips it over. The synthesis itself is valid (best/worst grounded) — only the
    # in-dossier block write is capped by the L1 head-window invariant. We MUST NOT
    # weaken that invariant, so we DON'T write the block; but we STILL emit the JSON so
    # the col-N deliverable publishes from the valid synthesis (79 reads rendered_col_n,
    # not the dossier block). The legacy prose thesis stays in the dossier.
    record["head_overflow"] = False
    try:
        if apply:
            new_text = patch_thesis_and_cites(fp, text, block, all_slugs)
            fp.write_text(new_text, encoding="utf-8")
            record["written"] = str(fp)
        else:
            # dry-run: still compute the would-be patch so HEAD_LIMIT is exercised
            patch_thesis_and_cites(fp, text, block, all_slugs)
            record["written"] = None
    except ValueError as exc:
        if "HEAD_LIMIT" not in str(exc):
            raise  # a real structural error (e.g. no frontmatter) — do not swallow
        record["head_overflow"] = True
        record["head_overflow_detail"] = str(exc)
        record["written"] = None
        print(f"  [head-overflow] {ticker}: dossier block NOT written "
              f"({exc}); col-N JSON still emitted from valid synthesis.",
              file=sys.stderr)

    target_dir = out_dir if out_dir is not None else OUT_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / f"{ticker}.json").write_text(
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
    ne = rec.get("news_event")
    if ne:
        print(f"  📰 news: {ne['date']} — {ne['text']}  "
              f"[{ne['event_type']}/{ne['severity']}"
              f"{', polished' if ne.get('polished') else ''}]")
    if rec.get("price_driven_worst"):
        print("  price-driven WORST: ON (MoS/opportunity-cost fail, moat+quality pass "
              "→ worst = overvaluation)")
    ba = rec.get("board_aligned")
    flag = "✅ aligned" if ba else "❌ CONTRADICTS BOARD"
    print(f"  board: {flag}  [{rec.get('board_source')}] {rec.get('board_basis')}")
    if rec["needs_review"]:
        print(f"  ⚠ NEEDS_REVIEW: {rec['needs_review']}")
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

    # Phase 3: keep the board gate OFFLINE in every existing test — inject an empty
    # board (so it falls to the panel) and a fake panel runner that always aligns
    # (NEUTRAL). Board-gate behaviour gets its own dedicated tests below.
    _empty_board: dict[str, dict] = {}

    def _panel_neutral(ticker, verdict_word, **kw):
        return {"aligned": True, "directive": cba.NEUTRAL,
                "reason": "fake neutral panel", "board_basis": "fake 3-director panel (neutral)",
                "ballots": ["Charlie Munger=ABSTAIN"]}

    rec = synthesize_one("TST", consult_brain=fake_consult, chat=fake_chat,
                         apply=False, dossiers=fixture,
                         board=_empty_board, panel_runner=_panel_neutral,
                         out_dir=tmp)
    check("dry-run did NOT write the dossier",
          "Legacy run-on thesis" in fp.read_text())
    check("verdict word maps WATCH->WATCH", rec["verdict_word"] == "WATCH")
    check("best grounded (>=1 slug)", len(rec["best_slugs"]) >= 1)
    check("worst grounded (>=1 slug)", len(rec["worst_slugs"]) >= 1)
    check("no NEEDS_REVIEW when grounded", rec["needs_review"] == [])
    check("rendered col-N <= 320", rec["rendered_len"] <= 320)
    check("col-N has best + worst",
          "✅ best:" in rec["rendered_col_n"] and "⚠️ worst:" in rec["rendered_col_n"])
    check("emitted JSON exists", (tmp / "TST.json").exists())

    # APPLY mode: structured block replaces legacy; verdict/iv/kill preserved
    rec2 = synthesize_one("TST", consult_brain=fake_consult, chat=fake_chat,
                          apply=True, dossiers=fixture,
                          board=_empty_board, panel_runner=_panel_neutral,
                          out_dir=tmp)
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
                          apply=False, dossiers=fixture2,
                          board=_empty_board, panel_runner=_panel_neutral,
                          out_dir=tmp)
    check("worst -> NEEDS_REVIEW when ungrounded", "worst" in rec3["needs_review"])
    check("NEEDS_REVIEW clause surfaced verbatim (not fabricated)",
          rec3["worst"] == cvw.NEEDS_REVIEW)

    # anti-fabrication: model returns a slug NOT in the supplied set -> dropped -> NEEDS_REVIEW
    def chat_hallucinates(messages, temperature=0.1, max_tokens=500):
        return json.dumps({"best": "made-up greatness", "best_slugs": ["totally-invented-slug"],
                           "worst": "real risk", "worst_slugs": ["price-matters-even-for-quality"]})
    rec4 = synthesize_one("TST", consult_brain=fake_consult, chat=chat_hallucinates,
                          apply=False, dossiers=fixture2,
                          board=_empty_board, panel_runner=_panel_neutral,
                          out_dir=tmp)
    check("hallucinated slug dropped -> best NEEDS_REVIEW",
          "best" in rec4["needs_review"] and rec4["best_slugs"] == [])

    # -----------------------------------------------------------------------
    # Phase 3a — price-driven WORST refinement
    # -----------------------------------------------------------------------
    # A price-driven fixture: MoS far below required, moat+owner-earnings PASS,
    # opportunity-cost FAILS. is_price_driven_worst must fire; the price directive
    # must steer the worst to overvaluation and ground it on a price-discipline slug.
    pd_fp = tmp / "PRD.md"
    pd_fp.write_text(
        "---\nnote_type: dossier\nticker: PRD\ncompany: Priced Rich Ltd\n"
        "brain_model: consumer-brand\nverdict_v2: AVOID\nverdict: AVOID\n"
        "conviction_level: 3\nstatus: watch\nmargin_of_safety_pct: -11.2\n"
        "required_mos_pct: 25\niv_base: 720\n"
        "filter_1_circle: pass\nfilter_2_moat: pass\nfilter_3_owner_earnings: pass\n"
        "filter_4_management: partial\nfilter_5_margin_of_safety: fail\n"
        "filter_6_opportunity_cost: fail\n---\n\n"
        "## One-line thesis\n\nlegacy\n\n"
        "## Conviction\n\nWide brand moat, strong ROCE, durable pricing power.\n\n"
        "## Margin of safety\n\nTrades ~30% above a generous IV.\n",
        encoding="utf-8")
    pd_fix = {"PRD": (pd_fp, dossier_fm.parse_frontmatter(pd_fp.read_text()),
                      pd_fp.read_text())}
    pd_fm = dossier_fm.parse_frontmatter(pd_fp.read_text())
    check("is_price_driven_worst fires (MoS fail, moat+OE pass, MoS<<req)",
          is_price_driven_worst(pd_fm, -11.2, 25) is True)

    # the brain returns NO inherently-price principle on inversion; ensure_price_principle
    # must inject a price-discipline one via the sizing re-consult so the clause grounds.
    def pd_consult(company, model, step, k=6, corpus="binding"):
        if step == "conviction":
            return {"principles": [
                {"claim": "Durable brand pricing power.", "slug": "pricing-power-from-brand",
                 "citation": "x"}]}
        if step == "sizing":
            return {"principles": [
                {"claim": "Demand a margin of safety; never overpay vs intrinsic value.",
                 "slug": "demand-margin-of-safety", "citation": "x"}]}
        return {"principles": [   # inversion: a non-price business risk only
            {"claim": "Distribution execution risk in new categories.",
             "slug": "execution-risk", "citation": "x"}]}

    captured = {}

    def pd_chat(messages, temperature=0.1, max_tokens=500):
        captured["user"] = messages[-1]["content"]
        # a well-behaved model: WORST is overvaluation, cites the price-discipline slug
        return json.dumps({
            "best": "wide brand moat with durable pricing power",
            "best_slugs": ["pricing-power-from-brand"],
            "worst": "priced ~30% above a generous estimate of intrinsic value",
            "worst_slugs": ["demand-margin-of-safety"]})

    rec_pd = synthesize_one("PRD", consult_brain=pd_consult, chat=pd_chat,
                            apply=False, dossiers=pd_fix,
                            board=_empty_board, panel_runner=_panel_neutral,
                            out_dir=tmp)
    check("price-driven flag recorded in JSON", rec_pd.get("price_driven_worst") is True)
    check("price directive sent to the LLM",
          "PRICE, NOT THE BUSINESS" in captured.get("user", ""))
    check("worst clause grounded on a price-discipline slug",
          rec_pd["worst_slugs"] == ["demand-margin-of-safety"])
    check("worst clause is about overvaluation/price (not a business risk)",
          ("intrinsic value" in rec_pd["worst"].lower()
           or "priced" in rec_pd["worst"].lower()))
    check("best clause stays the genuine business strength",
          "moat" in rec_pd["best"].lower())

    # a NON-price-driven name (moat FAILS) must NOT fire the price path
    np_fm = dict(pd_fm); np_fm["filter_2_moat"] = "fail"
    check("moat-fail name is NOT price-driven",
          is_price_driven_worst(np_fm, -11.2, 25) is False)
    # an in-the-money name (MoS >= req) must NOT fire even with a price filter quirk
    check("cheap name (MoS>=req) is NOT price-driven",
          is_price_driven_worst(pd_fm, 30.0, 25) is False)

    # -----------------------------------------------------------------------
    # Phase 3b — board-alignment gate in the maker emit
    # -----------------------------------------------------------------------
    # Board says EXIT (D_execute). TST's word is WATCH -> aligned, no 'board' in NR.
    exit_board = {"TST": {"ticker": "TST", "tier": "D_execute",
                          "final_ballot": "SELL_100", "action": "SELL",
                          "vote_counts": {"SELL_100": 40, "HOLD": 8}}}
    fixture3 = {"TST": (fp, dossier_fm.parse_frontmatter(fp.read_text()),
                        fp.read_text(encoding="utf-8"))}
    rec_b1 = synthesize_one("TST", consult_brain=fake_consult, chat=fake_chat,
                            apply=False, dossiers=fixture3, board=exit_board,
                            out_dir=tmp)
    check("board EXIT + WATCH -> board_aligned True (no panel needed)",
          rec_b1["board_aligned"] is True and rec_b1["board_source"] == "democratic_board")
    check("aligned name has no 'board' in needs_review",
          "board" not in rec_b1["needs_review"])
    check("board_basis names the consensus tier", "D_execute" in rec_b1["board_basis"])

    # Board says KEEP (D_hold) but the verdict word would be SELL -> contradiction.
    # Build a fixture whose word maps to SELL: AVOID + owned -> SELL.
    sell_fp = tmp / "SELLW.md"
    sell_fp.write_text(
        "---\nnote_type: dossier\nticker: SELLW\ncompany: Sell Word Ltd\n"
        "brain_model: general\nverdict_v2: AVOID\nverdict: AVOID\n"
        "conviction_level: 2\nstatus: owned\nrequired_mos_pct: 40\n---\n\n"
        "## One-line thesis\n\nlegacy\n\n## Conviction\n\nx\n\n## Risks\n\ny\n",
        encoding="utf-8")
    sell_fix = {"SELLW": (sell_fp, dossier_fm.parse_frontmatter(sell_fp.read_text()),
                          sell_fp.read_text())}
    keep_board = {"SELLW": {"ticker": "SELLW", "tier": "D_hold",
                            "final_ballot": "HOLD", "action": "HOLD",
                            "vote_counts": {"HOLD": 45, "SELL_100": 5}}}

    def any_chat(messages, temperature=0.1, max_tokens=500):
        return json.dumps({"best": "ok moat", "best_slugs": ["return-on-capital"],
                           "worst": "ok risk", "worst_slugs": ["return-on-capital"]})

    def any_consult(company, model, step, k=6, corpus="binding"):
        return {"principles": [{"claim": "x", "slug": "return-on-capital", "citation": "y"}]}

    rec_b2 = synthesize_one("SELLW", consult_brain=any_consult, chat=any_chat,
                            apply=False, dossiers=sell_fix, board=keep_board,
                            out_dir=tmp)
    check("verdict word maps AVOID/owned -> SELL", rec_b2["verdict_word"] == "SELL")
    check("board KEEP + SELL -> board_aligned False (contradiction)",
          rec_b2["board_aligned"] is False)
    check("contradiction routes 'board' into needs_review",
          "board" in rec_b2["needs_review"])

    # Unvoted name -> 3-director panel; injected panel that CONTRADICTS the word.
    def _panel_contradict(ticker, verdict_word, **kw):
        return {"aligned": False, "directive": cba.EXIT,
                "reason": "panel says exit but word is buy",
                "board_basis": "fake panel EXIT contradiction",
                "ballots": ["Charlie Munger=SELL_100"]}

    fixture4 = {"TST": (fp, dossier_fm.parse_frontmatter(fp.read_text()),
                        fp.read_text(encoding="utf-8"))}
    rec_b3 = synthesize_one("TST", consult_brain=fake_consult, chat=fake_chat,
                            apply=False, dossiers=fixture4, board={},
                            panel_runner=_panel_contradict, out_dir=tmp)
    check("unvoted name uses the director_panel source",
          rec_b3["board_source"] == "director_panel")
    check("panel contradiction -> board_aligned False + NR",
          rec_b3["board_aligned"] is False and "board" in rec_b3["needs_review"])

    # -----------------------------------------------------------------------
    # Phase 2 — news segment wired into synthesis (injected fake news_fn)
    # -----------------------------------------------------------------------
    # (1) a fixture ticker WITH a material event -> news_event recorded AND col-N
    #     carries the 📰 segment, while the grade is untouched.
    def _news_present(ticker, *, polish=False, chat=None):
        return ("2026-05-26", "secures major defence order",
                {"event_id": "TST|2026-05-26|hl", "event_type": "DEAL",
                 "severity": "MATERIAL", "headline": "TST Secures Major Defence Orders",
                 "source": "indmoney", "polished": False})

    fixture_news = {"TST": (fp, dossier_fm.parse_frontmatter(fp.read_text()),
                            fp.read_text(encoding="utf-8"))}
    rec_n1 = synthesize_one("TST", consult_brain=fake_consult, chat=fake_chat,
                            apply=False, dossiers=fixture_news,
                            board=_empty_board, panel_runner=_panel_neutral,
                            news_fn=_news_present, out_dir=tmp)
    check("news_event recorded when an event exists",
          rec_n1.get("news_event") is not None
          and rec_n1["news_event"]["date"] == "2026-05-26"
          and rec_n1["news_event"]["event_type"] == "DEAL")
    check("rendered col-N carries the 📰 segment", "📰" in rec_n1["rendered_col_n"])
    check("📰 segment shows the dated clause",
          "📰 2026-05-26: secures major defence order" in rec_n1["rendered_col_n"])
    check("structured_block carries the **News:** line",
          "**News:** 2026-05-26 — secures major defence order" in rec_n1["structured_block"])
    check("verdict word UNCHANGED by news (still WATCH first)",
          rec_n1["verdict_word"] == "WATCH"
          and rec_n1["rendered_col_n"].startswith("WATCH · "))
    check("news did not add a NEEDS_REVIEW", rec_n1["needs_review"] == [])
    check("col-N still within 320 with news", rec_n1["rendered_len"] <= 320)

    # (2) a fixture with NO material event -> news_event null AND no 📰 (regression:
    #     best/worst-only behaviour preserved).
    def _news_none(ticker, *, polish=False, chat=None):
        return None

    fixture_nonews = {"TST": (fp, dossier_fm.parse_frontmatter(fp.read_text()),
                              fp.read_text(encoding="utf-8"))}
    rec_n2 = synthesize_one("TST", consult_brain=fake_consult, chat=fake_chat,
                            apply=False, dossiers=fixture_nonews,
                            board=_empty_board, panel_runner=_panel_neutral,
                            news_fn=_news_none, out_dir=tmp)
    check("news_event is null when no event", rec_n2.get("news_event") is None)
    check("no 📰 in col-N when no event", "📰" not in rec_n2["rendered_col_n"])
    check("no **News:** line when no event", "**News:**" not in rec_n2["structured_block"])
    check("best/worst-only col-N preserved (has best + worst)",
          "✅ best:" in rec_n2["rendered_col_n"] and "⚠️ worst:" in rec_n2["rendered_col_n"])

    # (3) degrade-safe: a news_fn that RAISES must not abort synthesis -> news null.
    def _news_raises(ticker, *, polish=False, chat=None):
        raise RuntimeError("event index unavailable")

    fixture_newserr = {"TST": (fp, dossier_fm.parse_frontmatter(fp.read_text()),
                               fp.read_text(encoding="utf-8"))}
    rec_n3 = synthesize_one("TST", consult_brain=fake_consult, chat=fake_chat,
                            apply=False, dossiers=fixture_newserr,
                            board=_empty_board, panel_runner=_panel_neutral,
                            news_fn=_news_raises, out_dir=tmp)
    check("news_fn raising degrades to news_event null (synthesis survives)",
          rec_n3.get("news_event") is None and "📰" not in rec_n3["rendered_col_n"])

    shutil.rmtree(tmp, ignore_errors=True)
    print("=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64)
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# Resumability — skip-if-cached + ledger cursor (built for the 5-hour reset)
# ---------------------------------------------------------------------------

def _has_current_artifact(ticker: str, out_dir: Path) -> bool:
    """True if a parseable why_synthesis/<T>.json already exists for this ticker.

    Per-ticker cache: a re-run skips any ticker that already has its artifact (the
    `--skip-done` default), so an interruption (the 5-hour usage-limit reset WILL
    happen) loses at most the single in-flight ticker's LLM call, never the batch.
    `--force` overrides this. A file that exists but is corrupt is NOT counted as
    done (we re-synthesize it)."""
    fp = out_dir / f"{ticker}.json"
    if not fp.exists():
        return False
    try:
        json.loads(fp.read_text(encoding="utf-8"))
        return True
    except (json.JSONDecodeError, OSError):
        return False


def _update_ledger_cursor(ticker: str, *, phase_id: int = 1) -> None:
    """Best-effort: record the last completed ticker in the durable progress ledger
    (data/state/upgrade_progress.json phases[phase_id].cursor). Survives a same-machine
    usage-limit reset so resume continues from the next pending name. Never raises —
    a ledger write failure must not abort synthesis."""
    try:
        if not LEDGER.exists():
            return
        data = json.loads(LEDGER.read_text(encoding="utf-8"))
        for ph in data.get("phases", []):
            if ph.get("id") == phase_id:
                ph["cursor"] = ticker
                break
        data["updated"] = datetime.now(timezone.utc).date().isoformat()
        LEDGER.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                          encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print(f"  [warn] ledger cursor update failed: {exc}", file=sys.stderr)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Synthesize RAG-grounded col-N quick-reads (MAKER).")
    ap.add_argument("--ticker", help="single ticker; omit to run all dossiers")
    ap.add_argument("--tickers", help="comma-separated list of tickers")
    ap.add_argument("--universe", choices=["all", "sweep"], default="all",
                    help="'all' = every dossier (default); 'sweep' = the ~241 Action "
                         "Dashboard set via held_universe.sweep_tickers() ∩ dossiers")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true",
                   help="compute + emit JSON + print, do NOT write the dossier (DEFAULT)")
    g.add_argument("--apply", action="store_true", help="write the structured block to the dossier")
    sk = ap.add_mutually_exclusive_group()
    sk.add_argument("--skip-done", dest="skip_done", action="store_true", default=True,
                    help="skip tickers that already have a current why_synthesis/<T>.json "
                         "(DEFAULT — per-ticker cache, resumable across the 5-hr reset)")
    sk.add_argument("--force", dest="skip_done", action="store_false",
                    help="re-synthesize even tickers that already have an artifact")
    ap.add_argument("--limit", type=int, default=0,
                    help="cap the number of tickers synthesized this run (0 = no cap); "
                         "use to run a long sweep in durable batches")
    ap.add_argument("--news-polish", dest="news_polish", action="store_true",
                    help="let the LLM refine the 📰 news clause (degrade-safe; default "
                         "OFF — the deterministic clause ships). Best/worst grounding "
                         "is unaffected.")
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args(argv)

    if args.test:
        return _test()

    apply = bool(args.apply)        # default: dry-run
    dry = not apply

    cb = _load("consult_brain", "32_consult_brain.py")
    import azure_llm

    # Load the democratic-board consensus ONCE (Phase 3); empty dict if absent ->
    # every name then falls through to the 3-director panel.
    board = cba.load_board()
    if board:
        print(f"[board] loaded {len(board)} consensus decisions from "
              f"{cba.BOARD_DECISIONS}")
    else:
        print(f"[board] no consensus file at {cba.BOARD_DECISIONS} "
              f"-> all names use the 3-director panel")

    alld = dossier_fm.load_all_dossiers()

    # Resolve the target list.
    if args.ticker:
        targets = [args.ticker.upper()]
    elif args.tickers:
        targets = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    elif args.universe == "sweep":
        import held_universe as hu
        sweep = hu.sweep_tickers()                  # degrade-safe ~241 dashboard ∪ held
        in_universe = sorted(t for t in sweep if t in alld)
        missing_dossier = sorted(sweep - set(alld))
        print(f"[universe] sweep = {len(sweep)} names; {len(in_universe)} have a dossier; "
              f"{len(missing_dossier)} have NO dossier (cannot synthesize) → "
              f"{missing_dossier if missing_dossier else '[]'}")
        targets = in_universe
    else:
        targets = sorted(alld)

    # Per-ticker skip-if-cached (the resumable default). --force re-does them.
    n_total = len(targets)
    if args.skip_done:
        pending = [t for t in targets if not _has_current_artifact(t, OUT_DIR)]
        n_skipped_cached = n_total - len(pending)
        if n_skipped_cached:
            print(f"[skip-done] {n_skipped_cached}/{n_total} target(s) already have a "
                  f"current artifact in {OUT_DIR} → skipping (use --force to re-do)")
        targets = pending
    else:
        n_skipped_cached = 0

    if args.limit and args.limit > 0 and len(targets) > args.limit:
        print(f"[limit] capping this run to {args.limit} of {len(targets)} pending "
              f"ticker(s) (durable batch; re-run to continue)")
        targets = targets[: args.limit]

    print(f"[run] synthesizing {len(targets)} ticker(s); mode="
          f"{'APPLY' if apply else 'DRY-RUN'}")

    n_ok = 0
    n_nr = 0
    n_board_fail = 0
    for tk in targets:
        try:
            rec = synthesize_one(tk, consult_brain=cb.consult_brain, chat=azure_llm.chat,
                                 apply=apply, dossiers=alld, board=board,
                                 news_polish=args.news_polish)
        except Exception as exc:  # noqa: BLE001
            print(f"[skip] {tk}: {exc}", file=sys.stderr)
            continue
        _print_record(rec, dry=dry)
        n_ok += 1
        if rec["needs_review"]:
            n_nr += 1
        if not rec.get("board_aligned"):
            n_board_fail += 1
        # durable resume cursor: record the last completed ticker on APPLY runs so a
        # mid-batch interruption resumes from the next pending name.
        if apply:
            _update_ledger_cursor(tk)

    print(f"\nsynthesized {n_ok} ticker(s); {n_nr} with a NEEDS_REVIEW clause; "
          f"{n_board_fail} contradicting the board; "
          f"{n_skipped_cached} skipped-cached; mode={'DRY-RUN' if dry else 'APPLY'}")
    print(f"JSON -> {OUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
