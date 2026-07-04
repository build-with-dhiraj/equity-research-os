#!/usr/bin/env python3
"""Consult the Munger/Buffett brain for a v2 stock-onboarding pipeline step.

Phase 4 of the brain-densification plan: ONE clean entrypoint the pipeline
calls. Given a stock context (company, business model, optional peer/entity
slugs) and the pipeline step, it returns top-k principles as STRUCTURED, CITED
output — every item carries {claim, path, mentor, source_note,
applies_to_model, applies_to_filter, citation}.

ROUTING (validated in Phase 2 — do not stack scoped+rerank, measured worse):
  * model/entity-scoped call (model != general, or entities given)
        -> ScopedLanceDBBackend ALONE (31_vault_scoped.py), with the scope
           SUPPLIED by the caller via cached_scopes — the pipeline already
           knows the business model and the step's filters, so the Azure
           scope-classifier is bypassed entirely (0 Azure calls, deterministic).
  * generic conceptual call (model == general, no entities)
        -> hybrid + GPT rerank (30_vault_reranker.py), 1 Azure call/question.

QUERY FORMULATION: each pipeline step expands into 2-3 retrieval questions
derived from the stock context (model-aware phrasing — e.g. a bank at
conviction asks about deposit franchise/underwriting culture, a consumer brand
about pricing power/share of mind). Results are merged with RRF and deduped.

OUTPUT HYGIENE: only principle-bearing notes are returned — mentors' atomics,
mentors' raws, and _synthesis notes. Dossiers (circular), MOCs, hubs, _system,
positions and personas are filtered out. Every returned path is verified to
resolve on disk.

CLI:
    32_consult_brain.py --company "Federal Bank" --model bank --step conviction
        [--entities wells-fargo,geico] [--k 8] [--json] [--json-out PATH]

Importable:
    from consult_brain import consult_brain          # via importlib (digit prefix)
    result = consult_brain("Federal Bank", "bank", "conviction")

Read-only on the vault and the index. Nothing here mutates anything.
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
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
VAULT = REPO_ROOT / "vault"
LANCEDB_PATH = VAULT / ".lancedb"
TABLE_NAME = "items"
EMBED_MODEL = "BAAI/bge-small-en-v1.5"

sys.path.insert(0, str(SCRIPT_DIR))

RRF_C = 60  # standard RRF constant for merging the per-question rankings

# PW-24: when the corpus admits desk (binding-desk / blended), fetch this much
# deeper so desk atomics (which carry analyst_role but no applies_to_model, so the
# scoped backend never injects them and they rank ~40+ on pure hybrid) actually
# enter the candidate pool. Desk notes are then scored at a desk-LOCAL rank (see
# the merge) so the most-relevant desk note per question competes near the top —
# still at the 0.9 layer weight, so binding (1.0) stays supreme.
DESK_POOL_FETCH = 200

# ---------------------------------------------------------------------------
# Step -> applies_to_filter mapping (the 7 vault-BINDING pipeline touchpoints)
# ---------------------------------------------------------------------------

STEP_FILTERS: dict[str, list[str]] = {
    "circle":             ["circle"],                                  # Stage 0 understanding gate
    "conviction":         ["moat", "management", "owner-earnings"],    # Stage 3 quality-gated conviction
    "intrinsic-value":    ["owner-earnings", "margin-of-safety"],      # Stage 3 conservative IV range
    "margin-of-safety":   ["margin-of-safety", "opportunity-cost"],    # Stage 3 MoS scaling
    "opportunity-cost":   ["opportunity-cost"],                        # Stage 3 hurdle vs best idea
    "verdict":            ["moat", "circle", "opportunity-cost"],      # Stage 3 reformed 5-tier verdict
    "inversion":          ["moat", "management", "margin-of-safety"],  # Stage 4 disconfirming gate
    # Two desk-aligned steps (mirror conviction/intrinsic-value shape). Each
    # associates an analyst_role so a desk-aware --role/--corpus blended call
    # surfaces the matching desk atomics alongside the binding principles.
    "capital-allocation": ["owner-earnings", "management"],           # reinvestment runway / ROCE vs WACC / buyback discipline
    "sizing":             ["margin-of-safety", "opportunity-cost"],   # position sizing / Kelly / catastrophic-loss caps
}

# Each step's natural analyst_role (used by callers that want a role-aware blend;
# the two desk steps map to their desk role, the rest carry no role association).
STEP_ROLE: dict[str, str] = {
    "capital-allocation": "capital-allocation",
    "sizing":             "sizing",
}
STEP_ALIASES = {
    "understanding": "circle",
    "iv": "intrinsic-value",
    "mos": "margin-of-safety",
    "oc": "opportunity-cost",
}

MODELS = ["bank", "insurance", "consumer-brand", "commodity-cyclical",
          "utility-psu", "capital-goods", "platform",
          "passive-etf", "commodity-etf", "reit", "invit", "general"]

# ---------------------------------------------------------------------------
# Model-aware query formulation
# ---------------------------------------------------------------------------

MODEL_PHRASE = {
    "bank": "a bank / lending business",
    "insurance": "an insurance business",
    "consumer-brand": "a consumer-brand business",
    "commodity-cyclical": "a commodity / cyclical business",
    "capital-goods": "a capital-goods / industrial business",
    "platform": "a platform / network-effects business",
    "utility-psu": "a regulated utility or government-owned business",
    "passive-etf": "a passive index ETF or fund",
    "commodity-etf": "a commodity ETF (e.g. gold or silver)",
    "reit": "a real-estate investment trust (REIT)",
    "invit": "an infrastructure / real-estate investment trust (InvIT)",
    "general": "a business",
}
MOAT_HINT = {
    "bank": "deposit franchise, low-cost funding, underwriting culture, credit discipline",
    "insurance": "float economics, underwriting discipline, pricing rationality",
    "consumer-brand": "brand strength, pricing power, share of mind, repeat purchase",
    "commodity-cyclical": "lowest-cost-producer position, balance-sheet strength through the cycle",
    "capital-goods": "installed base, service economics, engineering reputation, switching costs",
    "platform": "network effects, switching costs, winner-take-most economics",
    "utility-psu": "regulated returns, monopoly franchise, capital intensity",
    "passive-etf": "lowest expense ratio, tight index tracking, deep liquidity/AUM, sound fund structure, tax efficiency",
    "commodity-etf": "physical backing, lowest expense ratio, liquidity, faithful spot tracking, tax treatment",
    "reit": "asset/lease durability, tenant diversification, lease-expiry staircase, cap-rate lock-in, location/quality, refinancing risk through the cycle",
    "invit": "irreplaceable assets, long non-cancellable contracts with inflation escalators, sponsor governance, regulatory moat, refinancing discipline",
    "general": "durable competitive advantage, pricing power, low-cost position",
}
MGMT_HINT = {
    "bank": "risk appetite, incentive structures, lending discipline, the temptation to grow loans too fast",
    "insurance": "underwriting discipline, willingness to shrink when pricing is soft, reserve honesty",
    "consumer-brand": "brand stewardship, capital allocation of surplus cash, owner-orientation",
    "commodity-cyclical": "capital discipline at the cycle top, cost control, honesty about the cycle",
    "capital-goods": "capital allocation across the order cycle, return discipline on new capacity",
    "platform": "founder incentives, reinvestment discipline, willingness to forgo growth-at-any-price",
    "utility-psu": "alignment with minority shareholders under a government owner, allocation under regulation",
    "passive-etf": "fee discipline, tracking-error control, dividend/distribution handling, fund-house integrity and transparency",
    "commodity-etf": "fee discipline, custody/storage integrity, tracking control, fund-house integrity",
    "reit": "capital allocation (dividend vs acquisition), lease/tenant management, debt management through cycles, distribution sustainability",
    "invit": "sponsor incentives aligned with unitholders, OpEx/capex discipline, distribution sustainability (return-ON vs return-OF capital), refinancing horizon",
    "general": "integrity, owner-orientation, incentives, capital-allocation record",
}


def build_questions(company: str, model: str, step: str) -> list[str]:
    """2-3 retrieval questions per step, phrased from the stock context."""
    phrase = MODEL_PHRASE.get(model, MODEL_PHRASE["general"])
    moat = MOAT_HINT.get(model, MOAT_HINT["general"])
    mgmt = MGMT_HINT.get(model, MGMT_HINT["general"])
    Q: dict[str, list[str]] = {
        "circle": [
            f"Is {phrase} like {company} within my circle of competence — "
            "how do I know whether I truly understand the business?",
            "Why must a business I cannot understand go into the too-hard pile, "
            "no matter how attractive it looks?",
        ],
        "conviction": [
            f"What makes the moat of {phrase} durable — {moat}?",
            f"How should I judge the management of {phrase} — {mgmt}?",
            f"What do returns on capital and owner earnings reveal about whether "
            f"{phrase} is a truly high-quality business?",
        ],
        "intrinsic-value": [
            f"How do I estimate the intrinsic value of {phrase} conservatively — "
            "owner earnings, discount rates, and a range instead of a point estimate?",
            f"Why is false precision dangerous in valuation, and how do I stay "
            f"conservative when projecting {company}'s future?",
        ],
        "margin-of-safety": [
            f"How large a margin of safety do I need before buying {phrase}, "
            "and why must it widen with uncertainty?",
            f"How do I weigh buying {company} against opportunity cost — "
            "the best alternative use of the same dollar?",
            "When is a wonderful business at a fair price better than a fair "
            "business at a wonderful price?",
        ],
        "opportunity-cost": [
            f"How should opportunity cost — my best existing idea — set the hurdle "
            f"for any new investment like {company}?",
            "Why is doing nothing, or buying more of the best idea I already own, "
            "often better than adding a new position?",
        ],
        "verdict": [
            f"What qualifies a business like {phrase} to be held forever, "
            "and what would justify selling it?",
            "Why concentrate in a handful of wonderful businesses and act rarely "
            "instead of building a long buy-list?",
        ],
        "inversion": [
            f"Invert: what could destroy {phrase} — how do moats built on "
            f"{moat} actually erode?",
            "Which psychological biases make an investor overrate a business — "
            "overconfidence, mere association, commitment and consistency?",
            f"What disconfirming evidence should I actively seek before allowing "
            f"myself high conviction in {company}?",
        ],
        "capital-allocation": [
            f"How well does {phrase} like {company} reinvest retained earnings — "
            "is there a long runway to deploy capital at high incremental returns?",
            "How do I judge whether incremental return on capital exceeds the cost "
            "of capital, so that reinvestment actually creates value per share?",
            f"How disciplined is the capital allocation of {company} across buybacks, "
            "dividends and M&A — and when is returning cash better than reinvesting?",
        ],
        "sizing": [
            f"How large a position should {company} be — how do I size by conviction "
            "without betting the farm on any single idea?",
            "What do Kelly and half-Kelly thinking say about bet size, and why size "
            "well below the full-Kelly fraction to survive being wrong?",
            "How do I cap exposure to limit catastrophic, permanent loss — position "
            "ceilings, correlation, and the risk of ruin?",
        ],
    }
    return Q[step]


# ---------------------------------------------------------------------------
# Lazy module loading (digit-prefixed filenames can't be plain imports)
# ---------------------------------------------------------------------------

def _load(modname: str, filename: str):
    path = SCRIPT_DIR / filename
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_CACHE: dict[str, object] = {}


def _mod(modname: str, filename: str):
    if modname not in _CACHE:
        _CACHE[modname] = _load(modname, filename)
    return _CACHE[modname]


# ---------------------------------------------------------------------------
# Result hygiene + claim extraction
# ---------------------------------------------------------------------------

# Principle-bearing notes only. Dossiers are OUR research (citing them back into
# the pipeline is circular); MOCs/hubs are navigation; _system is plumbing.
#
# The binding corpus is the Munger/Buffett CIO: mentor atomics/raws + _synthesis.
# This is the DEFAULT and its regex string is UNCHANGED from the pre-corpus era,
# so `--corpus binding` (the pipeline's no-flag call) is byte-identical to today.
_BINDING_RE = r"^vault/(mentors/[^/]+/(atomic|raw)/|_synthesis/)"
# Two new, separately-scoped, NON-BINDING external layers (Phase 0 scaffolding):
#   perspectives/ = external-investor voices (labeled PERSPECTIVE, down-weighted)
#   canon/        = academic/technical METHODS  (a tool, lowest weight)
_PERSPECTIVES_RE = r"^vault/perspectives/[^/]+/(atomic|raw)/"
_CANON_RE = r"^vault/canon/[^/]+/(atomic|raw)/"
# Desk-synthesis layer (CIO-aligned atomics distilled from grilling exercises):
#   desk/<role>/atomic/ — each note carries analyst_role + source_layer:
#   desk-synthesis. ADMITTED ONLY in `blended` (never binding/perspectives/canon),
#   and weighted 0.9 below — above perspectives (0.85), below binding (1.0).
_DESK_RE = r"^vault/desk/[^/]+/atomic/"

# Back-compat alias: the binding pattern as a compiled regex. Several call sites
# (and 33_brain_server's _blend_atomic_floor) reference cb._ALLOWED expecting the
# binding matcher, so we keep the name pointing at the binding scope.
_ALLOWED = re.compile(_BINDING_RE)

# NOTE: binding/perspectives/canon are UNCHANGED — desk/ is added to `blended`
# ONLY, so `--corpus binding` (the pipeline's no-flag call) stays byte-identical.
#
# PW-24 binding-supreme blend: `binding-desk` admits binding + desk ONLY (NOT
# canon/perspectives — those stay pitch-side/method-only). It is the corpus the
# AUTOMATED grade path (71/80/77/72/78) points at, so the desk method layer
# (justified-P/B, deposit-franchise-is-float, EV/VNB, forever-as-commitment-trap,
# Kelly-vs-catastrophic-loss …) becomes retrievable in automated grading. Binding
# stays SUPREME because desk carries the 0.9 RRF down-weight below binding's 1.0
# (see _LAYER_WEIGHTS), so a binding note wins every tie. Crucially `binding` and
# `_ALLOWED` are LEFT UNTOUCHED, so the warm daemon's atomic-floor blend
# (33_brain_server / 29_vault_chat reuse cb._ALLOWED) stays pure-binding.
_BINDING_DESK_RE = "|".join((_BINDING_RE, _DESK_RE))
_CORPUS_PATTERNS: dict[str, re.Pattern] = {
    "binding":      _ALLOWED,
    "binding-desk": re.compile(_BINDING_DESK_RE),
    "perspectives": re.compile(_PERSPECTIVES_RE),
    "canon":        re.compile(_CANON_RE),
    "blended":      re.compile(
        "|".join((_BINDING_RE, _PERSPECTIVES_RE, _CANON_RE, _DESK_RE))),
}
CORPORA = ["binding", "binding-desk", "perspectives", "canon", "blended"]


def _allowed_for(corpus: str) -> re.Pattern:
    """Return the path-allow regex for a corpus scope.

    `binding` is the default and reuses the EXACT pre-corpus regex, so the
    stock-onboarding pipeline (which never passes --corpus) sees today's exact
    retrievable set. The other three scopes are the new external layers; only
    `blended` ever mixes binding with externals (and the RRF down-weight below
    keeps binding notes ranked first on a tie).
    """
    try:
        return _CORPUS_PATTERNS[corpus]
    except KeyError:
        raise ValueError(
            f"unknown corpus {corpus!r}; choose from {CORPORA}") from None


# Per-layer RRF down-weight applied at the merge step. A note's vault path picks
# its weight; binding (mentors/ + _synthesis/) is 1.0 so on a tie it always beats
# an external note. For --corpus binding this is a no-op (only binding eligible).
_LAYER_WEIGHTS: tuple[tuple[re.Pattern, float], ...] = (
    (re.compile(r"^vault/(mentors/|_synthesis/)"), 1.0),
    (re.compile(r"^vault/desk/"),                  0.9),
    (re.compile(r"^vault/perspectives/"),          0.85),
    (re.compile(r"^vault/canon/"),                 0.65),
)


def _layer_weight(vault_path: str) -> float:
    """Per-layer RRF multiplier for a candidate path (default 1.0)."""
    for pat, w in _LAYER_WEIGHTS:
        if pat.match(vault_path):
            return w
    return 1.0


# Layers that legitimately STAMP analyst_role on their notes (canon + desk). Only
# these layers are subject to a hard role match; binding (mentors/_synthesis) and
# perspectives notes carry analyst_role: null, so a role filter that hard-matched
# them would (silently) suppress those entire layers — the over-filter bug.
_ROLE_TAGGED_RE = re.compile(r"^vault/(canon|desk)/")


def _role_admits(vault_path: str, analyst_role, role: str | None) -> bool:
    """Inclusive --role filter (NOT a hard canon/desk-only gate).

    A note is admitted for role `role` when EITHER:
      * its analyst_role == role (the role-relevant material we want to narrow to);
      * OR it sits in a layer that legitimately carries no role tag
        (binding/perspectives) — those are admitted on query relevance alone, so
        the role filter NARROWS without excluding an entire layer.

    role=None/"" -> always admit (no role filter). For a role-tagged layer
    (canon/desk) a None/mismatched analyst_role is NOT admitted, so the filter
    still does real narrowing inside the layers that actually carry roles.
    """
    role = (role or "").strip() or None
    if role is None:
        return True
    if analyst_role == role:
        return True
    # Untagged layers (binding/perspectives) are kept on relevance; only the
    # role-tagged layers (canon/desk) require an exact analyst_role match.
    return not _ROLE_TAGGED_RE.match(vault_path)


_H1 = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
_WIKI = re.compile(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]")


def _strip_wiki(val) -> list[str]:
    out = []
    if isinstance(val, str):
        val = [val]
    for v in val or []:
        v = str(v).strip()
        m = _WIKI.match(v)
        out.append(m.group(1) if m else v)
    return [v for v in out if v]


def _extract_claim(body: str, fm: dict, note_type: str | None) -> str:
    m = _H1.search(body)
    if m:
        return m.group(1).strip()
    for key in ("title", "question"):
        if fm.get(key):
            prefix = "Raw source: " if note_type == "raw" and key == "title" else ""
            return prefix + str(fm[key]).strip()
    for line in body.splitlines():
        line = line.strip()
        if line:
            return line[:200]
    return "[no extractable claim]"


def _build_principle(vault_path: str, vc) -> dict | None:
    """vc = the loaded 29_vault_chat module (reused for citation handles)."""
    src = vc.build_source(vault_path, None)
    if not src["resolves"]:
        return None
    fm, body = vc._split_frontmatter(
        vc._resolve_to_disk(vault_path).read_text(encoding="utf-8", errors="replace"))
    note_type = src.get("note_type")
    mentor = src.get("mentor") or ("synthesis" if note_type == "synthesis" else None)
    return {
        "claim": _extract_claim(body, fm, note_type),
        "path": vault_path,
        "slug": src["slug"],
        "citation": src["citation"],
        "mentor": mentor,
        "note_type": note_type,
        "source_note": src.get("source_note"),
        "applies_to_model": _strip_wiki(fm.get("applies_to_model")),
        "applies_to_filter": _strip_wiki(fm.get("applies_to_filter")),
    }


# ---------------------------------------------------------------------------
# The entrypoint
# ---------------------------------------------------------------------------

def consult_brain(company: str, model: str, step: str,
                  entities: list[str] | None = None, k: int = 8,
                  corpus: str = "binding") -> dict:
    """Retrieve top-k scoped, cited principles for one pipeline step.

    Args:
        company:  display name, used only in query phrasing ("Federal Bank").
        model:    one of the 8 business models (use "general" if none fits).
        step:     one of STEP_FILTERS (aliases: understanding/iv/mos/oc).
        entities: optional vault entity slugs to scope on (peers/analogues,
                  e.g. ["wells-fargo"]). Triggers the scoped route.
        k:        number of merged principles to return.
        corpus:   which retrieval scope to admit at the merge — one of
                  {binding, perspectives, canon, blended}. DEFAULT "binding" =
                  today's exact behavior (the stock-onboarding pipeline never
                  passes this, so its path is unchanged). Externals are only ever
                  visible under perspectives/canon/blended, and `blended` applies
                  the per-layer RRF down-weight so binding notes rank first.

    Returns a dict: {company, model, step, filters, entities, corpus, route,
                     questions, azure_calls, degraded, principles:[...]}.
    """
    allowed = _allowed_for(corpus)   # validates corpus; raises on unknown
    step = STEP_ALIASES.get(step, step)
    if step not in STEP_FILTERS:
        raise ValueError(f"unknown step {step!r}; choose from {sorted(STEP_FILTERS)}")
    if model not in MODELS:
        raise ValueError(f"unknown model {model!r}; choose from {MODELS}")
    entities = [e for e in (entities or []) if e]
    filters = STEP_FILTERS[step]
    questions = build_questions(company, model, step)
    fetch_n = max(2 * k + 10, 20)   # over-fetch to survive the hygiene filter
    # PW-24 binding-supreme desk blend: only the desk-admitting corpora fetch
    # deeper. corpus=binding keeps fetch_n unchanged -> byte-identical behavior.
    admits_desk = corpus in ("binding-desk", "blended")
    if admits_desk:
        fetch_n = max(fetch_n, DESK_POOL_FETCH)

    scoped_route = (model != "general") or bool(entities)
    azure_calls = 0
    degraded = False
    per_q_paths: list[list[str]] = []

    if scoped_route:
        # Pipeline already knows the scope -> bypass the Azure classifier
        # entirely via cached_scopes (deterministic, 0 Azure calls).
        sc = _mod("vault_scoped", "31_vault_scoped.py")
        scope = {"model": model if model != "general" else None,
                 "filters": filters, "entities": entities, "scoped": True}
        backend = sc.ScopedLanceDBBackend(
            rerank=False, cached_scopes={q: scope for q in questions})
        route = "scoped"
        for q in questions:
            try:
                per_q_paths.append(backend.topk(q, fetch_n))
            except Exception as exc:  # noqa: BLE001
                print(f"[consult] scoped retrieval failed for {q!r}: {exc}",
                      file=sys.stderr)
                per_q_paths.append([])
                degraded = True
    else:
        # Generic conceptual -> hybrid + GPT rerank (1 Azure call per question).
        route = "generic-rerank"
        vr = _mod("vault_reranker", "30_vault_reranker.py")
        backend = vr.RerankLanceDBBackend()
        plain = None
        for q in questions:
            try:
                per_q_paths.append(backend.topk(q, fetch_n))
                azure_calls += 1
            except Exception as exc:  # noqa: BLE001
                print(f"[consult] rerank failed for {q!r}, falling back to "
                      f"plain hybrid: {exc}", file=sys.stderr)
                degraded = True
                if plain is None:
                    from obsidian_brain_eval.backends import LanceDBBackend
                    plain = LanceDBBackend(db_path=LANCEDB_PATH,
                                           table_name=TABLE_NAME,
                                           embedding_model=EMBED_MODEL)
                per_q_paths.append(plain.topk(q, fetch_n))

    # RRF-merge the per-question rankings, dedupe, hygiene-filter (scoped to the
    # requested corpus), and apply the per-layer down-weight. For corpus=binding
    # `allowed` is the original _ALLOWED and every admitted path weights 1.0, so
    # this loop is identical to the pre-corpus behavior.
    rrf: dict[str, float] = {}
    hit_qs: dict[str, set[int]] = {}
    for qi, paths in enumerate(per_q_paths):
        desk_local = 0  # desk notes get a desk-LOCAL rank (0,1,2…) within this question
        for rank, p in enumerate(paths):
            if not allowed.match(p):
                continue
            # PW-24: promote desk candidates to their desk-local rank so the best
            # desk note per question competes near the top (still weighted 0.9, so a
            # binding note at the same effective rank wins). For corpus=binding this
            # branch never fires (no desk admitted) -> global-rank behavior unchanged.
            if admits_desk and p.startswith("vault/desk/"):
                eff_rank = desk_local
                desk_local += 1
            else:
                eff_rank = rank
            rrf[p] = rrf.get(p, 0.0) + _layer_weight(p) / (RRF_C + eff_rank)
            hit_qs.setdefault(p, set()).add(qi)
    ordered = sorted(rrf, key=lambda p: (-rrf[p], p))

    vc = _mod("vault_chat", "29_vault_chat.py")
    principles: list[dict] = []
    for p in ordered:
        pr = _build_principle(p, vc)
        if pr is None:           # does not resolve on disk -> drop, never cite
            continue
        pr["rrf_score"] = round(rrf[p], 5)
        pr["retrieved_by"] = sorted(hit_qs[p])
        principles.append(pr)
        if len(principles) >= k:
            break

    return {
        "company": company,
        "model": model,
        "step": step,
        "filters": filters,
        "entities": entities,
        "corpus": corpus,
        "route": route,
        "questions": questions,
        "azure_calls": azure_calls,
        "degraded": degraded,
        "principles": principles,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _render(result: dict) -> str:
    lines = [
        f"CONSULT BRAIN — {result['company']} ({result['model']}) "
        f"@ step: {result['step']}",
        f"route: {result['route']}   azure_calls: {result['azure_calls']}"
        + (f"   corpus: {result['corpus']}"
           if result.get("corpus", "binding") != "binding" else "")
        + ("   [DEGRADED — see stderr]" if result["degraded"] else ""),
        f"filters: {' '.join(result['filters'])}"
        + (f"   entities: {' '.join(result['entities'])}" if result["entities"] else ""),
    ]
    for i, q in enumerate(result["questions"], 1):
        lines.append(f"Q{i}: {q}")
    lines.append("")
    if not result["principles"]:
        lines.append("  [no principles retrieved — vault is thin here; "
                      "ABSTAIN and flag, do not fabricate]")
    for i, pr in enumerate(result["principles"], 1):
        lines.append(f"{i:>2}. {pr['citation']}  "
                     f"({pr['mentor']}, {pr['note_type']}, rrf={pr['rrf_score']})")
        lines.append(f"     claim: {pr['claim']}")
        tags = []
        if pr["applies_to_model"]:
            tags.append("model=" + ",".join(pr["applies_to_model"]))
        if pr["applies_to_filter"]:
            tags.append("filter=" + ",".join(pr["applies_to_filter"]))
        if pr["source_note"]:
            tags.append(f"from={pr['source_note']}")
        if tags:
            lines.append("     " + "  ".join(tags))
    return "\n".join(lines)


def _self_test() -> int:
    """PW-24 guard (pure-logic, no index): binding-supreme blend is correct.

    Asserts: binding-desk admits binding + desk; EXCLUDES canon + perspectives;
    pure `binding` still excludes desk (byte-identical invariant preserved); the
    per-layer weights keep binding (1.0) above desk (0.9); and on a same-rank tie
    a binding note outranks a desk note in the RRF merge.
    """
    ok = True

    def check(cond, msg):
        nonlocal ok
        print(("PASS" if cond else "FAIL") + " — " + msg)
        ok = ok and bool(cond)

    binding = _allowed_for("binding")
    bd = _allowed_for("binding-desk")
    mentor = "vault/mentors/charlie-munger/atomic/culture-controls-risk.md"
    synth = "vault/_synthesis/moat-float-patience.md"
    desk = "vault/desk/banks/atomic/deposit-franchise-is-bank-float.md"
    canon = "vault/canon/damodaran/atomic/excess-return-model.md"
    persp = "vault/perspectives/sajal/atomic/a-view.md"

    check(bd.match(mentor) and bd.match(synth), "binding-desk admits mentor + _synthesis")
    check(bool(bd.match(desk)), "binding-desk admits desk atomics")
    check(not bd.match(canon) and not bd.match(persp),
          "binding-desk EXCLUDES canon + perspectives")
    check(not binding.match(desk), "pure `binding` still EXCLUDES desk (unchanged)")
    check(binding.pattern == _ALLOWED.pattern, "binding regex byte-identical to _ALLOWED")
    check(_layer_weight(mentor) == 1.0 and _layer_weight(synth) == 1.0, "binding weight = 1.0")
    check(_layer_weight(desk) == 0.9, "desk weight = 0.9 (below binding)")
    check(_layer_weight(mentor) > _layer_weight(desk), "binding outweighs desk")
    # tie-break: both retrieved at the SAME rank by one question -> binding ranks first
    rrf = {}
    for p in (desk, mentor):  # desk listed FIRST to prove weight (not insertion order) wins
        rrf[p] = rrf.get(p, 0.0) + _layer_weight(p) / (RRF_C + 0)
    ordered = sorted(rrf, key=lambda p: (-rrf[p], p))
    check(ordered[0] == mentor, "on a tie, the binding note outranks the desk note")

    print("SELF-TEST " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main() -> int:
    if "--self-test" in sys.argv:
        return _self_test()
    ap = argparse.ArgumentParser(
        description="Consult the Munger/Buffett brain for one pipeline step.")
    ap.add_argument("--company", required=True)
    ap.add_argument("--model", required=True, choices=MODELS)
    ap.add_argument("--step", required=True,
                    choices=sorted(STEP_FILTERS) + sorted(STEP_ALIASES))
    ap.add_argument("--entities", default="",
                    help="comma-separated vault entity slugs (peers/analogues)")
    ap.add_argument("--corpus", default="binding", choices=CORPORA,
                    help="retrieval scope (default binding = today's behavior; "
                         "perspectives/canon/blended admit the external layers)")
    ap.add_argument("--k", type=int, default=8)
    ap.add_argument("--json", action="store_true",
                    help="print the JSON result to stdout instead of text")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args()

    entities = [e.strip() for e in args.entities.split(",") if e.strip()]
    result = consult_brain(args.company, args.model, args.step,
                           entities=entities, k=args.k, corpus=args.corpus)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(_render(result))
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        if not args.json:
            print(f"\n[json written to {args.json_out}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
