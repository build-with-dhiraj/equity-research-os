#!/usr/bin/env python3
"""Azure GPT-4.1 reranker over the LanceDB hybrid candidate pool.

Phase 2 / Increment 1 (retrieval upgrade). The hybrid FTS+vector backend
(obsidian-brain-eval LanceDBBackend) reliably *finds* the right note but, at
Gate 2, was ranking it poorly — correct notes drifting to ranks 8-10. This
module adds a single cheap, deterministic Azure chat() reranking pass over a
WIDER candidate pool (default top-50) and returns a re-ordered top-k, pulling
the directly-relevant note toward ranks 1-2 while holding Recall.

Design:
  * One batched chat() call ranks ALL candidates (cheap, deterministic, low
    temperature). We ask GPT for a ranked list of candidate IDs.
  * The prompt rewards notes that DIRECTLY answer the question over tangential
    ones, and over notes that merely share vocabulary.
  * Robust parse: if GPT omits/duplicates IDs, we append the un-ranked
    candidates in their original hybrid order so we never lose Recall to a
    parse hiccup. A failed Azure call falls back to the hybrid order verbatim.

Public surface:
  * azure_rerank(question, candidates, top_k) -> reordered list of candidate dicts
  * RerankLanceDBBackend - a topk(question, k) -> list[str] backend that wraps
    LanceDBBackend (fetch POOL, rerank, return top-k paths). Conforms to the
    obsidian-brain-eval RetrievalBackend protocol.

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

# How many hybrid candidates to rerank, and how long a snippet to show GPT.
DEFAULT_POOL = 50
SNIPPET_CHARS = 320

# Default RRF fusion weight, chosen by the Increment-1 sweep on vault-gold.jsonl.
# At 0.8 the reranker held Recall@10 = 1.000 (>= 0.975 baseline) while lifting
# rank-1 hits 17 -> 24 and rank1+2 24 -> 32. fusion_weight=None (pure rerank)
# scored Recall 0.95 — below the gate — because one confident-but-wrong rerank
# could drop a relevant note past rank 10. RRF blending protects Recall.
DEFAULT_FUSION_WEIGHT = 0.8

sys.path.insert(0, str(SCRIPT_DIR))
import azure_llm  # noqa: E402

from obsidian_brain_eval.backends import LanceDBBackend  # noqa: E402


# ---------------------------------------------------------------------------
# Candidate snippet construction
# ---------------------------------------------------------------------------

def _snippet_from_text(text: str) -> str:
    """Take the indexed `text` field (title + body window + scope) and make a
    short, single-line snippet for the reranker prompt."""
    text = (text or "").strip()
    # Collapse whitespace so each candidate is compact in the prompt.
    text = re.sub(r"\s+", " ", text)
    return text[:SNIPPET_CHARS]


def fetch_pool(question: str, pool: int = DEFAULT_POOL) -> list[dict[str, Any]]:
    """Fetch the top-`pool` hybrid candidates with their indexed text snippet.

    Reuses the SAME hybrid merge logic as LanceDBBackend (FTS + vector,
    round-robin dedup) so the candidate set and its order match the measured
    0.975 system. Returns dicts: {vault_path, text}. Order is the hybrid order.
    """
    be = LanceDBBackend(
        db_path=LANCEDB_PATH,
        table_name=TABLE_NAME,
        embedding_model=EMBED_MODEL,
        fts_limit=pool,
    )
    # LanceDBBackend.topk returns only paths; re-run its two legs to keep the
    # row text alongside each path, merged in the identical order.
    rows_fts = be._fts(question, limit=pool)
    rows_vec = be._vector(question, limit=pool)
    from obsidian_brain_eval.backends import _merge_dedup
    merged = _merge_dedup([rows_fts, rows_vec], top_n=pool)
    out: list[dict[str, Any]] = []
    for r in merged[:pool]:
        vp = r.get("vault_path") or ""
        if not vp:
            continue
        out.append({"vault_path": vp, "text": _snippet_from_text(r.get("text", ""))})
    return out


# ---------------------------------------------------------------------------
# Azure GPT reranker
# ---------------------------------------------------------------------------

RERANK_SYSTEM = """You are a precise retrieval reranker for an investing-wisdom \
knowledge base of Charlie Munger and Warren Buffett notes. You are given a QUESTION \
and a numbered list of candidate notes (each a short snippet). Re-order ALL candidates \
from most to least relevant to the QUESTION.

