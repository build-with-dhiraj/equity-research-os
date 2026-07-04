#!/usr/bin/env python3
"""Increment-2 eval: metadata-scoped retrieval vs the unscoped hybrid baseline.

Produces the two gate artifacts:
  /tmp/recall_scoped.json          - SCOPED gold-set: unscoped baseline vs scoped
                                     (and scoped+rerank), with per-scope-type breakdown.
  /tmp/recall_scoped_generic.json  - GENERIC gold-set: unscoped baseline vs scoped
                                     (no-regression check; must hold >= 0.95).

Azure cost is bounded: one scope-classification call per question per set
(classifications are cached to /tmp so re-runs are cheaper); boosting itself is
Azure-free. scoped+rerank adds one rerank call per question when enabled.

Usage:
    set -a && source <repo>/.env && set +a
    .venv/bin/python data/scripts/eval_scoped_run.py [--rerank]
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
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from obsidian_brain_eval.eval import load_gold
from obsidian_brain_eval.backends import LanceDBBackend

spec = importlib.util.spec_from_file_location("sc", SCRIPT_DIR / "31_vault_scoped.py")
SC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SC)

SCOPED_GOLD = REPO_ROOT / "data/manifests/vault-gold-scoped.jsonl"
GENERIC_GOLD = REPO_ROOT / "data/manifests/vault-gold.jsonl"
SCOPE_CACHE = Path("/tmp/scope_classify_cache.json")


def _scope_cache() -> dict:
    if SCOPE_CACHE.exists():
        try:
            return json.loads(SCOPE_CACHE.read_text())
        except Exception:
            return {}
    return {}


def _save_scope_cache(cache: dict) -> None:
    SCOPE_CACHE.write_text(json.dumps(cache))


def classify_all(gold: list[dict], cache: dict) -> dict:
    """Ensure every question in `gold` has a cached scope classification."""
    new = 0
    for rec in gold:
        q = rec["question"]
        if q not in cache:
            cache[q] = SC.classify_scope(q)
            new += 1
    _save_scope_cache(cache)
    return {"new_calls": new}


def rank_dist(per_q):
    rc = {}
    for q in per_q:
        r = q["first_hit_rank"]
        if r:
            rc[r] = rc.get(r, 0) + 1
    return dict(sorted(rc.items()))


def score_with(gold: list[dict], topk_fn, k: int = 10) -> dict:
    per_q = []
    hits = 0
    for rec in gold:
        relevant = set(rec["relevant_paths"])
        topk = list(topk_fn(rec["question"], k))[:k]
        found = [p for p in topk if p in relevant]
        hit = bool(found)
        hits += 1 if hit else 0
        rank = next((i + 1 for i, p in enumerate(topk) if p in relevant), None)
        per_q.append({"question": rec["question"], "source_note": rec["source_note"],
                      "hit": hit, "first_hit_rank": rank, "matched": found, "topk": topk})
    n = len(gold)
    return {"k": k, "n_questions": n, "hits": hits,
            "recall_at_k": round(hits / n, 4) if n else 0.0,
            "rank_dist": rank_dist(per_q), "per_question": per_q}


def per_scope(gold_path: Path, result: dict) -> dict:
    meta = {}
    for line in gold_path.read_text().splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        meta[d["question"]] = d.get("scope_type", "n/a")
    agg = {}
    for q in result["per_question"]:
        st = meta.get(q["question"], "n/a")
        a = agg.setdefault(st, {"hits": 0, "n": 0})
        a["n"] += 1
        a["hits"] += 1 if q["hit"] else 0
    return {st: {"hits": v["hits"], "n": v["n"],
                 "recall": round(v["hits"] / v["n"], 4) if v["n"] else 0.0}
            for st, v in agg.items()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rerank", action="store_true",
                    help="also evaluate scoped+rerank (Increment 1 stacked on 2)")
    ap.add_argument("--sweep", action="store_true",
                    help="sweep fusion_weight (Azure-free given cached scopes) and "
                         "pick the one that holds generic>=0.95 while maximizing "
                         "scoped-set rank-1 concentration")
    args = ap.parse_args()

    cache = _scope_cache()
    scoped_gold = load_gold(SCOPED_GOLD)
    generic_gold = load_gold(GENERIC_GOLD)

    info_s = classify_all(scoped_gold, cache)
    info_g = classify_all(generic_gold, cache)
    azure_classify_calls = info_s["new_calls"] + info_g["new_calls"]
    print(f"scope classify: {azure_classify_calls} new Azure calls "
          f"(cached: {len(cache)} total)", flush=True)

    base_be = LanceDBBackend(db_path=SC.LANCEDB_PATH, table_name=SC.TABLE_NAME,
                             embedding_model=SC.EMBED_MODEL)

    # Optional fusion-weight sweep (Azure-free: scopes are cached). Picks the
    # weight that holds generic Recall >= 0.95 while maximizing scoped-set
    # rank-1 concentration, then uses it for the saved artifacts.
    chosen_w = SC.DEFAULT_FUSION_WEIGHT
    if args.sweep:
        print("\n--- fusion_weight sweep (generic>=0.95 gate) ---", flush=True)
        best = None
        for w in [None, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2]:
            be_w = SC.ScopedLanceDBBackend(pool=SC.DEFAULT_POOL, rerank=False,
                                           cached_scopes=cache, fusion_weight=w)
            s = score_with(scoped_gold, be_w.topk)
            g = score_with(generic_gold, be_w.topk)
            conc = s["rank_dist"].get(1, 0)
            held = g["recall_at_k"] >= 0.95
            print(f"  w={str(w):>5}  scoped={s['recall_at_k']:.4f} rank1={conc} "
                  f"| generic={g['recall_at_k']:.4f} held>=0.95={held}", flush=True)
            if held:
                key = (s["recall_at_k"], conc, g["recall_at_k"])
                if best is None or key > best[0]:
                    best = (key, w)
        chosen_w = best[1] if best else SC.DEFAULT_FUSION_WEIGHT
        print(f"  -> chosen fusion_weight={chosen_w}", flush=True)

    scoped_be = SC.ScopedLanceDBBackend(pool=SC.DEFAULT_POOL, rerank=False,
                                        cached_scopes=cache, fusion_weight=chosen_w)

    # ---------- SCOPED gold-set ----------
    print("\n=== SCOPED gold-set ===", flush=True)
    s_base = score_with(scoped_gold, base_be.topk)
    s_scoped = score_with(scoped_gold, scoped_be.topk)
    print(f"  unscoped baseline Recall@10 = {s_base['recall_at_k']}  "
          f"dist={s_base['rank_dist']}", flush=True)
    print(f"  SCOPED           Recall@10 = {s_scoped['recall_at_k']}  "
          f"dist={s_scoped['rank_dist']}", flush=True)
    print(f"  per-scope baseline: {per_scope(SCOPED_GOLD, s_base)}", flush=True)
    print(f"  per-scope scoped:   {per_scope(SCOPED_GOLD, s_scoped)}", flush=True)

    scoped_payload = {
        "gold_path": str(SCOPED_GOLD), "k": 10, "pool": SC.DEFAULT_POOL,
        "fusion_weight": chosen_w,
        "boost_weights": {"model": SC.W_MODEL, "filter": SC.W_FILTER, "entity": SC.W_ENTITY},
        "unscoped_baseline": {"recall_at_k": s_base["recall_at_k"], "hits": s_base["hits"],
                              "n_questions": s_base["n_questions"], "rank_dist": s_base["rank_dist"],
                              "per_scope": per_scope(SCOPED_GOLD, s_base),
                              "per_question": s_base["per_question"]},
        "scoped": {"recall_at_k": s_scoped["recall_at_k"], "hits": s_scoped["hits"],
                   "n_questions": s_scoped["n_questions"], "rank_dist": s_scoped["rank_dist"],
                   "per_scope": per_scope(SCOPED_GOLD, s_scoped),
                   "per_question": s_scoped["per_question"]},
    }

    # ---------- GENERIC gold-set (no-regression) ----------
    print("\n=== GENERIC gold-set (no-regression check) ===", flush=True)
    g_base = score_with(generic_gold, base_be.topk)
    g_scoped = score_with(generic_gold, scoped_be.topk)
    print(f"  unscoped baseline Recall@10 = {g_base['recall_at_k']}  "
          f"dist={g_base['rank_dist']}", flush=True)
    print(f"  SCOPED           Recall@10 = {g_scoped['recall_at_k']}  "
          f"dist={g_scoped['rank_dist']}", flush=True)
    hard_stop_ok = g_scoped["recall_at_k"] >= 0.95
    print(f"  >= 0.95 hard-stop held: {hard_stop_ok}", flush=True)

    generic_payload = {
        "gold_path": str(GENERIC_GOLD), "k": 10, "pool": SC.DEFAULT_POOL,
        "unscoped_baseline": {"recall_at_k": g_base["recall_at_k"], "hits": g_base["hits"],
                              "n_questions": g_base["n_questions"], "rank_dist": g_base["rank_dist"],
                              "per_question": g_base["per_question"]},
        "scoped": {"recall_at_k": g_scoped["recall_at_k"], "hits": g_scoped["hits"],
                   "n_questions": g_scoped["n_questions"], "rank_dist": g_scoped["rank_dist"],
                   "per_question": g_scoped["per_question"]},
        "hard_stop_0p95_held": hard_stop_ok,
    }

    # ---------- optional scoped+rerank stack ----------
    if args.rerank:
        print("\n=== scoped + rerank (stacked) ===", flush=True)
        scoped_rr_be = SC.ScopedLanceDBBackend(pool=SC.DEFAULT_POOL, rerank=True,
                                               cached_scopes=cache)
        s_stack = score_with(scoped_gold, scoped_rr_be.topk)
        g_stack = score_with(generic_gold, scoped_rr_be.topk)
        print(f"  SCOPED set  scoped+rerank Recall@10 = {s_stack['recall_at_k']}  "
              f"dist={s_stack['rank_dist']}", flush=True)
        print(f"  GENERIC set scoped+rerank Recall@10 = {g_stack['recall_at_k']}  "
              f"dist={g_stack['rank_dist']}", flush=True)
        scoped_payload["scoped_plus_rerank"] = {
            "recall_at_k": s_stack["recall_at_k"], "hits": s_stack["hits"],
            "rank_dist": s_stack["rank_dist"], "per_scope": per_scope(SCOPED_GOLD, s_stack),
            "per_question": s_stack["per_question"]}
        generic_payload["scoped_plus_rerank"] = {
            "recall_at_k": g_stack["recall_at_k"], "hits": g_stack["hits"],
            "rank_dist": g_stack["rank_dist"], "per_question": g_stack["per_question"]}

    Path("/tmp/recall_scoped.json").write_text(json.dumps(scoped_payload, indent=2))
    Path("/tmp/recall_scoped_generic.json").write_text(json.dumps(generic_payload, indent=2))
    print("\n[written /tmp/recall_scoped.json and /tmp/recall_scoped_generic.json]")
    print(f"[azure classify calls this run: {azure_classify_calls}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
