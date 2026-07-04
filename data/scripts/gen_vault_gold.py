#!/usr/bin/env python3
"""Generate a brain-eval-schema gold-set using Azure GPT-4.1 (data/scripts/azure_llm.py).

Why not `obsidian-brain-eval generate`? Its OpenAI client path expects OPENAI_API_KEY and
the public OpenAI endpoint. We have Azure. Rather than monkeypatch base_url, we replicate its
generate logic exactly (same JSONL schema, same _GEN_SYSTEM prompt, same body[:2000] truncation,
same JSON parsing, same seed/shuffle) and swap the chat call for azure_llm.chat().

Schema per line (identical to eval.generate output):
  {"question", "source_note", "relevant_paths", "title"}

relevant_paths enrichment (deliberate, documented): brain-eval's _extract_strong_links only
reads frontmatter entities/topics/related. Our atomics instead carry dual-layer links in
`themes` (-> _moc/themes/*.md) and `source_note` (-> raw/*.md). To make the gold-set test the
ACTUAL graph (not trivial self-retrieval), we resolve those two keys to existing files and add
them to relevant_paths. Source note is always first. All paths are vault_path_str shape and are
verified to exist on disk, so the relevance set is never dangling.

Sampling: stratified across mentors x folder type (atomic CM, atomic WB, theme MOCs) for
representativeness, then GPT-4.1 writes one natural question per sampled note.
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
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import azure_llm  # noqa: E402
import yaml  # noqa: E402

GEN_SYSTEM = (
    "You write ONE natural search question that a person would ask their personal "
    "knowledge base, where the answer is found in the given note. The question MUST "
    "be answerable from the note's content, must NOT quote the note title verbatim, "
    "and should read like a real user query (not a quiz). Return JSON only: "
    '{"question": "..."}'
)
MIN_BODY_CHARS = 200


def split_frontmatter(text: str) -> tuple[dict | None, str]:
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


def wikilink_stems(fm: dict | None, keys: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    fm = fm or {}
    for key in keys:
        val = fm.get(key)
        if isinstance(val, str):
            val = [val]
        if isinstance(val, list):
            for item in val:
                for m in re.findall(r"\[\[([^\]]+)\]\]", str(item)):
                    stem = m.split("|")[0].strip()
                    if stem:
                        out.append(stem)
    return out


def resolve_stem(vault: Path, stem: str) -> Path | None:
    for cand in vault.rglob(f"{stem}.md"):
        return cand
    return None


def stratified_sample(vault: Path, n: int, seed: int) -> list[Path]:
    buckets = {
        "atomic_cm": sorted((vault / "mentors/charlie-munger/atomic").glob("*.md")),
        "atomic_wb": sorted((vault / "mentors/warren-buffett/atomic").glob("*.md")),
        "theme": sorted((vault / "_moc/themes").glob("*.md")),
    }
    rng = random.Random(seed)
    for v in buckets.values():
        rng.shuffle(v)
    # Always include several theme MOCs (only 14 exist) + split the rest across atomics.
    n_theme = min(8, len(buckets["theme"]))
    rest = n - n_theme
    n_cm = rest // 2
    n_wb = rest - n_cm
    picked = buckets["theme"][:n_theme] + buckets["atomic_cm"][:n_cm] + buckets["atomic_wb"][:n_wb]
    rng.shuffle(picked)
    return picked


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    vault: Path = args.vault
    candidates = stratified_sample(vault, args.n, args.seed)

    records: list[dict] = []
    for note in candidates:
        if len(records) >= args.n:
            break
        text = note.read_text(encoding="utf-8")
        fm, body = split_frontmatter(text)
        if len(body.strip()) < MIN_BODY_CHARS:
            continue
        vp = vault_path_str(vault, note)
        title = (fm or {}).get("title") or note.stem
        prompt = (
            f"Note title: {title}\n\n"
            f"Note content (truncated):\n{body.strip()[:2000]}\n\n"
            "Write the question."
        )
        try:
            raw = azure_llm.chat(
                [{"role": "system", "content": GEN_SYSTEM},
                 {"role": "user", "content": prompt}],
                temperature=0.3, max_tokens=120,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"gen failed {vp}: {exc}", file=sys.stderr)
            continue
        raw = re.sub(r"^```[^\n]*\n?|```$", "", raw.strip()).strip()
        try:
            question = json.loads(raw).get("question", "").strip()
        except json.JSONDecodeError:
            question = raw.strip().strip('"')
        if not question:
            continue

        relevant = [vp]
        # dual-layer enrichment: themes (-> theme MOC) + source_note (-> raw)
        for stem in wikilink_stems(fm, ("themes", "source_note", "entities", "topics", "related")):
            m = resolve_stem(vault, stem)
            if m is not None:
                rp = vault_path_str(vault, m)
                if rp not in relevant:
                    relevant.append(rp)
        records.append({
            "question": question,
            "source_note": vp,
            "relevant_paths": relevant,
            "title": str(title),
        })
        print(f"[{len(records)}/{args.n}] {question[:70]}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"WROTE {len(records)} records -> {args.out}")
    # quick relevance-size histogram
    sizes = [len(r["relevant_paths"]) for r in records]
    print(f"relevant_paths sizes: min={min(sizes)} max={max(sizes)} avg={sum(sizes)/len(sizes):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