The knowledge base has two kinds of relevant notes, and BOTH can be the best answer:
  - ATOMIC notes: a single precise principle/heuristic/fact.
  - THEME / overview notes (slugs under a themes/ or _moc path, e.g. \
"intrinsic-value", "capital-allocation", "owner-earnings", "quality-vs-price", \
"corporate-governance"): a synthesis of a whole concept.

Ranking rules:
1. Reward a note that DIRECTLY and specifically answers the question — the exact \
principle, concept, heuristic, or fact asked for — above a note merely on the same \
broad topic.
2. When the QUESTION asks to DEFINE, EXPLAIN, or give an OVERVIEW of a concept (e.g. \
"how is X defined", "what is X", "why does X matter", "the main types of X"), the THEME \
note for that concept is a TOP answer — rank it at or near the top. Do NOT demote a \
theme note for being broad when the question is itself conceptual.
3. When the QUESTION asks for a specific principle or a concrete situation, prefer the \
atomic note that states it most precisely; the matching theme note is still relevant \
and should rank highly, just below the on-point atomic.
4. A note that names the specific entity, business model, or mechanism in the question \
outranks a generic note that only shares vocabulary.
5. Push DOWN only notes that are genuinely off-topic or merely repeat the question's \
keywords without addressing its substance. Never push a clearly on-concept note out of \
contention just because it is short or general.
6. Rank EVERY candidate id exactly once. Do not invent ids. Do not drop ids.

