#!/usr/bin/env python3
"""Metadata-scoped retrieval over the LanceDB index (Phase 2 / Increment 2).

The L2/L3 work folded scope columns into every indexed principle-note:
    applies_to_model   (one of 8 business models, space-joined; may include 'general')
    applies_to_filter  (subset of 6 investing filters, space-joined)
    entities           (per-note entity slugs, space-joined)

The generic hybrid backend ignores these columns. On scope-shaped questions
("what does the brain say when judging a BANK?", "what did Buffett learn from
See's Candies?") that loses badly: the unscoped baseline scores Recall@10 = 0.50
on the scoped gold-set (filter-scoped questions ~0.12). Those questions are
abstract — the matching atomics share little surface vocabulary with the query —
so FTS+vector can't surface the specifically-tagged notes. Metadata scope is the
exact signal that closes that gap.

This module:
  1. classify_scope(question)  - ONE Azure chat() call -> strict JSON
        {"model": <one-of-8-or-null>, "filters": [<subset-of-6>], "entities": [slugs]}
  2. ScopedLanceDBBackend       - topk(question,k)->list[str]. Fetches a WIDE
        hybrid pool, then BOOSTS (re-weights) candidates whose scope columns match
        the classifier output. Composes optionally with the Increment-1 reranker.

WHY BOOST, NOT HARD-FILTER
--------------------------
A hard metadata filter ("keep only rows where applies_to_model contains 'bank'")
is brittle: scope tags are LLM-assigned and incomplete, so the true answer note
may simply lack the tag and be dropped -> Recall collapses, and the GENERIC set
(whose answers are mostly 'general'/untagged) would crater below the 0.95
hard-stop. Boosting keeps the full hybrid pool and only RE-RANKS it: a matching
note is pulled up, a non-matching note keeps its hybrid position. So scoped
queries gain precision while untagged/generic queries are at worst unchanged.
The boost is additive on a normalized hybrid score, capped so a single weak
hybrid hit can't be vaulted over a strong on-topic note by tags alone.

Read-only on the vault and the index.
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
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
VAULT = REPO_ROOT / "vault"
LANCEDB_PATH = VAULT / ".lancedb"
TABLE_NAME = "items"
EMBED_MODEL = "BAAI/bge-small-en-v1.5"

DEFAULT_POOL = 50

# Controlled vocabularies the classifier must choose from (matches the index).
MODELS = [
    "bank", "insurance", "consumer-brand", "commodity-cyclical",
    "utility-psu", "capital-goods", "platform", "general",
]
FILTERS = ["circle", "moat", "owner-earnings", "management",
           "margin-of-safety", "opportunity-cost"]

# Boost weights (added to a 0..1 normalized hybrid score). Tuned so a strong
# multi-signal scope match meaningfully reorders, without letting tags alone
# beat a clearly on-topic hybrid hit.
W_MODEL = 0.20
W_FILTER = 0.18
W_ENTITY = 0.90  # entity match is the most specific signal -> strongest boost
ENTITY_SPEC_FLOOR = 0.7  # min specificity for an explicitly-named entity match
# Mentor names get classified on almost every question and carry no scoping
# signal -> ignore them as entity scope so they don't flood the boost.
ENTITY_STOPLIST = {"warren-buffett", "charlie-munger", "buffett", "munger"}
# A named-entity query ("what about GEICO?") wants the entity's notes above
# generic model/filter atomics; the entity boost is scaled by specificity so a
# rare entity (geico) still clears a model+filter combo, while a mega-entity
# (berkshire) does not swamp everything.

# How many metadata-matched notes to INJECT into the candidate pool per scope
# dimension. Boosting alone can only reorder what hybrid already retrieved; for
# scope-shaped queries the tagged answer often isn't in the hybrid top-50, so we
# pull the vector-nearest tagged notes directly from the index and merge them in.
INJECT_PER_DIM = 40

# When the reranker is stacked on scoped retrieval, only the top
# RERANK_POOL_CAP candidates of the boosted order are sent to the GPT reranker.
# This focuses the rerank on the strongest hybrid + on-scope candidates (the
# injected scoped notes are boosted into this window) and keeps the single
# rerank call cheap.
RERANK_POOL_CAP = 40

# RRF fusion constant + default weight for blending the scope-boosted order with
# the original hybrid order. With CONDITIONAL scoping (generic questions bypass
# scoping entirely via has_scope()), generic Recall is already protected, so the
# default fusion is None (pure boost on scoped queries) to maximize the scoped
# augmentation gain. Fusion remains available for callers that want extra safety.
RRF_C = 60
DEFAULT_FUSION_WEIGHT = None

sys.path.insert(0, str(SCRIPT_DIR))
import azure_llm  # noqa: E402
from obsidian_brain_eval.backends import LanceDBBackend, _merge_dedup  # noqa: E402


def _load_reranker():
    path = SCRIPT_DIR / "30_vault_reranker.py"
    spec = importlib.util.spec_from_file_location("vault_reranker", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# Query-scope classifier
# ---------------------------------------------------------------------------

CLASSIFIER_SYSTEM = """You classify an investing question into retrieval SCOPE tags \
for a Munger/Buffett knowledge base. Output STRICT JSON only, no prose, no fences.

