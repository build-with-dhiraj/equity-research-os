#!/usr/bin/env python3
"""Free-form semantic-query CLI for the Munger/Buffett brain (grilling exercise).

A tiny, self-contained, READ-ONLY companion to 32_consult_brain.py. Where the
consult engine expands a *stock + pipeline step* into 2-3 model-aware questions,
this CLI runs ONE arbitrary free-form question against the brain and prints the
top-k matching atomics — handy for stress-testing / "grilling" the corpus with
prompts like "how does a consumer-brand moat erode over time?".

WHAT IT REUSES (imports, never reimplements)
--------------------------------------------
Everything that defines the brain's retrieval *semantics* comes from
32_consult_brain.py, loaded via that file's own `_load`/`_mod` dynamic-import
pattern (digit-prefixed filenames can't be plain-imported):
  * `_allowed_for(corpus)`  — the corpus-scope path-allow regex (binding /
    perspectives / canon / blended). The `_allowed_for` regex is the SINGLE
    source of truth; this file never re-compiles a corpus regex.
  * `_layer_weight(vault_path)` — the per-layer RRF down-weight (binding 1.0,
    perspectives 0.85, canon 0.65) so a `blended` ranking matches the consult
    engine's blend semantics (binding wins on a tie).
  * `RRF_C`, `CORPORA`, `_build_principle`, `_extract_claim` — the same merge
    constant, corpus list, and claim/principle extraction the CLI uses.
  * `29_vault_chat` (loaded via the same helper) for `_resolve_to_disk` /
    `_split_frontmatter` so we can surface `source_layer` / `source_origin` /
    `analyst_role` from a note's frontmatter (these aren't on the principle dict).

RETRIEVAL ROUTE
---------------
Free-form, single question -> PLAIN hybrid (FTS + vector) via the brain-eval
`LanceDBBackend`, exactly the backend 33_brain_server's non-scoped /answer path
uses (`self.scoped._be`). No scope classifier, no GPT rerank, 0 Azure calls.
The single ranked list is then corpus-filtered + per-layer-weighted into an RRF
score by rank, mirroring the consult engine's merge loop for one question.

Cold load is acceptable (the consult CLI loads the backend directly too). This
file does NOT touch the warm daemon, the vault, the LanceDB index, or 26/29/30/
31/32/33 — it only QUERIES.

CLI
---
    grill_query.py --query "how does a consumer-brand moat erode over time?"
        [--corpus blended]   # {binding,perspectives,canon,blended}, default blended
        [--k 10]             # default 10
        [--role moat]        # optional analyst_role filter (forensic|valuation|
                             #   moat|capital-allocation|behavioral|banks|...)
        [--json]             # emit JSON instead of text

Read-only. Nothing here mutates a note or the index.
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
VAULT = REPO_ROOT / "vault"
LANCEDB_PATH = VAULT / ".lancedb"
TABLE_NAME = "items"
EMBED_MODEL = "BAAI/bge-small-en-v1.5"

sys.path.insert(0, str(SCRIPT_DIR))


# ---------------------------------------------------------------------------
# Load 32_consult_brain via ITS OWN dynamic-import pattern, then reuse its
# helpers verbatim. We do not re-derive _allowed_for, _layer_weight, RRF_C,
# CORPORA, _build_principle or _extract_claim — they come from `cb`.
# ---------------------------------------------------------------------------

def _load(modname: str, filename: str):
    """Mirror 32_consult_brain._load — exec a digit-prefixed module by path."""
    path = SCRIPT_DIR / filename
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cb = _load("consult_brain", "32_consult_brain.py")   # the retrieval semantics
vc = _load("vault_chat", "29_vault_chat.py")          # disk-resolution helpers


def _frontmatter_meta(vault_path: str) -> dict:
    """Surface source_layer / source_origin / analyst_role from a note's
    frontmatter. These aren't on _build_principle's dict, so we read them from
    disk via 29_vault_chat's helpers (no new parser, read-only)."""
    disk = vc._resolve_to_disk(vault_path)
    if not disk.is_file():
        return {"source_layer": None, "source_origin": None, "analyst_role": None}
    fm, _ = vc._split_frontmatter(
        disk.read_text(encoding="utf-8", errors="replace"))
    return {
        "source_layer": fm.get("source_layer"),
        "source_origin": fm.get("source_origin"),
        "analyst_role": fm.get("analyst_role"),
    }


# ---------------------------------------------------------------------------
# The single free-form query
# ---------------------------------------------------------------------------

