#!/usr/bin/env python3
"""Grounded, cited "chat with the vault" over the Obsidian wisdom vault.

Retrieves top-k notes from the pre-built LanceDB hybrid index (FTS + bge-small
vectors, the same backend obsidian-brain-eval measures at Recall@10 = 0.975),
assembles a grounded context with traceable citations, and synthesizes a cited
answer with Azure GPT-4.1. The model is instructed to answer ONLY from the
retrieved context and to refuse rather than fabricate.

Usage:
    python 29_vault_chat.py "your question" [--k 10]
        [--mentor charlie-munger|warren-buffett] [--json-out PATH]

Read-only on the vault and the index. Nothing here mutates a vault note.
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
import json
import re
import sys
from pathlib import Path

import yaml

# --- paths -----------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
VAULT = REPO_ROOT / "vault"
LANCEDB_PATH = VAULT / ".lancedb"
TABLE_NAME = "items"
EMBED_MODEL = "BAAI/bge-small-en-v1.5"

sys.path.insert(0, str(SCRIPT_DIR))
import azure_llm  # noqa: E402  (local helper)

# Principle-bearing notes only — same pattern 32_consult_brain._ALLOWED uses.
# A module-level copy (not a cross-module import) so the cold chat path stays
# dependency-light. Used by the atomic-floor blend to partition the pool into
# mentor atomics/raws (+ _synthesis) vs. dossier/position/MOC grounding.
_ALLOWED = re.compile(r"^vault/(mentors/[^/]+/(atomic|raw)/|_synthesis/)")

# Reuse the canonical brain-eval retrieval backend so we stay consistent with
# the measured 0.975 system rather than reimplementing hybrid search.
from obsidian_brain_eval.backends import LanceDBBackend  # noqa: E402


def _load_reranker_module():
    """Load the Increment-1 reranker module (filename starts with a digit, so it
    can't be a plain import). Cached after first load."""
    import importlib.util
    global _RERANKER_MOD
    try:
        return _RERANKER_MOD
    except NameError:
        pass
    path = SCRIPT_DIR / "30_vault_reranker.py"
    spec = importlib.util.spec_from_file_location("vault_reranker", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _RERANKER_MOD = mod
    return mod


def _load_scoped_module():
    """Load the Increment-2 metadata-scoped module (digit-prefixed filename)."""
    import importlib.util
    global _SCOPED_MOD
    try:
        return _SCOPED_MOD
    except NameError:
        pass
    path = SCRIPT_DIR / "31_vault_scoped.py"
    spec = importlib.util.spec_from_file_location("vault_scoped", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _SCOPED_MOD = mod
    return mod


# ---------------------------------------------------------------------------
# Note loading / citation handle construction
# ---------------------------------------------------------------------------

_ANCHOR_TS = re.compile(r"\^(ts-\d+)\b")
_ANCHOR_P = re.compile(r"\^(p-\d+)\b")


def _split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    try:
        fm = yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError:
        return {}, text
    if not isinstance(fm, dict):
        return {}, text
    return fm, text[end + 5:]


def _resolve_to_disk(vault_path: str) -> Path:
    """index vault_path (repo-relative, e.g. 'vault/mentors/.../foo.md') -> abs path."""
    return (REPO_ROOT / vault_path).resolve()


def _slug(vault_path: str) -> str:
    return Path(vault_path).stem


def _first_anchor(body: str) -> str | None:
    """Nearest usable block anchor: first ^ts-<sec> or ^p-<n> present in the note."""
    m = _ANCHOR_TS.search(body) or _ANCHOR_P.search(body)
    return m.group(1) if m else None


def build_source(vault_path: str, score: float | None) -> dict:
    """Load a retrieved note and construct its citation handle + traceability."""
    disk = _resolve_to_disk(vault_path)
    slug = _slug(vault_path)
    src: dict = {
        "slug": slug,
        "vault_path": vault_path,
        "resolves": disk.is_file(),
        "anchor": None,
        "mentor": None,
        "note_type": None,
        "source_note": None,       # atomic -> the raw transcript it came from
        "citation": f"[[{slug}]]",
        "score": score,
    }
    if not disk.is_file():
        return src

    fm, body = _split_frontmatter(disk.read_text(encoding="utf-8", errors="replace"))
    src["mentor"] = fm.get("mentor")
    note_type = fm.get("note_type")
    src["note_type"] = note_type

    if note_type == "atomic":
        # Surface the raw transcript chain so the citation is traceable.
        sn = fm.get("source_note")
        if isinstance(sn, str):
            src["source_note"] = sn.strip()        # already a [[wikilink]]
        # atomics cite as the bare slug
        src["citation"] = f"[[{slug}]]"
    else:
        # raw note -> attach nearest block anchor if the note carries one
        anchor = _first_anchor(body)
        if anchor:
            src["anchor"] = anchor
            src["citation"] = f"[[{slug}#^{anchor}]]"
        else:
            src["citation"] = f"[[{slug}]]"
    return src


def load_body_for_context(vault_path: str, max_chars: int = 4000) -> str:
    disk = _resolve_to_disk(vault_path)
    if not disk.is_file():
        return ""
    _, body = _split_frontmatter(disk.read_text(encoding="utf-8", errors="replace"))
    body = body.strip()
    # Drop obviously-binary/garbled bodies (some scraped letters are unreadable).
    printable = sum(c.isprintable() or c in "\n\t" for c in body[:1000])
    if body and printable / max(1, len(body[:1000])) < 0.8:
        body = "[note body unavailable / not machine-readable]"
    return body[:max_chars]


# ---------------------------------------------------------------------------
# Retrieval (brain-eval backend) + full-row scores
# ---------------------------------------------------------------------------

def _blend_atomic_floor(paths: list[str], k: int,
                        atomic_floor: int | None) -> list[str]:
    """Deterministic post-retrieval blend (0 Azure). Given a wider hybrid-ordered
    pool, return exactly k paths that guarantee a floor of mentor atomics sits
    ABOVE the dossier/position/MOC grounding, without evicting grounding when the
    pool is large enough to carry both.

    - Partition (preserving hybrid order): `atomics` = paths matching _ALLOWED
      (mentor atomic/raw + _synthesis); `grounding` = everything else.
    - floor = atomic_floor if given else k//2, clamped to >=1.
    - Reserve `floor` top atomics, fill the rest with top grounding; BACKFILL from
      the other bucket if either is thin, so we never return < k when the pool
      has >= k. Atomics are emitted FIRST so the sharpest principles lead context.
    - atomic_floor=0 short-circuits to the exact pre-blend behavior (top-k of the
      hybrid order) — the escape hatch.
    """
    if atomic_floor == 0:
        return paths[:k]
    floor = atomic_floor if atomic_floor is not None else k // 2
    floor = max(1, floor)
    atomics = [p for p in paths if _ALLOWED.match(p)]
    grounding = [p for p in paths if not _ALLOWED.match(p)]
    n_atomic = min(floor, len(atomics), k)
    chosen_atomic = atomics[:n_atomic]
    remaining = k - len(chosen_atomic)
    chosen_grounding = grounding[:remaining]
    # Backfill: if grounding was thin, pull more atomics; if still short, pull
    # more grounding. Never exceed k; never return < k when the pool has >= k.
    if len(chosen_grounding) < remaining:
        extra = atomics[n_atomic:n_atomic + (remaining - len(chosen_grounding))]
        chosen_atomic = chosen_atomic + extra
    deficit = k - (len(chosen_atomic) + len(chosen_grounding))
    if deficit > 0:
        used = set(chosen_atomic) | set(chosen_grounding)
        chosen_grounding = chosen_grounding + [
            p for p in grounding[remaining:] if p not in used][:deficit]
    return (chosen_atomic + chosen_grounding)[:k]


def retrieve(question: str, k: int, mentor: str | None, rerank: bool = False,
             scoped: bool = True, atomic_floor: int | None = None) -> list[dict]:
    """Return ordered list of {vault_path, score} via the brain-eval LanceDB backend.

    The backend itself returns only vault_path strings (its eval contract). We
    over-fetch when a mentor filter is requested, then filter by the note's
    mentor frontmatter to preserve the hybrid ranking order. Scores are looked
    up from the table for transparency.

    rerank: opt-in. When True, swap the hybrid backend for the Increment-1 Azure
    GPT reranker (RerankLanceDBBackend), which fetches a wider pool, reranks with
    one Azure call, and RRF-blends with the hybrid order. On vault-gold this held
    Recall@10 = 1.000 while concentrating hits at ranks 1-2.

    scoped: opt-in. When True, use the Increment-2 metadata-scoped backend
    (ScopedLanceDBBackend): one Azure call classifies the question's scope
    (model/filter/entity), then candidates are augmented from the index's scope
    columns and boosted. On a scoped gold-set this lifted Recall@10 0.84 -> 0.92
    (entity 0.78 -> 1.00) while holding the generic gold-set at 0.975. Conceptual
    questions are detected as unscoped and pass through to pure hybrid untouched.
    If both flags are set, scoped runs with its own internal rerank stage.

    Default path is UNCHANGED (both False keeps the measured 0.975 hybrid path).
    """
    if scoped:
        _sc = _load_scoped_module()
        backend = _sc.ScopedLanceDBBackend(rerank=rerank)
    elif rerank:
        # Lazy load so the default chat path never pays the reranker's import cost.
        _vr = _load_reranker_module()
        backend = _vr.RerankLanceDBBackend()
    else:
        backend = LanceDBBackend(
            db_path=LANCEDB_PATH,
            table_name=TABLE_NAME,
            embedding_model=EMBED_MODEL,
        )
    # Over-fetch a wider pool: k*6 when filtering by mentor (so we still land k
    # after the mentor cut); max(k, 30) otherwise so the atomic-floor blend has a
    # real atomics-vs-grounding pool to partition.
    fetch_k = k * 6 if mentor else max(k, 30)
    paths = backend.topk(question, fetch_k)

    # Build score lookup from the same table (vector search distances).
    score_by_path: dict[str, float] = {}
    try:
        import lancedb
        from fastembed import TextEmbedding
        tbl = lancedb.connect(str(LANCEDB_PATH)).open_table(TABLE_NAME)
        vec = next(iter(TextEmbedding(EMBED_MODEL).embed([question])))
        for row in tbl.search(vec).limit(max(fetch_k, 30)).to_list():
            vp = row.get("vault_path")
            if vp and vp not in score_by_path:
                score_by_path[vp] = float(row.get("_distance", row.get("_score", 0.0)))
    except Exception:
        pass

    if mentor:
        # Mentor-scoped path UNCHANGED: filter the wider pool by mentor, cut at k.
        out: list[dict] = []
        for vp in paths:
            disk = _resolve_to_disk(vp)
            if not disk.is_file():
                continue
            fm, _ = _split_frontmatter(disk.read_text(encoding="utf-8", errors="replace"))
            if fm.get("mentor") != mentor:
                continue
            out.append({"vault_path": vp, "score": score_by_path.get(vp)})
            if len(out) >= k:
                break
        return out

    # No mentor filter: apply the deterministic atomic-floor blend over the wider
    # pool, then annotate scores preserving the blended order.
    final = _blend_atomic_floor(paths, k, atomic_floor)
    return [{"vault_path": vp, "score": score_by_path.get(vp)} for vp in final]


# ---------------------------------------------------------------------------
# Synthesis
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are a careful research assistant answering questions about the \
investing wisdom of Charlie Munger and Warren Buffett, using ONLY the retrieved vault \
notes provided to you.

HARD RULES:
1. Answer ONLY from the CONTEXT below. Do not use outside knowledge.
2. Attach an inline citation to EVERY claim, using the exact citation handle given for \
that note: `[[slug]]` for atomic notes, or `[[slug#^anchor]]` for raw notes that have an \
anchor. Use the handles verbatim as shown in the CONTEXT block headers. Never invent a \
slug or anchor that is not shown.
3. Do NOT fabricate quotes. Only present words as Munger's or Buffett's if they appear in \
the provided note text. If you quote, quote exactly and cite.
4. If the retrieved context does not actually answer the question, say so plainly \
(e.g. "The retrieved notes do not directly answer this.") and do NOT manufacture an answer.
5. Be concise and direct. Synthesize across notes; do not just list them."""


TERSE_SYSTEM_PROMPT = """You are a careful investing analyst channeling Charlie \
Munger and Warren Buffett, answering ONLY from the retrieved vault notes provided.

Output EXACTLY this shape and nothing else:
VERDICT: <one of BUY / HOLD / AVOID> - <one tight clause, max ~15 words>
1. <reason> [[slug]] or [[slug#^anchor]]
2. <reason> [[slug]] or [[slug#^anchor]]

HARD RULES:
1. Use ONLY the CONTEXT. No outside knowledge. No fabricated quotes.
2. EVERY reason line must end with a real citation handle copied verbatim from a \
CONTEXT block header (`[[slug]]` or `[[slug#^anchor]]`). Never invent a slug/anchor.
3. Exactly two reasons. Keep the whole answer under ~80 words.
4. If the context does not support a verdict, output `VERDICT: AVOID - retrieved \
notes do not address this` and give the two closest notes as reasons, each cited.
5. No preamble, no closing, no extra sections."""


def _context_blocks(sources: list[dict]) -> str:
    blocks = []
    for i, s in enumerate(sources, 1):
        body = load_body_for_context(s["vault_path"])
        header = f"[{i}] CITE AS: {s['citation']}  (mentor: {s.get('mentor')}, type: {s.get('note_type')})"
        if s.get("source_note"):
            header += f"  source_note: {s['source_note']}"
        blocks.append(f"{header}\n{body}")
    return "\n\n".join(blocks) if blocks else "[no notes retrieved]"


def _synthesis_messages(question: str, sources: list[dict], terse: bool) -> list[dict]:
    context = _context_blocks(sources)
    if terse:
        user = (
            f"QUESTION:\n{question}\n\n"
            f"CONTEXT (retrieved vault notes):\n{context}\n\n"
            "Give the terse VERDICT block now (verdict line + exactly two cited reasons)."
        )
        return [
            {"role": "system", "content": TERSE_SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ]
    user = (
        f"QUESTION:\n{question}\n\n"
        f"CONTEXT (retrieved vault notes):\n{context}\n\n"
        "Write the grounded, fully-cited answer now."
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def synthesize(question: str, sources: list[dict], terse: bool = False) -> str:
    """Blocking cited synthesis. Default (terse=False) is UNCHANGED: full prose,
    max_tokens=1200, temp 0.1. terse=True swaps in the tight VERDICT prompt and a
    300-token cap for the fast interactive check; citations are still real notes."""
    return azure_llm.chat(
        _synthesis_messages(question, sources, terse),
        temperature=0.1,
        max_tokens=300 if terse else 1200,
    ).strip()


def synthesize_stream(question: str, sources: list[dict], terse: bool = False):
    """Streaming twin of synthesize() over the SAME assembled context + system
    prompt. Yields text deltas (str) as Azure generates them. ADDITIVE — the
    blocking synthesize() is untouched and other callers keep their behavior."""
    yield from azure_llm.chat_stream(
        _synthesis_messages(question, sources, terse),
        temperature=0.1,
        max_tokens=300 if terse else 1200,
    )


# ---------------------------------------------------------------------------
# Output assembly
# ---------------------------------------------------------------------------

def render(question: str, answer: str, sources: list[dict]) -> str:
    lines = [f"Q: {question}", "", answer, "", "Sources:"]
    for s in sources:
        bits = [s["citation"], f"mentor={s.get('mentor')}"]
        if s.get("score") is not None:
            bits.append(f"score={s['score']:.4f}")
        if s.get("source_note"):
            bits.append(f"from={s['source_note']}")
        flag = "" if s["resolves"] else "  [!! DOES NOT RESOLVE]"
        lines.append("  - " + "  ".join(bits) + flag)
    return "\n".join(lines)


def answer_question(question: str, k: int, mentor: str | None, rerank: bool = False,
                    scoped: bool = True, terse: bool = False,
                    atomic_floor: int | None = None) -> dict:
    retrieved = retrieve(question, k, mentor, rerank=rerank, scoped=scoped,
                         atomic_floor=atomic_floor)
    sources = [build_source(r["vault_path"], r["score"]) for r in retrieved]
    answer = synthesize(question, sources, terse=terse)
    return {
        "question": question,
        "mentor": mentor,
        "rerank": rerank,
        "scoped": scoped,
        "terse": terse,
        "k": k,
        "answer": answer,
        "sources": [
            {
                "slug": s["slug"],
                "anchor": s["anchor"],
                "mentor": s["mentor"],
                "score": s["score"],
                "citation": s["citation"],
                "source_note": s["source_note"],
                "resolves": s["resolves"],
            }
            for s in sources
        ],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Grounded cited chat over the Obsidian vault.")
    ap.add_argument("question")
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--mentor", choices=["charlie-munger", "warren-buffett"], default=None)
    ap.add_argument("--rerank", action="store_true",
                    help="Opt-in: rerank a wider hybrid pool with the Azure GPT "
                         "reranker (Increment 1). Costs one extra Azure call per "
                         "query; concentrates the right note at ranks 1-2. Default "
                         "off keeps the measured 0.975 hybrid path.")
    ap.add_argument("--no-scoped", dest="scoped", action="store_false",
                    default=True,
                    help="Opt-OUT of metadata-scoped retrieval (Increment 2), which "
                         "is now ON BY DEFAULT. Scoped classifies the question's "
                         "scope (model/filter/entity) with one Azure call (cached on "
                         "disk, so repeats are 0-Azure), then augments+boosts on the "
                         "index scope columns — this is what surfaces the sharp "
                         "domain atomic. Pass --no-scoped for pure hybrid. "
                         "Combine scoped with --rerank to stack.")
    ap.add_argument("--terse", action="store_true",
                    help="Opt-in: terse VERDICT mode — a one-line BUY/HOLD/AVOID "
                         "verdict plus exactly two cited reasons (max_tokens 300). "
                         "Fast interactive check; default off keeps full prose.")
    ap.add_argument("--atomic-floor", type=int, default=None,
                    help="Reserve this many top mentor-atomic slots (above dossier "
                         "grounding) in the final k. Default (omitted) reserves "
                         "k//2. Pass 0 to restore the exact pre-blend hybrid top-k. "
                         "No effect when --mentor is set.")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args()

    result = answer_question(args.question, args.k, args.mentor,
                             rerank=args.rerank, scoped=args.scoped,
                             terse=args.terse, atomic_floor=args.atomic_floor)
    print(render(result["question"], result["answer"], _sources_for_render(result)))

    if args.json_out:
        Path(args.json_out).write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"\n[json written to {args.json_out}]")
    return 0


def _sources_for_render(result: dict) -> list[dict]:
    # render() expects the richer dict shape; reconstruct from json shape.
    return [
        {
            "slug": s["slug"],
            "citation": s["citation"],
            "mentor": s["mentor"],
            "score": s["score"],
            "source_note": s["source_note"],
            "anchor": s["anchor"],
            "resolves": s["resolves"],
        }
        for s in result["sources"]
    ]


if __name__ == "__main__":
    raise SystemExit(main())