Return an object with exactly these keys:
  "model":   the ONE business model the question is specifically about, or null if \
the question is general / not tied to one model. Choose from EXACTLY: \
["bank","insurance","consumer-brand","commodity-cyclical","utility-psu","capital-goods","platform","general"]. \
Use null (not "general") when no specific model applies.
  "filters": a list (possibly empty) of the investing lenses the question is about, \
each from EXACTLY: ["circle","moat","owner-earnings","management","margin-of-safety","opportunity-cost"]. \
Map naturally: "management quality / capital allocation by leaders" -> "management"; \
"competitive advantage / pricing power / brand" -> "moat"; "cash a business throws off / \
maintenance capex" -> "owner-earnings"; "staying within what you understand" -> "circle"; \
"buying below intrinsic value / downside protection" -> "margin-of-safety"; \
"is this the best use of a dollar vs alternatives" -> "opportunity-cost".
  "entities": a list (possibly empty) of specific company/person slugs the question \
names, lowercase-hyphenated. Examples: "see-s-candies","coca-cola-co","geico", \
"wells-fargo","american-express-co","apple-inc","berkshire-hathaway","benjamin-graham", \
"float". Only include an entity the question explicitly references. Empty list if none.
  "scoped": a boolean. TRUE only if the question is SPECIFICALLY SCOPED to one of the \
tags above — i.e. it asks for the wisdom that applies to a NAMED model/company, or it \
explicitly invokes a lens BY NAME as a filter ("what does the MANAGEMENT filter \
emphasize", "when evaluating a BANK", "what did Buffett learn from SEE'S CANDIES"). \
FALSE for a generic conceptual question that merely touches a topic ("why is intrinsic \
value important", "what are the main types of moats", "how does owner earnings work") — \
those want broad results, not scope-filtered ones. When in doubt, FALSE.

