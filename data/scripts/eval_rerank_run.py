#!/usr/bin/env python3
"""Run brain-eval Recall@10 with the Azure reranker backend vs the hybrid
baseline, capture both rank distributions, save JSON to /tmp/recall_rerank.json.
Inline, resumable: each question's rerank is wrapped so one failure can't kill
the run (the backend itself already falls back to hybrid order on error)."""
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
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from obsidian_brain_eval.eval import score, load_gold
from obsidian_brain_eval.backends import LanceDBBackend

import importlib.util
spec = importlib.util.spec_from_file_location("vr", SCRIPT_DIR / "30_vault_reranker.py")
vr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vr)

GOLD = Path("data/manifests/vault-gold.jsonl")
OUT = Path("/tmp/recall_rerank.json")


def rank_dist(result: dict) -> dict[int, int]:
    rc: dict[int, int] = {}
    for q in result["per_question"]:
        r = q["first_hit_rank"]
        if r:
            rc[r] = rc.get(r, 0) + 1
    return dict(sorted(rc.items()))


def main() -> int:
    gold = load_gold(GOLD)
    print(f"gold N: {len(gold)}", flush=True)

    # --- baseline (hybrid, no rerank) ---
    base_be = LanceDBBackend(
        db_path=vr.LANCEDB_PATH, table_name=vr.TABLE_NAME,
        embedding_model=vr.EMBED_MODEL,
    )
    base = score(gold, base_be, k=10)
    print(f"[baseline] Recall@10={base['recall_at_k']} hits={base['hits']}/{base['n_questions']}",
          flush=True)

    # --- reranked: per-question so we can log progress and survive any hiccup ---
    rr_be = vr.RerankLanceDBBackend(pool=vr.DEFAULT_POOL)
    per_q = []
    hits = 0
    n_calls = 0
    for idx, rec in enumerate(gold, 1):
        question = rec["question"]
        relevant = set(rec["relevant_paths"])
        try:
            topk = list(rr_be.topk(question, 10))[:10]
            n_calls += 1
        except Exception as exc:  # noqa: BLE001
            print(f"  [{idx}] ERROR, fallback to hybrid: {exc}", flush=True)
            topk = list(base_be.topk(question, 10))[:10]
        found = [p for p in topk if p in relevant]
        hit = bool(found)
        if hit:
            hits += 1
        rank = next((i + 1 for i, p in enumerate(topk) if p in relevant), None)
        per_q.append({
            "question": question,
            "source_note": rec["source_note"],
            "hit": hit,
            "first_hit_rank": rank,
            "matched": found,
            "topk": topk,
        })
        print(f"  [{idx:>2}/{len(gold)}] hit={hit} rank={rank}  {question[:55]}", flush=True)

    n = len(gold)
    rr = {
        "k": 10, "n_questions": n, "hits": hits,
        "recall_at_k": round(hits / n, 4) if n else 0.0,
        "target": 0.85, "pass": (hits / n) >= 0.85 if n else False,
        "per_question": per_q,
    }

    base_dist = rank_dist(base)
    rr_dist = rank_dist(rr)

    print("\n" + "=" * 60)
    print(f"BASELINE  Recall@10 = {base['recall_at_k']}   rank dist: {base_dist}")
    print(f"RERANKED  Recall@10 = {rr['recall_at_k']}   rank dist: {rr_dist}")
    print(f"Azure rerank calls: {n_calls}")
    print("=" * 60)

    payload = {
        "k": 10,
        "gold_path": str(GOLD),
        "pool": vr.DEFAULT_POOL,
        "baseline": {
            "recall_at_k": base["recall_at_k"], "hits": base["hits"],
            "n_questions": base["n_questions"], "rank_dist": base_dist,
            "per_question": base["per_question"],
        },
        "reranked": {
            "recall_at_k": rr["recall_at_k"], "hits": rr["hits"],
            "n_questions": rr["n_questions"], "rank_dist": rr_dist,
            "per_question": rr["per_question"],
        },
        "azure_rerank_calls": n_calls,
    }
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[written {OUT}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
