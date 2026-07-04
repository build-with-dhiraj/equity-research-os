#!/usr/bin/env python3
"""L2 entity layer over the raw/ case-study transcripts (companies + people).

Sibling to 40_entity_checklist_layer.py (which ran L2+L3 over atomics). The raw
notes hold the COMPANY case-studies (Coca-Cola, Wells Fargo, See's, GEICO, Amex,
BYD, Gillette, Berkshire subsidiaries...) and the PEOPLE (Graham, Fisher, Keynes,
Lou Simpson...) that the atomic principles were distilled from but rarely name
explicitly. This pass runs Azure NER over each raw transcript, extracts only
proper-noun COMPANIES and PEOPLE (not abstract concepts -- those came from the
atomic pass; re-extracting them here would dilute the hubs), and:

  - creates/merges vault/entities/<slug>.md hub-notes with entity_type
    company|person and the correct provenance sections;
  - wires links BOTH ways:
      * raw note  --(entities: frontmatter wikilinks)-->  entity hub
      * entity hub  --("Source case-studies": [[raw-stem]])-->  raw note
      * entity hub  --("Principles distilled here": [[atomic-stem]])-->  the
        atomics whose source_note is that raw (carrying source provenance).

Design / cost discipline (this is the heaviest one-time Azure pass):
  - EXTRACT ONLY (NER). Never re-distill. One small JSON response per chunk.
  - Long transcripts are chunked into CHUNK_CHARS windows, capped at MAX_CHUNKS
    per raw so the 600k-char monsters don't run away. Entities are unioned.
  - Idempotent + resumable: a progress sidecar maps raw vault_path -> body-hash.
    A raw whose hash is unchanged is skipped entirely (no Azure call, no re-bill).
  - The accumulated entity graph (slug -> {name,type,raw_sources,atomics}) is
    persisted to JSON so hub-notes are rebuilt from the full union on every run
    (merge, never clobber). Concept hubs written by the atomic pass are left
    untouched unless this pass adds raw provenance to them.

Usage:
  set -a && source <repo>/.env && set +a
  /usr/bin/python3 data/scripts/41_entity_layer_raw.py --limit 5      # smoke
  /usr/bin/python3 data/scripts/41_entity_layer_raw.py --all          # full pass
  /usr/bin/python3 data/scripts/41_entity_layer_raw.py --rebuild-hubs # re-emit hubs only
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
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))
from azure_llm import chat  # noqa: E402

VAULT = REPO_ROOT / "vault"
RAW = sorted(VAULT.glob("mentors/*/raw/*.md"))
ATOMIC = sorted(VAULT.glob("mentors/*/atomic/*.md"))
ENTITIES_DIR = VAULT / "entities"
STATE_DIR = REPO_ROOT / "data/state"
PROGRESS = STATE_DIR / "raw_entity_progress.json"      # raw vp -> body-hash (done marker)
GRAPH = STATE_DIR / "raw_entity_graph.json"            # slug -> {name,type,raw_sources,atomics}

CHUNK_CHARS = 40_000     # window size per Azure NER call
MAX_CHUNKS = 6           # cap per raw note (bounds cost on the 600k-char monsters)
OVERLAP = 500            # small overlap so an entity straddling a boundary still lands

NER_PROMPT = """You are doing named-entity recognition for a Buffett/Munger EQUITY-RESEARCH brain.
From the transcript chunk, return STRICT JSON:
{"entities": [{"name":"Canonical Name","type":"company|person"}]}

