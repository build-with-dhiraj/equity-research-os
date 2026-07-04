#!/usr/bin/env python3
"""Adoption lever: anchor raw transcripts into the theme graph via aggregated `topics`.

For each raw transcript note, set frontmatter:
    topics: ["[[theme-a]]", "[[theme-b]]", ...]
= the UNION of `themes` cited by every atomic whose `source_note` wikilink points to that raw
note (aggregate up from children). This implements the dual-layer rule "the haystack earns
aggregate anchors from its distilled children" and lifts frontmatter-wikilink adoption (the
659 raw notes currently have no frontmatter wikilink).

We use `topics` (not `themes`) because brain-eval's _extract_strong_links and the graph-auditor
both count `topics` as a frontmatter wikilink field, and it semantically reads as "this
transcript is about these themes" rather than claiming the transcript IS those atomic themes.

SAFETY: identical body-byte-preservation contract as 27 (rewrite fm block only, assert
sha256(body) unchanged, abort file on any body drift). Idempotent: merge-dedupe existing topics.

  .venv/bin/python data/scripts/28_anchor_raw_notes.py \
    --vault <repo>/vault [--apply]
Dry run unless --apply.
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
import re
import sys
from collections import defaultdict
from pathlib import Path

import yaml


def split_raw(text: str) -> tuple[str | None, str]:
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return None, text
    return text[4:end], text[end + 5:]


def wikilink_stems(val) -> list[str]:
    out: list[str] = []
    if isinstance(val, str):
        val = [val]
    if isinstance(val, list):
        for item in val:
            for m in re.findall(r"\[\[([^\]]+)\]\]", str(item)):
                s = m.split("|")[0].strip()
                if s:
                    out.append(s)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", type=Path, required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    vault: Path = args.vault

    # 1. aggregate: raw-slug -> set(theme stems) from its child atomics
    raw_themes: dict[str, set[str]] = defaultdict(set)
    atomic_files = list((vault / "mentors").rglob("atomic/*.md"))
    for p in atomic_files:
        fm_block, _ = split_raw(p.read_text(encoding="utf-8"))
        if fm_block is None:
            continue
        try:
            fm = yaml.safe_load(fm_block) or {}
        except yaml.YAMLError:
            continue
        src = wikilink_stems(fm.get("source_note"))
        themes = wikilink_stems(fm.get("themes"))
        for raw_slug in src:
            raw_themes[raw_slug].update(themes)

    # 2. for each raw note, write topics = aggregated themes (existing in vault)
    raw_files = list((vault / "mentors").rglob("raw/*.md"))
    theme_exists = {p.stem for p in (vault / "_moc/themes").glob("*.md")}

    touched = 0
    topics_added = 0
    no_children = 0
    aborted = 0
    for p in raw_files:
        slug = p.stem
        themes = sorted(t for t in raw_themes.get(slug, set()) if t in theme_exists)
        if not themes:
            no_children += 1
            continue
        original = p.read_text(encoding="utf-8")
        fm_block, body = split_raw(original)
        if fm_block is None:
            aborted += 1
            continue
        body_hash_before = hashlib.sha256(body.encode("utf-8")).hexdigest()
        try:
            fm = yaml.safe_load(fm_block) or {}
        except yaml.YAMLError:
            aborted += 1
            continue

        existing = wikilink_stems(fm.get("topics"))
        merged = list(dict.fromkeys(existing + themes))
        new_field = [f"[[{t}]]" for t in merged]
        if isinstance(fm.get("topics"), list) and [str(x) for x in fm["topics"]] == new_field:
            continue
        new_edges = len([t for t in themes if t not in existing])
        fm["topics"] = new_field
        new_fm = yaml.safe_dump(fm, allow_unicode=True, sort_keys=False, default_flow_style=False)
        new_text = f"---\n{new_fm}---\n{body}"
        _, new_body = split_raw(new_text)
        if hashlib.sha256(new_body.encode("utf-8")).hexdigest() != body_hash_before:
            aborted += 1
            print(f"ABORT body changed: {slug}", file=sys.stderr)
            continue
        if args.apply:
            p.write_text(new_text, encoding="utf-8")
        touched += 1
        topics_added += new_edges

    print(f"mode={'APPLY' if args.apply else 'DRY-RUN'}")
    print(f"raw_total={len(raw_files)} raw_touched={touched} topic_edges_added={topics_added}")
    print(f"raw_no_child_atomics(skipped)={no_children} aborted={aborted}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
