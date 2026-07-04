#!/usr/bin/env python3
"""Build a SCOPED gold-set (~25 Qs) for Increment 2 (metadata-scoped retrieval).

The generic vault-gold.jsonl tests topical recall. This set tests SCOPE: queries
that should be won by filtering on the L3 metadata the index already carries
(applies_to_model / applies_to_filter / entities). For each (scope_type,
scope_value) we pull the real notes that carry that tag, show their claims/titles
to Azure, and ask it to write ONE natural question whose answer those scoped notes
provide. The pinned relevant_paths ARE those scoped notes — so Increment 2's
metadata filter can demonstrably lift Recall over the unscoped baseline.

Output JSONL matches vault-gold.jsonl shape:
  {question, source_note, relevant_paths, title, scope_type, scope_value}
(the two extra keys are ignored by score(); they document what each Q tests.)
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

SCRIPT_DIR = Path(__file__).resolve().parent
VAULT = REPO_ROOT / "vault"
LANCEDB_PATH = VAULT / ".lancedb"
TABLE_NAME = "items"
OUT = REPO_ROOT / "data/manifests/vault-gold-scoped.jsonl"

sys.path.insert(0, str(SCRIPT_DIR))
import azure_llm  # noqa: E402


def has_tok(val, tok: str) -> bool:
    if not val:
        return False
    if isinstance(val, str):
        val = [val]
    for x in (val if isinstance(val, (list, tuple)) else [val]):
        if tok in str(x).replace(",", " ").split():
            return True
    return False


def claim_of(path: str) -> str:
    """Pull the title + first claim line from a note for the prompt context."""
    disk = (REPO_ROOT / path).resolve()
    if not disk.is_file():
        return Path(path).stem
    txt = disk.read_text(encoding="utf-8", errors="replace")
    fm_title = ""
    claim = ""
    if txt.startswith("---\n"):
        end = txt.find("\n---\n", 4)
        if end != -1:
            fm = txt[4:end]
            mt = re.search(r"^title:\s*(.+)$", fm, re.MULTILINE)
            if mt:
                fm_title = mt.group(1).strip().strip("'\"")
            mc = re.search(r"^claim:\s*(.+)$", fm, re.MULTILINE)
            if mc:
                claim = mc.group(1).strip().strip("'\"")
            body = txt[end + 5:]
        else:
            body = txt
    else:
        body = txt
    if not claim:
        for line in body.splitlines():
            line = line.strip()
            if line and not line.startswith("#") and not line.startswith(">"):
                claim = line[:200]
                break
    title = fm_title or Path(path).stem.replace("-", " ")
    return f"{title} — {claim}".strip(" —")


GEN_SYSTEM = """You write evaluation questions for a Munger/Buffett investing \
knowledge base. Given a SCOPE (a business model, an investing filter, or a company) \
and several real notes that carry that scope tag, write ONE natural, specific question \
a serious investor would ask, whose answer is exactly the wisdom in those scoped notes.