Rules:
- COMPANIES: real companies/businesses discussed as investments or examples
  (Coca-Cola, Wells Fargo, See's Candies, GEICO, American Express, BYD, Gillette,
  Berkshire Hathaway, Apple, Costco, BNSF, Goldman Sachs, Moody's, IBM, Petrochina...).
  Use the canonical company name (e.g. "Coca-Cola" not "Coke", "American Express" not "Amex").
- PEOPLE: named investors/thinkers/executives discussed substantively
  (Benjamin Graham, Philip Fisher, John Maynard Keynes, Lou Simpson, Ajit Jain,
  Bill Gates, Henry Singleton...). Use full canonical name. EXCLUDE Warren Buffett
  and Charlie Munger themselves (they are the authors, not entities).
- DO NOT return abstract concepts, ideas, places, indices, or generic terms.
- Only entities actually NAMED in this chunk. Return [] if none. No commentary.
Return ONLY the JSON object."""


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def split_fm(t: str):
    if not t.startswith("---"):
        return None, t
    e = t.find("\n---", 3)
    if e == -1:
        return None, t
    return t[3:e].strip(), t[e + 4:]


def vp_of(p: Path) -> str:
    return f"{VAULT.name}/{p.relative_to(VAULT)}"


def body_hash(body: str) -> str:
    return hashlib.sha256(body.strip().encode("utf-8")).hexdigest()


def load_json(p: Path, default):
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:  # noqa: BLE001
            return default
    return default


def save_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=0))


def chunks_of(body: str) -> list[str]:
    body = body.strip()
    if len(body) <= CHUNK_CHARS:
        return [body] if body else []
    out = []
    i = 0
    while i < len(body) and len(out) < MAX_CHUNKS:
        out.append(body[i:i + CHUNK_CHARS])
        i += CHUNK_CHARS - OVERLAP
    return out


def ner_chunk(text: str) -> list[dict]:
    """NER one chunk. Resilient: a network/HTTP error or unparseable response
    yields [] (logged by the caller) rather than killing the note or the run.
    Retries once on transient failure before giving up on the chunk."""
    out = None
    for attempt in (1, 2):
        try:
            out = chat(
                [{"role": "system", "content": NER_PROMPT},
                 {"role": "user", "content": text}],
                temperature=0.0, max_tokens=900, timeout=180,
            )
            break
        except Exception as exc:  # noqa: BLE001
            if attempt == 2:
                print(f"    ~ chunk NER failed ({str(exc)[:60]}) -> skip chunk", flush=True)
                return []
            time.sleep(2)
    if not out:
        return []
    m = re.search(r"\{.*\}", out, re.S)
    if not m:
        return []
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    ents = []
    for e in d.get("entities", []):
        nm = (e.get("name") or "").strip()
        ty = e.get("type", "")
        if nm and ty in ("company", "person"):
            ents.append({"name": nm, "type": ty})
    return ents


def build_atomic_backindex() -> dict[str, list[str]]:
    """raw stem -> [atomic stems whose source_note is that raw]."""
    idx: dict[str, list[str]] = {}
    for a in ATOMIC:
        try:
            t = a.read_text()
        except OSError:
            continue
        m = re.search(r"^source_note:\s*['\"]?\[\[(.*?)\]\]", t, re.M)
        if m:
            idx.setdefault(m.group(1), []).append(a.stem)
    return idx


def merge_raw_frontmatter(p: Path, ent_slugs: list[str]) -> None:
    """Add/merge an `entities:` wikilink line into the raw note's frontmatter."""
    if not ent_slugs:
        return
    t = p.read_text()
    fm, body = split_fm(t)
    if fm is None:
        return
    existing = set(re.findall(r"\[\[([^\]]+)\]\]",
                              (re.search(r"^entities:.*$", fm, re.M) or
                               type("x", (), {"group": lambda *_: ""})()).group(0)
                              if re.search(r"^entities:", fm, re.M) else ""))
    merged = sorted(existing | set(ent_slugs))
    line = "entities: [" + ", ".join(f'"[[{s}]]"' for s in merged) + "]"
    if re.search(r"^entities:", fm, re.M):
        fm = re.sub(r"^entities:.*$", line, fm, count=1, flags=re.M)
    else:
        fm = fm.rstrip() + "\n" + line
    p.write_text("---\n" + fm.strip() + "\n---" + body)


def write_hub(slug_: str, info: dict) -> None:
    """(Re)write an entity hub-note from the accumulated graph entry. Merge-safe:
    we read any existing atomic-pass bullet list and union it in."""
    ef = ENTITIES_DIR / f"{slug_}.md"
    prior_atomics: set[str] = set()
    etype = info["type"]
    name = info["name"]
    if ef.exists():
        old = ef.read_text()
        ofm, obody = split_fm(old)
        # preserve concept-pass entity_type if it was already set and we have no better
        m = re.search(r"^entity_type:\s*(\S+)", ofm or "", re.M)
        if m and m.group(1) in ("company", "person", "concept"):
            # company/person from this pass wins over a stale concept guess
            if not (etype in ("company", "person") and m.group(1) == "concept"):
                etype = m.group(1)
        # union any previously-listed atomic bullets so we never drop links
        for b in re.findall(r"^- \[\[([^\]]+)\]\]", obody or "", re.M):
            prior_atomics.add(b)

    atomics = sorted(set(info.get("atomics", [])) | prior_atomics)
    raws = sorted(set(info.get("raw_sources", [])))

    parts = [
        "---",
        "note_type: entity",
        f"entity_type: {etype}",
        f'display_name: "{name}"',
        "---",
        "",
        f"# {name}",
        "",
    ]
    if etype in ("company", "person"):
        parts.append(f"Buffett/Munger case-studies and principles touching this {etype}.")
        parts.append("")
    if raws:
        parts.append("## Source case-studies")
        parts.append("")
        parts += [f"- [[{r}]]" for r in raws]
        parts.append("")
    if atomics:
        label = ("Principles that name or exemplify this " + etype) if etype == "concept" \
            else "Principles distilled from these case-studies"
        parts.append(f"## {label}")
        parts.append("")
        parts += [f"- [[{a}]]" for a in atomics]
        parts.append("")
    ENTITIES_DIR.mkdir(exist_ok=True)
    ef.write_text("\n".join(parts).rstrip() + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--grep", default="")
    ap.add_argument("--rebuild-hubs", action="store_true",
                    help="re-emit hub-notes from the saved graph, no Azure calls")
    ap.add_argument("--no-hub-rebuild", action="store_true",
                    help="skip the per-invocation full hub rebuild (for chunked resume; "
                         "do one --rebuild-hubs at the end instead)")
    a = ap.parse_args()

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    progress: dict[str, str] = load_json(PROGRESS, {})
    graph: dict[str, dict] = load_json(GRAPH, {})
    # normalise graph sets (JSON stores lists)
    for s, info in graph.items():
        info["raw_sources"] = list(info.get("raw_sources", []))
        info["atomics"] = list(info.get("atomics", []))

    if a.rebuild_hubs:
        for s, info in graph.items():
            write_hub(s, info)
        print(f"rebuilt {len(graph)} hubs from {GRAPH}")
        return 0

    atomic_idx = build_atomic_backindex()

    cands = []
    for p in RAW:
        try:
            t = p.read_text()
        except OSError:
            continue
        _, body = split_fm(t)
        vp = vp_of(p)
        if progress.get(vp) == body_hash(body):     # idempotent / resumable
            continue
        if a.grep and a.grep.lower() not in t.lower():
            continue
        cands.append((p, body))
    todo = cands if a.all else cands[:a.limit]
    print(f"raw total={len(RAW)} eligible={len(cands)} processing={len(todo)}", flush=True)

    done = 0
    failed = 0
    t0 = time.time()
    for p, body in todo:
        vp = vp_of(p)
        ents: dict[str, dict] = {}   # slug -> {name,type}
        try:
            for ch in chunks_of(body):
                for e in ner_chunk(ch):   # ner_chunk never raises; returns [] on failure
                    s = slug(e["name"])
                    if not s:
                        continue
                    # company wins over person if a chunk disagrees; first canonical name kept
                    if s not in ents:
                        ents[s] = {"name": e["name"], "type": e["type"]}
                    elif ents[s]["type"] != e["type"] and e["type"] == "company":
                        ents[s]["type"] = "company"
        except Exception as exc:  # noqa: BLE001 - belt-and-braces; should not trigger now
            print(f"  ! {p.stem}: {str(exc)[:80]} -> skip note", flush=True)
            failed += 1
            continue

        derived_atomics = atomic_idx.get(p.stem, [])
        for s, meta in ents.items():
            g = graph.setdefault(s, {"name": meta["name"], "type": meta["type"],
                                     "raw_sources": [], "atomics": []})
            # company beats a prior person/concept guess
            if meta["type"] == "company" and g["type"] != "company":
                g["type"] = "company"
            if p.stem not in g["raw_sources"]:
                g["raw_sources"].append(p.stem)
            for at in derived_atomics:
                if at not in g["atomics"]:
                    g["atomics"].append(at)

        merge_raw_frontmatter(p, sorted(ents.keys()))
        progress[vp] = body_hash(body)
        done += 1
        if done % 5 == 0:
            save_json(PROGRESS, progress)
            save_json(GRAPH, graph)
            rate = done / max(1e-9, time.time() - t0)
            print(f"  {done}/{len(todo)} raws | {len(graph)} entities | {rate:.2f} raw/s",
                  flush=True)

    # final persist + (optionally) rebuild all hubs touched in the graph
    save_json(PROGRESS, progress)
    save_json(GRAPH, graph)
    if not a.no_hub_rebuild:
        for s, info in graph.items():
            write_hub(s, info)

    n_co = sum(1 for i in graph.values() if i["type"] == "company")
    n_pe = sum(1 for i in graph.values() if i["type"] == "person")
    print(json.dumps({
        "raws_processed": done,
        "raws_failed_skipped": failed,
        "entities_total_in_graph": len(graph),
        "companies": n_co,
        "people": n_pe,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
