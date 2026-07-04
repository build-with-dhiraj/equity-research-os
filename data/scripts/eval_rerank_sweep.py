#!/usr/bin/env python3
"""One Azure rerank pass per gold question (cached), then sweep the RRF
fusion_weight offline to find the setting that holds Recall@10 >= baseline while
maximizing rank-1/2 concentration. Saves the chosen config's full eval to
/tmp/recall_rerank.json (overwrites with the final, best config)."""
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
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from obsidian_brain_eval.eval import score, load_gold
from obsidian_brain_eval.backends import LanceDBBackend

spec = importlib.util.spec_from_file_location("vr", SCRIPT_DIR / "30_vault_reranker.py")
vr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vr)

GOLD = Path("data/manifests/vault-gold.jsonl")
CACHE = Path("/tmp/rerank_orders_cache.json")
OUT = Path("/tmp/recall_rerank.json")


def rank_dist(per_q):
    rc = {}
    for q in per_q:
        r = q["first_hit_rank"]
        if r:
            rc[r] = rc.get(r, 0) + 1
    return dict(sorted(rc.items()))


def build_cache(gold):
    """For each question: fetch the hybrid pool (paths), and the GPT rerank order
    (as indices into that pool). Cache so the sweep needs zero Azure calls."""
    if CACHE.exists():
        cached = json.loads(CACHE.read_text())
        if len(cached) == len(gold):
            print(f"[cache hit] {len(cached)} questions", flush=True)
            return cached
    cache = []
    for i, rec in enumerate(gold, 1):
        q = rec["question"]
        candidates = vr.fetch_pool(q, pool=vr.DEFAULT_POOL)
        paths = [c["vault_path"] for c in candidates]
        # Run the reranker but capture the pure rerank order (fusion_weight=None).
        reranked = vr.azure_rerank(q, candidates, top_k=len(candidates), fusion_weight=None)
        rerank_paths = [c["vault_path"] for c in reranked]
        rerank_order = [paths.index(p) for p in rerank_paths]
        cache.append({"question": q, "pool_paths": paths, "rerank_order": rerank_order})
        print(f"  [{i:>2}/{len(gold)}] pooled {len(paths)} cand  {q[:50]}", flush=True)
    CACHE.write_text(json.dumps(cache))
    return cache


def eval_weight(gold, cache, fusion_weight):
    """Score Recall@10 for a given fusion_weight using cached orders (no Azure)."""
    per_q = []
    hits = 0
    for rec, c in zip(gold, cache):
        relevant = set(rec["relevant_paths"])
        paths = c["pool_paths"]
        rerank_order = c["rerank_order"]
        n = len(paths)
        if fusion_weight is None:
            final_idx = rerank_order
        else:
            final_idx = vr._rrf_blend(list(range(n)), rerank_order, fusion_weight)
        topk = [paths[i] for i in final_idx[:10]]
        found = [p for p in topk if p in relevant]
        hit = bool(found)
        if hit:
            hits += 1
        rank = next((i + 1 for i, p in enumerate(topk) if p in relevant), None)
        per_q.append({
            "question": rec["question"], "source_note": rec["source_note"],
            "hit": hit, "first_hit_rank": rank, "matched": found, "topk": topk,
        })
    n = len(gold)
    return {
        "recall_at_k": round(hits / n, 4), "hits": hits, "n_questions": n,
        "rank_dist": rank_dist(per_q), "per_question": per_q,
    }


def main():
    gold = load_gold(GOLD)
    print(f"gold N: {len(gold)}", flush=True)

    base_be = LanceDBBackend(db_path=vr.LANCEDB_PATH, table_name=vr.TABLE_NAME,
                             embedding_model=vr.EMBED_MODEL)
    base = score(gold, base_be, k=10)
    base_dist = rank_dist(base["per_question"])
    print(f"[baseline] Recall@10={base['recall_at_k']} dist={base_dist}", flush=True)

    cache = build_cache(gold)

    # Sweep: None = pure rerank, then RRF blends from full-trust to hybrid-leaning.
    weights = [None, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3]
    results = {}
    print("\n--- fusion_weight sweep (Azure-free) ---", flush=True)
    for w in weights:
        r = eval_weight(gold, cache, w)
        results[str(w)] = r
        # rank1+2 concentration
        d = r["rank_dist"]
        conc = d.get(1, 0) + d.get(2, 0)
        print(f"  w={str(w):>5}  Recall@10={r['recall_at_k']:.4f}  "
              f"rank1={d.get(1,0)} rank1+2={conc}  dist={d}", flush=True)

    # Choose: highest rank-1 concentration among weights holding Recall >= baseline.
    base_recall = base["recall_at_k"]
    eligible = [(w, results[str(w)]) for w in weights
                if results[str(w)]["recall_at_k"] >= base_recall]
    if eligible:
        # Objective: among configs that hold Recall >= baseline, prefer the
        # HIGHEST Recall (Recall is the gate), then the most rank-1 hits, then
        # the most rank1+2. This favours a config that both lifts Recall AND
        # concentrates hits, over one that merely maxes rank-1 at flat Recall.
        chosen_w, chosen = max(
            eligible,
            key=lambda x: (x[1]["recall_at_k"],
                           x[1]["rank_dist"].get(1, 0),
                           x[1]["rank_dist"].get(1, 0) + x[1]["rank_dist"].get(2, 0)),
        )
        verdict = "KEEP"
    else:
        # none held baseline; report the best-Recall config, flag as needs-judgment
        chosen_w, chosen = max(weights, key=lambda w: results[str(w)]["recall_at_k"]), None
        chosen = results[str(chosen_w)]
        verdict = "BELOW-BASELINE"

    print(f"\nCHOSEN fusion_weight={chosen_w}  Recall@10={chosen['recall_at_k']}  "
          f"dist={chosen['rank_dist']}  verdict={verdict}", flush=True)

    payload = {
        "k": 10, "gold_path": str(GOLD), "pool": vr.DEFAULT_POOL,
        "chosen_fusion_weight": chosen_w, "verdict": verdict,
        "baseline": {
            "recall_at_k": base["recall_at_k"], "hits": base["hits"],
            "n_questions": base["n_questions"], "rank_dist": base_dist,
            "per_question": base["per_question"],
        },
        "reranked": {
            "fusion_weight": chosen_w,
            "recall_at_k": chosen["recall_at_k"], "hits": chosen["hits"],
            "n_questions": chosen["n_questions"], "rank_dist": chosen["rank_dist"],
            "per_question": chosen["per_question"],
        },
        "sweep": {str(w): {"recall_at_k": results[str(w)]["recall_at_k"],
                           "rank_dist": results[str(w)]["rank_dist"]}
                  for w in weights},
        "azure_rerank_calls": len(gold),
    }
    OUT.write_text(json.dumps(payload, indent=2))
    print(f"[written {OUT}]")


if __name__ == "__main__":
    main()
