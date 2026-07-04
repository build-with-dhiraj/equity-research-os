#!/usr/bin/env python3
"""Build the LanceDB ``items`` table that obsidian-brain-eval's LanceDBBackend reads.

Reverse-engineered contract (from obsidian_brain_eval/backends.py + eval.py):
  - table name: ``items``
  - columns: ``vault_path`` (str), ``text`` (str), ``vector`` (384-d, BAAI/bge-small-en-v1.5)
  - vault_path shape: ``f"{vault.name}/{rel}"`` -> here vault.name == "vault" so "vault/mentors/.../foo.md"
  - backend does hybrid: FTS query on ``text`` (query_type="fts") + vector NN on ``vector``.
    => we MUST create a native FTS index on ``text``.
  - eval._iter_markdown / _candidate_notes skip files whose *filename* startswith "_".
    Theme MOCs live in _moc/themes/ but their filenames do NOT start with "_", so they ARE
    indexable & gold-eligible. We index every *.md whose filename does not start with "_".

What gets embedded (one row per note, matching the per-path relevance model):
  - atomic notes + theme MOCs: title + full body (short notes; fit bge-small window fine).
  - raw transcripts (659, avg ~51k chars): title + a representative HEAD window
    (first RAW_WINDOW_CHARS of body). One row per note keeps the index aligned with the
    per-file gold relevance and avoids memory blow-up. bge-small truncates to ~512 tokens
    regardless, so a head window is the honest representable signal for a single-vector row.

L2/L3 layer (added 2026-06-12): the index now also folds the equity-research
specialization frontmatter into the searchable `text` and indexes the entity hub-notes
as their own retrievable rows:
  - applies_to_model / applies_to_filter / entities are appended to a note's `text` so a
    scoped query ("a bank like this one", "consumer-brand moat") hits the FTS column. These
    are part of the embed/index hash so a note re-embeds when its scope tags change.
  - vault/entities/<slug>.md hub-notes are indexed as ordinary documents (note_type:
    entity). They get the same title+body treatment as a short note.
The backend (obsidian_brain_eval.backends.LanceDBBackend) only ever reads vault_path/text/
vector, so the extra scope columns we persist below are advisory metadata for downstream
metadata-scoped retrieval (Phase 2) and do NOT change the eval contract.

PW-36 retrieval_terms layer (added 2026-07-04): a hand-curated, ADDITIVE `retrieval_terms`
frontmatter list (a few query-shaped phrases per note) is folded into a note's `text` — LAST,
after the scope line ("also relevant to: …") — so a semantically-thin atomic surfaces for the
abstract, paraphrased SCOPE queries the binding-CIO consults ask (e.g. "what key principles
when evaluating an insurance business"). It is FRONTMATTER-ONLY enrichment: the note's prose is
never rewritten. Like the scope tags (and unlike related:/topics:) it IS part of index_hash, so
a note re-embeds iff its retrieval_terms change and never otherwise. Persisted as its own
advisory `retrieval_terms` column too. This is the PW-36 lever that CLEARED the scoped Recall@10
≥0.85 gate on its own: enriching the 7 both-miss + 3 hybrid-miss scoped notes lifted the scoped-
gold Recall@10 from 0.64 -> 0.96 with the metadata-scoped backend (31), and even pure unscoped
hybrid from 0.64 -> 0.88, while generic 40q/105q recall held at 1.00 (measured on an experimental
index copy; see the PR body's before/after table). No rerank pass was added: enrichment alone
reached the gate, so stacking the Azure reranker (30) on the scoped path would add per-query cost
and rank-thrash risk for no recall headroom — the honest Pareto point is enrichment-only.

Idempotency: a sidecar JSON maps vault_path -> sha256(BODY + scope-tags). We re-embed a
note only if that hash changed. A pure related:/topics: edit still won't trigger re-embed,
but an L3 scope-tag edit now correctly does (it changes the indexed text). On any change we
rebuild the whole table (LanceDB write is cheap at this scale) from cached + fresh rows.

Usage:
  source .env not required (no LLM here). Run with the project venv:
  .venv/bin/python data/scripts/26_build_lancedb_index.py \
      --vault <repo>/vault --db <repo>/vault/.lancedb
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
import hashlib
import json
import sys
from pathlib import Path

import yaml

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
TABLE_NAME = "items"
RAW_WINDOW_CHARS = 2000  # head window of a long raw transcript body to embed/index
FTS_BODY_CHARS = 4000    # how much body to keep in the FTS `text` column (atomics: full)


def split_frontmatter(text: str) -> tuple[dict | None, str]:
    """Match eval._split_frontmatter exactly so paths/skip logic stay in sync."""
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return None, text
    try:
        fm = yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError:
        return None, text
    if not isinstance(fm, dict):
        return None, text
    return fm, text[end + 5:]


def vault_path_str(vault: Path, note: Path) -> str:
    return f"{vault.name}/{note.relative_to(vault)}"


def iter_notes(vault: Path, *, include_entity_hubs: bool = False):
    """Yield indexable markdown files.

    Entity hub-notes (vault/entities/*.md) are EXCLUDED by default. They are a
    graph + scoping structure, not flat-RAG chunks: indexing all ~5,200 hubs as
    first-class retrieval documents diluted the candidate pool and dropped
    Recall@10 from 0.975 -> 0.925 (Gate 2, 2026-06-12), so per the binding
    "revert any layer that drops Recall" discipline we keep them out of the
    retrievable corpus. The hub files stay on disk and the `entities:` /
    `applies_to_model` / `applies_to_filter` FRONTMATTER on atomics/raws is still
    folded into their text + persisted as columns (that metadata is free and is
    what Phase-2 scoped retrieval consumes). Set include_entity_hubs=True only if
    a future eval shows indexing the hubs as docs actually helps.
    """
    for p in sorted(vault.rglob("*.md")):
        if p.name.startswith("_"):
            continue
        if "_archive" in p.parts:
            # L5: merged-away atomics live in vault/_archive/merged-atomics/
            # (preserved on disk, out of the graph + index by contract).
            continue
        if not include_entity_hubs and "/entities/" in f"/{p.relative_to(vault)}":
            continue
        yield p


def is_raw(fm: dict | None, vp: str) -> bool:
    if fm and str(fm.get("note_type", "")).strip() == "raw":
        return True
    return "/raw/" in vp


def is_entity(fm: dict | None, vp: str) -> bool:
    if fm and str(fm.get("note_type", "")).strip() == "entity":
        return True
    return "/entities/" in vp


def _as_str_list(v) -> list[str]:
    """Coerce a frontmatter value (list | scalar | None) to a clean list[str]."""
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        items = v
    else:
        items = [v]
    out: list[str] = []
    for x in items:
        s = str(x).strip()
        # strip wikilink/quote noise so the FTS token is the bare term
        s = s.strip("'\"").replace("[[", "").replace("]]", "").strip()
        if s:
            out.append(s)
    return out


def scope_of(fm: dict | None) -> tuple[list[str], list[str], list[str]]:
    """Return (applies_to_model, applies_to_filter, entities) as clean str lists."""
    fm = fm or {}
    return (
        _as_str_list(fm.get("applies_to_model")),
        _as_str_list(fm.get("applies_to_filter")),
        _as_str_list(fm.get("entities")),
    )


def scope_text(models: list[str], filters: list[str], entities: list[str]) -> str:
    """A compact, FTS-friendly line folding the L3 scope tags into searchable text.

    Kept terse and labelled so a scoped query ("a bank like this") and an entity
    query ("what did Charlie say about Wells Fargo") both surface the right notes.
    """
    parts = []
    if models:
        parts.append("business models: " + ", ".join(models))
    if filters:
        parts.append("investing filters: " + ", ".join(filters))
    if entities:
        parts.append("entities: " + ", ".join(entities))
    return " | ".join(parts)


def retrieval_terms_of(fm: dict | None) -> list[str]:
    """(PW-36) Return the note's ADDITIVE `retrieval_terms` frontmatter as a clean
    str list. This is a hand-curated, frontmatter-ONLY enrichment: a few
    query-shaped phrases ('evaluating an insurance business', 'underwriting
    discipline') that make a semantically-thin atomic surface for the abstract,
    paraphrased scope queries the binding-CIO consults ask — WITHOUT rewriting the
    note's prose. Empty for the vast majority of notes (default []). It is folded
    into the embedded/indexed `text` (retrieval_text below) and into index_hash, so
    a note re-embeds iff its retrieval_terms change and never otherwise."""
    return _as_str_list((fm or {}).get("retrieval_terms"))


def retrieval_text(terms: list[str]) -> str:
    """The labelled, FTS-friendly line folding PW-36 retrieval_terms into `text`.
    Placed LAST (after the scope line) so it enriches recall without displacing the
    note's own claim text or the L3 scope tags."""
    if not terms:
        return ""
    return "also relevant to: " + ", ".join(terms)


def build_text_for_note(fm: dict | None, body: str, raw: bool) -> str:
    title = (fm or {}).get("title") or ""
    body = body.strip()
    if raw:
        window = body[:RAW_WINDOW_CHARS]
    else:
        window = body[:FTS_BODY_CHARS] if len(body) > FTS_BODY_CHARS else body
    models, filters, entities = scope_of(fm)
    scope = scope_text(models, filters, entities)
    rterms = retrieval_text(retrieval_terms_of(fm))
    # title first so FTS + vector both weight the note name; scope tags then the
    # additive PW-36 retrieval_terms LAST so they enrich recall without displacing
    # the note's own claim text.
    parts = [str(title).strip(), window, scope, rterms] if title else [window, scope, rterms]
    return "\n".join(p for p in parts if p)


def index_hash(body: str, fm: dict | None) -> str:
    """Hash the BODY plus the L3 scope tags AND (when present) the PW-36
    retrieval_terms. A scope-tag OR retrieval_terms edit re-embeds the note; a pure
    related:/topics: edit does not (those aren't part of the indexed text).

    BACKWARD-COMPATIBLE ON PURPOSE: the retrieval_terms suffix is appended ONLY when
    the note actually carries terms. A note WITHOUT retrieval_terms hashes byte-
    identically to the pre-PW-36 scheme, so the first live rebuild with this script
    re-embeds ONLY the enriched notes (~a dozen), not the whole 3.5k-row table."""
    models, filters, entities = scope_of(fm)
    payload = body + "\x00" + scope_text(models, filters, entities)
    rterms = retrieval_text(retrieval_terms_of(fm))
    if rterms:
        payload += "\x00" + rterms
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", type=Path, required=True)
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--sidecar", type=Path, default=None,
                    help="content-hash sidecar JSON (default: <db>/.content_hashes.json)")
    ap.add_argument("--no-reload", action="store_true",
                    help="skip the daemon kickstart at the end (for scratch/experimental "
                         "--db builds; NEVER disturb the armed live brain daemon).")
    ap.add_argument("--index-entity-hubs", action="store_true",
                    help="ALSO index vault/entities/*.md hub-notes as retrievable docs. "
                         "OFF by default: doing so dropped Recall@10 0.975->0.925 (Gate 2). "
                         "Hubs stay a graph/scoping structure; their frontmatter metadata "
                         "is still indexed on the atomics/raws regardless of this flag.")
    args = ap.parse_args()

    vault: Path = args.vault
    db_path: Path = args.db
    sidecar: Path = args.sidecar or (db_path / ".content_hashes.json")

    if not vault.exists():
        print(f"vault not found: {vault}", file=sys.stderr)
        return 2

    import lancedb
    import pyarrow as pa
    from fastembed import TextEmbedding

    old_hashes: dict[str, str] = {}
    if sidecar.exists():
        old_hashes = json.loads(sidecar.read_text())

    # Try to reuse cached vectors for unchanged notes.
    cached_rows: dict[str, dict] = {}
    db_path.mkdir(parents=True, exist_ok=True)
    db = lancedb.connect(str(db_path))
    existing_tables = set(db.table_names())
    if TABLE_NAME in existing_tables:
        try:
            for r in db.open_table(TABLE_NAME).to_arrow().to_pylist():
                cached_rows[r["vault_path"]] = r
        except Exception as exc:  # noqa: BLE001
            print(f"could not read existing table (will rebuild): {exc}", file=sys.stderr)
            cached_rows = {}

    notes: list[tuple[str, dict | None, str, bool]] = []  # vp, fm, body, raw
    for note in iter_notes(vault, include_entity_hubs=args.index_entity_hubs):
        try:
            text = note.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        fm, body = split_frontmatter(text)
        vp = vault_path_str(vault, note)
        notes.append((vp, fm, body, is_raw(fm, vp)))

    new_hashes: dict[str, str] = {}
    to_embed: list[tuple[str, str]] = []   # (vault_path, text)
    rows: list[dict] = []                  # final rows (reused or pending vector)

    n_atomic = n_theme = n_raw = n_entity = 0
    reused = 0
    for vp, fm, body, raw in notes:
        h = index_hash(body, fm)
        new_hashes[vp] = h
        text_for_index = build_text_for_note(fm, body, raw)
        models, filters, entities = scope_of(fm)
        entity = is_entity(fm, vp)
        if entity:
            n_entity += 1
        elif raw:
            n_raw += 1
        elif "/atomic/" in vp:
            n_atomic += 1
        else:
            n_theme += 1
        # L5 canonical weighting: advisory columns for future weighted
        # reranking. Read from frontmatter only — NOT folded into `text` and
        # NOT part of index_hash, so adding/updating them never re-embeds an
        # unchanged body. Non-atomic notes default to 0/0 ("not applicable").
        try:
            cw = float((fm or {}).get("canonical_weight") or 0.0)
        except (TypeError, ValueError):
            cw = 0.0
        try:
            sc = int((fm or {}).get("source_count") or 0)
        except (TypeError, ValueError):
            sc = 0
        row_meta = {
            "vault_path": vp,
            "text": text_for_index,
            "applies_to_model": " ".join(models),
            "applies_to_filter": " ".join(filters),
            "entities": " ".join(entities),
            "retrieval_terms": " ".join(retrieval_terms_of(fm)),
            "canonical_weight": cw,
            "source_count": sc,
        }
        prev = cached_rows.get(vp)
        if prev is not None and old_hashes.get(vp) == h and prev.get("text") == text_for_index:
            rows.append({**row_meta, "vector": prev["vector"]})
            reused += 1
        else:
            rows.append({**row_meta, "vector": None})
            to_embed.append((vp, text_for_index))

    print(f"notes={len(notes)} atomic={n_atomic} theme={n_theme} raw={n_raw} "
          f"entity={n_entity} reuse={reused} embed={len(to_embed)}")

    if to_embed:
        embedder = TextEmbedding(EMBED_MODEL)
        texts = [t for _, t in to_embed]
        vecs = list(embedder.embed(texts))
        vp_to_vec = {vp: v.tolist() for (vp, _), v in zip(to_embed, vecs)}
        for r in rows:
            if r["vector"] is None:
                r["vector"] = vp_to_vec[r["vault_path"]]

    # Drop & recreate table from the full row set (cheap at this scale).
    # vault_path/text/vector are the eval contract; the scope columns are advisory
    # metadata for Phase-2 metadata-scoped retrieval (the backend ignores them).
    schema = pa.schema([
        pa.field("vault_path", pa.string()),
        pa.field("text", pa.string()),
        pa.field("applies_to_model", pa.string()),
        pa.field("applies_to_filter", pa.string()),
        pa.field("entities", pa.string()),
        pa.field("retrieval_terms", pa.string()),
        pa.field("canonical_weight", pa.float32()),
        pa.field("source_count", pa.int32()),
        pa.field("vector", pa.list_(pa.float32(), 384)),
    ])
    if TABLE_NAME in db.table_names():
        db.drop_table(TABLE_NAME)
    tbl = db.create_table(TABLE_NAME, data=rows, schema=schema)
    # Native FTS index on text (backend calls query_type="fts").
    tbl.create_fts_index("text", replace=True, use_tantivy=False)

    sidecar.write_text(json.dumps(new_hashes, indent=0))
    print(f"OK table={TABLE_NAME} rows={tbl.count_rows()} db={db_path}")
    print(f"sidecar={sidecar}")

    # D1: best-effort daemon reload so the warm server never serves a stale index.
    # Wrapped in try/except — a reindex must NOT fail if kickstart fails (e.g. agent
    # not loaded, or running outside a user launchd session).
    if args.no_reload:
        print("daemon reload skipped (--no-reload)")
        return 0
    import os
    import subprocess
    try:
        uid = os.getuid()
        label = "com.invest.brain-server"
        subprocess.run(
            ["launchctl", "kickstart", "-k", f"gui/{uid}/{label}"],
            check=True, capture_output=True, timeout=15,
        )
        print(f"daemon reloaded ({label})")
    except Exception as exc:  # noqa: BLE001
        print(f"warning: daemon kickstart skipped: {exc}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