Rules:
- The question must be answerable FROM the given notes and must be clearly tied to the \
scope (mention the model/filter/company naturally).
- Make it the kind of query where pulling ONLY the scoped notes beats a generic search.
- One sentence. No preamble. Output ONLY the question text."""


def gen_question(scope_type: str, scope_value: str, note_paths: list[str]) -> str:
    claims = "\n".join(f"- {claim_of(p)}" for p in note_paths)
    label = {
        "model": f'business model "{scope_value}"',
        "filter": f'investing filter "{scope_value}"',
        "entity": f'company "{scope_value}"',
    }[scope_type]
    user = (
        f"SCOPE: {label}\n\n"
        f"SCOPED NOTES (the answer lives here):\n{claims}\n\n"
        "Write the one-sentence question now."
    )
    out = azure_llm.chat(
        [{"role": "system", "content": GEN_SYSTEM},
         {"role": "user", "content": user}],
        temperature=0.3, max_tokens=120,
    ).strip()
    out = out.strip().strip('"').strip()
    return out.split("\n")[0].strip()


def main() -> int:
    import lancedb
    tbl = lancedb.connect(str(LANCEDB_PATH)).open_table(TABLE_NAME)
    rows = tbl.search().limit(3000).to_list()

    def scoped_notes(field: str, tok: str, *, atomic_only: bool, n: int) -> list[str]:
        out = []
        for r in rows:
            vp = r.get("vault_path") or ""
            if atomic_only and "/atomic/" not in vp:
                continue
            if has_tok(r.get(field), tok):
                out.append(vp)
        # stable, de-duped
        seen, dedup = set(), []
        for p in out:
            if p not in seen:
                seen.add(p)
                dedup.append(p)
        return dedup[:n]

    # (scope_type, field, scope_value, atomic_only, n_relevant, n_context)
    plan = [
        # MODEL-scoped (atomics carry these) — ~8
        ("model", "applies_to_model", "bank", True, 6, 5),
        ("model", "applies_to_model", "insurance", True, 6, 5),
        ("model", "applies_to_model", "consumer-brand", True, 6, 5),
        ("model", "applies_to_model", "commodity-cyclical", True, 5, 5),
        ("model", "applies_to_model", "utility-psu", True, 5, 5),
        ("model", "applies_to_model", "bank", True, 8, 6),       # 2nd bank angle
        ("model", "applies_to_model", "insurance", True, 8, 6),  # 2nd insurance angle
        ("model", "applies_to_model", "consumer-brand", True, 8, 6),
        # FILTER-scoped (atomics) — ~8
        ("filter", "applies_to_filter", "management", True, 6, 6),
        ("filter", "applies_to_filter", "moat", True, 6, 6),
        ("filter", "applies_to_filter", "owner-earnings", True, 6, 6),
        ("filter", "applies_to_filter", "circle", True, 6, 6),
        ("filter", "applies_to_filter", "margin-of-safety", True, 6, 6),
        ("filter", "applies_to_filter", "opportunity-cost", True, 6, 6),
        ("filter", "applies_to_filter", "management", True, 8, 6),  # 2nd mgmt angle
        ("filter", "applies_to_filter", "moat", True, 8, 6),        # 2nd moat angle
        # ENTITY-scoped (mostly raw transcripts) — ~9
        ("entity", "entities", "see-s-candies", False, 6, 6),
        ("entity", "entities", "coca-cola-co", False, 5, 5),
        ("entity", "entities", "geico", False, 6, 6),
        ("entity", "entities", "wells-fargo", False, 6, 6),
        ("entity", "entities", "american-express-co", False, 5, 5),
        ("entity", "entities", "apple-inc", False, 5, 5),
        ("entity", "entities", "berkshire-hathaway", False, 6, 6),
        ("entity", "entities", "float", False, 5, 5),
        ("entity", "entities", "benjamin-graham", False, 4, 4),
    ]

    # Pre-embed every tagged note set is expensive; instead embed the QUESTION
    # and rank the tagged subset by vector similarity to it, so relevant_paths
    # are the notes that actually answer the generated question (not arbitrary
    # first-N tagged notes). This makes the gold-set self-consistent.
    from fastembed import TextEmbedding
    embedder = TextEmbedding("BAAI/bge-small-en-v1.5")

    def vec_of(texts):
        return list(embedder.embed(texts))

    # cache note vectors via the index's stored vectors (avoid re-embedding bodies)
    vec_by_path = {r["vault_path"]: r.get("vector") for r in rows}

    import math
    def cos(a, b):
        if a is None or b is None:
            return -1.0
        s = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a)) or 1.0
        nb = math.sqrt(sum(y * y for y in b)) or 1.0
        return s / (na * nb)

    records = []
    seen_q = set()
    for scope_type, field, scope_value, atomic_only, n_rel, n_ctx in plan:
        # Pull a LARGER candidate set of tagged notes (the answer pool).
        candidate_pool = scoped_notes(field, scope_value, atomic_only=atomic_only, n=60)
        if len(candidate_pool) < 2:
            print(f"  [skip] {scope_type}:{scope_value} only {len(candidate_pool)} notes", flush=True)
            continue
        context_notes = candidate_pool[:n_ctx]
        try:
            q = gen_question(scope_type, scope_value, context_notes)
        except Exception as exc:  # noqa: BLE001
            print(f"  [err] {scope_type}:{scope_value}: {exc}", flush=True)
            continue
        if not q or q.lower() in seen_q:
            print(f"  [dup/empty] {scope_type}:{scope_value}", flush=True)
            continue
        seen_q.add(q.lower())
        # Pin relevant_paths = the n_rel tagged notes most similar to the QUESTION.
        qvec = vec_of([q])[0]
        ranked = sorted(candidate_pool,
                        key=lambda p: cos(vec_by_path.get(p), qvec), reverse=True)
        relevant = ranked[:n_rel]
        rec = {
            "question": q,
            "source_note": relevant[0],
            "relevant_paths": relevant,
            "title": Path(relevant[0]).stem,
            "scope_type": scope_type,
            "scope_value": scope_value,
        }
        records.append(rec)
        print(f"  [ok] {scope_type}:{scope_value:20} ({len(relevant)} paths)  {q[:60]}", flush=True)

    OUT.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    by_type = {}
    for r in records:
        by_type[r["scope_type"]] = by_type.get(r["scope_type"], 0) + 1
    print(f"\nWrote {len(records)} scoped questions to {OUT}")
    print(f"breakdown: {by_type}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