def grill_query(query: str, corpus: str = "blended", k: int = 10,
                role: str | None = None) -> list[dict]:
    """Run ONE free-form query, return up to k ranked principle dicts.

    Route: plain hybrid (FTS+vector) via the brain-eval LanceDBBackend — the same
    backend 33_brain_server's non-scoped /answer path uses. The single ranked list
    is corpus-filtered with cb._allowed_for and per-layer-weighted with
    cb._layer_weight into an RRF-by-rank score, identical to the consult engine's
    merge loop for a single question.

    Args:
        query:  free-form natural-language question.
        corpus: one of cb.CORPORA — {binding, perspectives, canon, blended}.
        k:      number of principles to return.
        role:   optional analyst_role filter (exact match on frontmatter
                analyst_role); None/"" = no role filter.

    Returns a list of dicts:
        {rank, score, vault_path, source_layer, analyst_role, source_origin, claim}
    """
    allowed = cb._allowed_for(corpus)   # validates corpus; raises on unknown
    role = (role or "").strip() or None

    # Over-fetch a wide pool so the corpus + role filters still leave >= k.
    # Role-filtered queries need a wider net (a single analyst_role is a small
    # slice of the corpus), so widen the fetch when --role is set.
    fetch_n = max(8 * k + 40, 80)
    if role is not None:
        fetch_n = max(fetch_n, 30 * k + 100)

    from obsidian_brain_eval.backends import LanceDBBackend
    backend = LanceDBBackend(db_path=LANCEDB_PATH, table_name=TABLE_NAME,
                             embedding_model=EMBED_MODEL)
    paths = backend.topk(query, fetch_n)

    # Single-question RRF: corpus-filter, then weight by layer / (RRF_C + rank).
    # This is exactly cb.consult_brain's merge loop with one per-question list.
    rrf: dict[str, float] = {}
    for rank, p in enumerate(paths):
        if not allowed.match(p):
            continue
        rrf[p] = cb._layer_weight(p) / (cb.RRF_C + rank)
    ordered = sorted(rrf, key=lambda p: (-rrf[p], p))

    out: list[dict] = []
    for p in ordered:
        pr = cb._build_principle(p, vc)
        if pr is None:                 # does not resolve on disk -> never cite
            continue
        meta = _frontmatter_meta(p)
        # Inclusive role filter (cb._role_admits, single source of truth): keep a
        # note if its analyst_role matches OR it sits in an untagged layer
        # (binding/perspectives). This NARROWS to role-relevant material without
        # suppressing the perspectives/binding layers, which carry analyst_role:
        # null and would otherwise be silently dropped (the over-filter bug).
        if not cb._role_admits(p, meta["analyst_role"], role):
            continue
        out.append({
            "rank": len(out) + 1,
            "score": round(rrf[p], 6),
            "vault_path": p,
            "source_layer": meta["source_layer"],
            "analyst_role": meta["analyst_role"],
            "source_origin": meta["source_origin"],
            "claim": pr["claim"],
        })
        if len(out) >= k:
            break
    return out


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _render(query: str, corpus: str, role: str | None, items: list[dict]) -> str:
    head = f"GRILL QUERY — {query!r}   corpus: {corpus}"
    if role:
        head += f"   role: {role}"
    lines = [head, ""]
    if not items:
        lines.append("  [no atomics matched — corpus/role too narrow or vault is "
                     "thin here; do not fabricate]")
        return "\n".join(lines)
    for it in items:
        layer = it["source_layer"] or "binding"
        role_tag = f"  role={it['analyst_role']}" if it["analyst_role"] else ""
        lines.append(f"{it['rank']:>2}. score={it['score']:.6f}  "
                     f"{it['vault_path']}")
        lines.append(f"     layer={layer}{role_tag}")
        lines.append(f"     claim: {it['claim']}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Run ONE free-form semantic query against the brain and "
                    "print the top-k matching atomics (read-only).")
    ap.add_argument("--query", required=True, help="free-form question")
    ap.add_argument("--corpus", default="blended", choices=cb.CORPORA,
                    help="retrieval scope (default blended). binding=mentors/ +"
                         " _synthesis only; perspectives/canon = the external "
                         "layers; blended mixes all three with the per-layer "
                         "down-weight.")
    ap.add_argument("--k", type=int, default=10, help="number of atomics (default 10)")
    ap.add_argument("--role", default=None,
                    help="optional analyst_role filter (forensic|valuation|moat|"
                         "capital-allocation|behavioral|banks|...). Absent = no "
                         "role filter.")
    ap.add_argument("--json", action="store_true",
                    help="emit JSON instead of text")
    args = ap.parse_args()

    items = grill_query(args.query, corpus=args.corpus, k=args.k, role=args.role)
    if args.json:
        print(json.dumps(items, indent=2, ensure_ascii=False))
    else:
        print(_render(args.query, args.corpus, args.role, items))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