Be conservative: only tag what the question is clearly about. Output JSON only."""


def _coerce_scope(obj: dict) -> dict:
    model = obj.get("model")
    if isinstance(model, str):
        model = model.strip().lower()
        model = model if model in MODELS and model != "general" else (
            model if model in MODELS else None)
    else:
        model = None
    if model == "general":
        model = None

    filters = obj.get("filters") or []
    if isinstance(filters, str):
        filters = [filters]
    filters = [f.strip().lower() for f in filters if isinstance(f, str)]
    filters = [f for f in filters if f in FILTERS]

    entities = obj.get("entities") or []
    if isinstance(entities, str):
        entities = [entities]
    entities = [re.sub(r"[^a-z0-9-]", "", e.strip().lower().replace(" ", "-"))
                for e in entities if isinstance(e, str)]
    entities = [e for e in entities if e and e not in ENTITY_STOPLIST]
    scoped = bool(obj.get("scoped", False))
    return {"model": model, "filters": filters, "entities": entities, "scoped": scoped}


def classify_scope(question: str) -> dict:
    """One Azure call -> {model, filters, entities}. On failure returns empty scope
    (so retrieval degrades gracefully to pure hybrid)."""
    try:
        raw = azure_llm.chat(
            [{"role": "system", "content": CLASSIFIER_SYSTEM},
             {"role": "user", "content": f"QUESTION:\n{question}\n\nJSON:"}],
            temperature=0.0, max_tokens=200,
        ).strip()
    except Exception as exc:  # noqa: BLE001
        print(f"[scope] classify failed -> empty scope: {exc}", file=sys.stderr)
        return {"model": None, "filters": [], "entities": []}
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if m:
        raw = m.group(0)
    try:
        obj = json.loads(raw)
    except Exception:
        return {"model": None, "filters": [], "entities": []}
    if not isinstance(obj, dict):
        return {"model": None, "filters": [], "entities": []}
    return _coerce_scope(obj)


# ---------------------------------------------------------------------------
# Scoped retrieval backend
# ---------------------------------------------------------------------------

def _toks(val: Any) -> set[str]:
    if not val:
        return set()
    if not isinstance(val, str):
        val = str(val)
    return set(val.replace(",", " ").split())


def scope_boost(row: dict, scope: dict, ent_specificity: dict | None = None) -> float:
    """Additive boost for one candidate row given the query scope.

    ent_specificity: optional {entity_slug: weight in (0,1]} so that matching a
    RARE/specific entity (american-express-co) outranks matching only a common
    one (berkshire-hathaway, which tags hundreds of notes). Without it, common
    mega-entities flood the boost and bury the specific answer."""
    boost = 0.0
    if scope.get("model"):
        if scope["model"] in _toks(row.get("applies_to_model")):
            boost += W_MODEL
    qf = set(scope.get("filters") or [])
    if qf:
        overlap = qf & _toks(row.get("applies_to_filter"))
        if overlap:
            # scale by how many requested filters the note carries, capped at 1x
            boost += W_FILTER * min(1.0, len(overlap) / len(qf))
    qe = set(scope.get("entities") or [])
    if qe:
        row_ents = _toks(row.get("entities"))
        matched = qe & row_ents
        if matched:
            if ent_specificity:
                # reward the most specific matched entity
                spec = max(ent_specificity.get(e, 1.0) for e in matched)
            else:
                spec = 1.0
            # Floor: an explicitly-named entity is a strong intent signal even if
            # IDF deflates it (e.g. GEICO is tagged on many transcripts). The
            # floor keeps a named-entity match above a generic model+filter combo.
            spec = max(spec, ENTITY_SPEC_FLOOR)
            boost += W_ENTITY * spec
    return boost


class ScopedLanceDBBackend:
    """Hybrid retrieval + metadata-scope boosting. brain-eval RetrievalBackend.

    Pipeline: classify question scope (1 Azure call) -> fetch top-`pool` hybrid
    candidates -> normalize hybrid rank to a 0..1 score -> add scope_boost ->
    re-sort -> optionally rerank the boosted top-pool with the Increment-1 Azure
    reranker -> return top-k paths.

    Args:
        pool: hybrid candidate pool size.
        rerank: if True, run the Increment-1 GPT reranker AFTER boosting (stacked).
        cached_scopes: optional {question: scope} to avoid re-classifying in sweeps.
    """

    def __init__(self, pool: int = DEFAULT_POOL, rerank: bool = False,
                 cached_scopes: dict | None = None,
                 fusion_weight: float | None = DEFAULT_FUSION_WEIGHT) -> None:
        self.pool = pool
        self.rerank = rerank
        self.fusion_weight = fusion_weight
        self.cached_scopes = cached_scopes or {}
        self._be = LanceDBBackend(
            db_path=LANCEDB_PATH, table_name=TABLE_NAME,
            embedding_model=EMBED_MODEL, fts_limit=pool,
        )
        import lancedb
        from fastembed import TextEmbedding
        self._tbl = lancedb.connect(str(LANCEDB_PATH)).open_table(TABLE_NAME)
        self._embedder = TextEmbedding(EMBED_MODEL)
        self._vr = _load_reranker() if rerank else None
        self._ent_spec = self._compute_entity_specificity()

    def _compute_entity_specificity(self) -> dict:
        """IDF-style specificity per entity slug: rarer entity -> higher weight in
        (0,1]. Lets a specific-entity match (american-express-co, ~5 notes) outrank
        a common-entity match (berkshire-hathaway, ~446 notes) when both are
        classified for one query."""
        import math
        from collections import Counter
        counts: Counter = Counter()
        n_docs = 0
        for r in self._tbl.search().limit(5000).to_list():
            n_docs += 1
            for tok in _toks(r.get("entities")):
                counts[tok] += 1
        spec = {}
        for tok, c in counts.items():
            # normalized idf in (0,1]: rare tokens ~1.0, very common ones ~small
            spec[tok] = math.log(1 + n_docs / c) / math.log(1 + n_docs)
        return spec

    def _hybrid_rows(self, question: str) -> list[dict]:
        rows_fts = self._be._fts(question, limit=self.pool)
        rows_vec = self._be._vector(question, limit=self.pool)
        return _merge_dedup([rows_fts, rows_vec], top_n=self.pool)

    @staticmethod
    def has_scope(scope: dict) -> bool:
        """True iff the question is SPECIFICALLY scoped. A named entity is always
        unambiguous scope intent. Model/filter tags only trigger scoping when the
        classifier set scoped=True (the question invokes them BY NAME as a filter),
        NOT when a generic conceptual question merely touches the topic. This is
        what keeps generic Recall untouched: topical-but-unscoped questions pass
        straight through to pure hybrid."""
        if scope.get("entities"):
            return True
        if scope.get("scoped") and (scope.get("model") or scope.get("filters")):
            return True
        return False

    def _inject_rows(self, question: str, scope: dict) -> list[dict]:
        """Pull vector-nearest notes that CARRY the query's scope tags directly
        from the index (a metadata-filtered vector search). These are candidates
        the hybrid pool may have missed entirely. Each injected row keeps its
        within-tag vector rank in ``_inject_rank`` so it gets a real base score
        (not a flat floor) and can compete for the top-k. Additive: never removes
        a hybrid hit."""
        clauses: list[str] = []
        if scope.get("model"):
            clauses.append(f"applies_to_model LIKE '%{scope['model']}%'")
        for f in scope.get("filters") or []:
            clauses.append(f"applies_to_filter LIKE '%{f}%'")
        # Inject specific (rare) entities FIRST so a mega-entity (berkshire) can't
        # crowd the per-clause budget before the specific answer is reached.
        ents = sorted(scope.get("entities") or [],
                      key=lambda e: self._ent_spec.get(e, 1.0), reverse=True)
        for e in ents:
            clauses.append(f"entities LIKE '%{e}%'")
        if not clauses:
            return []
        vec = next(iter(self._embedder.embed([question])))
        best_rank: dict[str, int] = {}
        row_by_path: dict[str, dict] = {}
        for clause in clauses:
            try:
                rows = (self._tbl.search(vec).where(clause, prefilter=True)
                        .limit(INJECT_PER_DIM).to_list())
            except Exception:  # noqa: BLE001
                continue
            for rank, r in enumerate(rows):
                vp = r.get("vault_path") or ""
                if not vp:
                    continue
                # keep the best (smallest) within-tag vector rank across clauses
                if vp not in best_rank or rank < best_rank[vp]:
                    best_rank[vp] = rank
                    row_by_path[vp] = r
        injected = []
        for vp, r in row_by_path.items():
            r = dict(r)
            r["_inject_rank"] = best_rank[vp]
            injected.append(r)
        injected.sort(key=lambda r: r["_inject_rank"])
        return injected

    def boosted_order(self, question: str, scope: dict) -> list[dict]:
        hybrid = self._hybrid_rows(question)

        # CONDITIONAL SCOPING: no scope detected -> pure hybrid, untouched.
        if not self.has_scope(scope):
            return hybrid

        injected = self._inject_rows(question, scope)
        n_inject = len(injected)

        rows: list[dict] = list(hybrid)
        present = {r.get("vault_path") for r in rows}
        for r in injected:
            vp = r.get("vault_path")
            if vp and vp not in present:
                present.add(vp)
                rows.append(r)
        n_hybrid = len(hybrid)
        n = len(rows)
        if n == 0:
            return []

        hybrid_base = {r.get("vault_path"): (1.0 - (i / max(1, n_hybrid)))
                       for i, r in enumerate(hybrid)}
        inject_rank = {r.get("vault_path"): r.get("_inject_rank")
                       for r in injected if r.get("vault_path")}
        scored = []
        for i, r in enumerate(rows):
            vp = r.get("vault_path")
            hb = hybrid_base.get(vp)            # None if not a hybrid hit
            in_inject = vp in inject_rank
            # Injected base from within-tag vector rank (a strongly-tagged,
            # vector-near note competes with upper-mid hybrid hits).
            ib = (0.80 * (1.0 - (inject_rank[vp] / max(1, n_inject)))
                  if in_inject else None)
            # Take the better evidence: a note that's BOTH a deep hybrid hit and a
            # top scope match should be ranked by its scope strength, not buried
            # at its hybrid rank.
            base = max([x for x in (hb, ib) if x is not None], default=0.0)
            b = scope_boost(r, scope, ent_specificity=self._ent_spec)
            # When the note is an injected scope match, the match is the REASON
            # it's a candidate -> weight the boost heavily so a rare-entity
            # transcript with a weak vector score still beats generic filler.
            if in_inject:
                b *= 1.6
            scored.append((base + b, i, r))
        scored.sort(key=lambda t: (-t[0], t[1]))
        boosted_rows = [t[2] for t in scored]

        if self.fusion_weight is None:
            return boosted_rows

        # RRF-fuse the boosted order with the ORIGINAL hybrid order so a strong
        # hybrid hit can't be evicted from the top-k by boosting (protects generic
        # Recall). Injected-only notes have no hybrid rank -> they rank via the
        # boosted side only, so scope-shaped wins are preserved.
        hybrid_rank = {r.get("vault_path"): i for i, r in enumerate(hybrid)}
        boosted_rank = {r.get("vault_path"): i for i, r in enumerate(boosted_rows)}
        w = self.fusion_weight

        def fused_score(r):
            vp = r.get("vault_path")
            hr = hybrid_rank.get(vp, n)  # missing from hybrid -> worst hybrid rank
            br = boosted_rank.get(vp, n)
            return ((1.0 - w) * (1.0 / (RRF_C + hr))
                    + w * (1.0 / (RRF_C + br)))

        return sorted(boosted_rows, key=fused_score, reverse=True)

    def topk(self, question: str, k: int) -> list[str]:
        scope = self.cached_scopes.get(question) or classify_scope(question)
        ordered = self.boosted_order(question, scope)
        if self.rerank and self._vr is not None:
            # Focus the rerank on the strongest boosted candidates (hybrid +
            # injected on-scope notes are boosted into this window). The reranker
            # reads each snippet and breaks ties among same-tagged siblings.
            window = ordered[:RERANK_POOL_CAP]
            cands = [{"vault_path": r.get("vault_path", ""),
                      "text": self._vr._snippet_from_text(r.get("text", ""))}
                     for r in window if r.get("vault_path")]
            reranked = self._vr.azure_rerank(
                question, cands, top_k=k,
                fusion_weight=self._vr.DEFAULT_FUSION_WEIGHT,
            )
            return [c["vault_path"] for c in reranked[:k]]
        return [r.get("vault_path", "") for r in ordered[:k]]


if __name__ == "__main__":
    q = sys.argv[1] if len(sys.argv) > 1 else \
        "When evaluating a bank, what does the brain say about leverage and underwriting?"
    sc = classify_scope(q)
    print("scope:", sc)
    be = ScopedLanceDBBackend()
    for i, p in enumerate(be.topk(q, 10), 1):
        print(f"{i:>2}. {p}")