Output ONLY a JSON array of the candidate ids in your ranked order, best first. \
Example: [12, 3, 47, 1, ...]. No prose, no code fences."""


def _parse_ranked_ids(raw: str, n: int) -> list[int]:
    """Parse GPT's ranked-id JSON. Tolerant: strips fences, extracts the array,
    de-dupes, keeps only valid 0..n-1 ids."""
    s = raw.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    # Grab the first [...] block if there's stray text around it.
    m = re.search(r"\[.*\]", s, re.DOTALL)
    if m:
        s = m.group(0)
    try:
        ids = json.loads(s)
    except Exception:
        # Last resort: pull integers out of the string in order.
        ids = [int(x) for x in re.findall(r"\d+", s)]
    seen: set[int] = set()
    out: list[int] = []
    for x in ids:
        try:
            i = int(x)
        except (TypeError, ValueError):
            continue
        if 0 <= i < n and i not in seen:
            seen.add(i)
            out.append(i)
    return out


# Reciprocal-rank-fusion constant. Higher -> flatter fusion (rank gaps matter
# less). 60 is the canonical RRF default.
RRF_C = 60


def _rrf_blend(
    hybrid_order: list[int],
    rerank_order: list[int],
    fusion_weight: float,
) -> list[int]:
    """Fuse the hybrid candidate order with the GPT rerank order via weighted
    reciprocal rank fusion, returning candidate indices best-first.

    fusion_weight in [0,1]: 1.0 = trust the reranker fully (pure rerank order);
    0.0 = ignore it (pure hybrid). In between, a note the hybrid ranked highly
    cannot be dropped out of contention by a single reranker opinion — this is
    what protects Recall while still letting the reranker pull on-point notes up.
    """
    n = len(hybrid_order)
    hybrid_rank = {idx: r for r, idx in enumerate(hybrid_order)}
    rerank_rank = {idx: r for r, idx in enumerate(rerank_order)}
    scores: dict[int, float] = {}
    for idx in range(n):
        hr = hybrid_rank.get(idx, n)
        rr = rerank_rank.get(idx, n)
        scores[idx] = (
            (1.0 - fusion_weight) * (1.0 / (RRF_C + hr))
            + fusion_weight * (1.0 / (RRF_C + rr))
        )
    return sorted(range(n), key=lambda i: scores[i], reverse=True)


def azure_rerank(
    question: str,
    candidates: list[dict[str, Any]],
    top_k: int = 10,
    fusion_weight: float | None = None,
) -> list[dict[str, Any]]:
    """Re-order `candidates` by relevance to `question` via ONE Azure chat call.

    candidates: list of {vault_path, text}. Returns the same dicts, re-ordered,
    truncated to top_k. On any failure, returns the input order (hybrid order),
    preserving the baseline Recall.

    fusion_weight: if None (default), use the pure reranker order. If set in
    [0,1], blend the reranker order with the original hybrid order via weighted
    RRF (see _rrf_blend) so a hybrid-confident note can't be dropped out of the
    top-k by one reranker opinion — trades a little rank-1 concentration for
    Recall protection.
    """
    if not candidates:
        return []
    if len(candidates) == 1:
        return candidates[:top_k]

    lines = []
    for i, c in enumerate(candidates):
        vp = c["vault_path"]
        slug = Path(vp).stem
        # Tell the model the note KIND so it can apply the theme-vs-atomic rules.
        if "/_moc/" in vp or "/themes/" in vp:
            kind = "THEME"
        elif "/atomic/" in vp:
            kind = "atomic"
        elif "/_synthesis/" in vp:
            kind = "synthesis"
        elif "/raw/" in vp:
            kind = "raw-source"
        else:
            kind = "note"
        lines.append(f"[{i}] ({kind}) {slug} :: {c['text']}")
    listing = "\n".join(lines)

    user = (
        f"QUESTION:\n{question}\n\n"
        f"CANDIDATES (id :: slug :: snippet):\n{listing}\n\n"
        f"Return the JSON array of all {len(candidates)} candidate ids, "
        "ranked best-first."
    )
    try:
        raw = azure_llm.chat(
            [
                {"role": "system", "content": RERANK_SYSTEM},
                {"role": "user", "content": user},
            ],
            temperature=0.0,
            max_tokens=2000,
        )
    except Exception as exc:  # noqa: BLE001 - never let a rerank failure kill retrieval
        print(f"[rerank] Azure call failed, falling back to hybrid order: {exc}",
              file=sys.stderr)
        return candidates[:top_k]

    ranked_ids = _parse_ranked_ids(raw, len(candidates))
    # Append any ids GPT missed, in original hybrid order, so we never lose a
    # candidate (and thus never lose Recall) to a partial response.
    seen = set(ranked_ids)
    for i in range(len(candidates)):
        if i not in seen:
            ranked_ids.append(i)

    if fusion_weight is None:
        final_ids = ranked_ids
    else:
        hybrid_order = list(range(len(candidates)))  # candidates already in hybrid order
        final_ids = _rrf_blend(hybrid_order, ranked_ids, fusion_weight)

    reordered = [candidates[i] for i in final_ids]
    return reordered[:top_k]


# ---------------------------------------------------------------------------
# Eval backend (RetrievalBackend protocol: topk(question, k) -> list[str])
# ---------------------------------------------------------------------------

class RerankLanceDBBackend:
    """Hybrid LanceDB retrieval + Azure GPT rerank. Drop-in for brain-eval.

    Fetches `pool` hybrid candidates, reranks them with one Azure call, returns
    the top-k vault paths. Implements the obsidian-brain-eval RetrievalBackend
    protocol (`topk(question, k) -> list[str]`).
    """

    def __init__(self, pool: int = DEFAULT_POOL,
                 fusion_weight: float | None = DEFAULT_FUSION_WEIGHT) -> None:
        self.pool = pool
        self.fusion_weight = fusion_weight

    def topk(self, question: str, k: int) -> list[str]:
        candidates = fetch_pool(question, pool=self.pool)
        reranked = azure_rerank(
            question, candidates, top_k=k, fusion_weight=self.fusion_weight,
        )
        return [c["vault_path"] for c in reranked[:k]]


if __name__ == "__main__":
    # Smoke test: rerank one question and print the top-10 paths.
    q = sys.argv[1] if len(sys.argv) > 1 else \
        "Why should investors focus on a few great opportunities?"
    be = RerankLanceDBBackend()
    for i, p in enumerate(be.topk(q, 10), 1):
        print(f"{i:>2}. {p}")
