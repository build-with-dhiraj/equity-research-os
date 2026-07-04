#!/usr/bin/env python3
"""L5 dedup — step 6: tighten merge-canonical bodies (densify, don't dilute).

Gate diagnosis round 2: merged canonicals carrying up to 4 long meeting quotes
ranked WORSE on both FTS (BM25 length normalization) and vector (bge-small
dilution) than the original short claim+quote atomics. Densification must not
mean dilution. Rebuild every merge-canonical body as:

    # <LLM canonical claim>
    > <canonical's own primary quote (verbatim, from pre-L5 backup)>
    Source: [[canonical's own source]]
    Formulations across sources:  (members' distilled claim lines, deduped)
    Also distilled in: [[other sources]]

Full member quotes remain preserved on disk in vault/_archive/merged-atomics/
and in the raw sources; the canonical carries the dense claim surface plus
provenance. Frontmatter untouched.

Usage: .venv/bin/python data/scripts/55_l5_tighten_bodies.py [--apply]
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
from pathlib import Path

VAULT = REPO_ROOT / "vault"
ARCHIVE = VAULT / "_archive/merged-atomics"
BACKUP = REPO_ROOT / "backups/vault-pre-l5-20260612"
PLAN = REPO_ROOT / "data/state/l5_merge_plan.json"
MAX_VARIANTS = 4


def split_fm(text: str):
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return None, text
    return text[:end + 5], text[end + 5:]


def h1_of(body: str) -> str:
    for line in body.splitlines():
        if line.strip().startswith("# "):
            return line.strip()[2:].strip()
    return ""


def first_quote(body: str) -> str:
    cur = []
    for line in body.splitlines():
        if line.strip().startswith(">"):
            cur.append(line.strip().lstrip(">").strip())
        elif cur:
            break
    return " ".join(cur).strip()


def source_line(body: str) -> str:
    for line in body.splitlines():
        if line.strip().startswith("Source:"):
            return line.strip()
    return ""


def norm(s: str) -> str:
    return re.sub(r"\W+", "", s.lower())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    plan = json.loads(PLAN.read_text())
    rebuilt = 0
    for rec in plan["applied"]:
        cp = ROOT / rec["canonical_path"]
        if not cp.exists():
            continue
        text = cp.read_text(encoding="utf-8")
        fm_block, _cur_body = split_fm(text)
        if fm_block is None:
            continue
        bak_path = BACKUP / Path(rec["canonical_path"]).relative_to("vault")
        try:
            _, bak_body = split_fm(bak_path.read_text(encoding="utf-8"))
        except OSError:
            continue
        # Retrieval-surface-preserving policy (gate round 3): the canonical
        # note KEEPS ITS OWN pre-merge claim as H1 — it was selected as
        # canonical for being the most-linked/strongest formulation, and the
        # vault (links, gold questions, embeddings) knows it by that claim.
        # The LLM's unifying canonical claim leads the variants section.
        claim = h1_of(bak_body) or rec.get("canonical_claim", "")
        quote = first_quote(bak_body)
        src = source_line(bak_body)

        mentor = Path(rec["canonical_path"]).parts[2]
        cands = [rec.get("canonical_claim", ""), h1_of(bak_body)]
        other_sources: list[str] = []
        for slug in rec["merged_away"]:
            ap_ = ARCHIVE / mentor / f"{slug}.md"
            try:
                _, mbody = split_fm(ap_.read_text(encoding="utf-8"))
            except OSError:
                continue
            c = h1_of(mbody)
            if c:
                cands.append(c)
            sl = source_line(mbody)
            m = re.search(r"\[\[([^\]]+)\]\]", sl)
            if m:
                other_sources.append(m.group(1).split("#")[0])

        seen = {norm(claim)}
        variants = []
        for c in cands:
            n = norm(c)
            if not n or n in seen:
                continue
            seen.add(n)
            variants.append(c)
        variants = variants[:MAX_VARIANTS]

        own_src = ""
        m = re.search(r"\[\[([^\]]+)\]\]", src)
        if m:
            own_src = m.group(1).split("#")[0]
        extra_srcs = [s for s in dict.fromkeys(other_sources) if s != own_src]

        body = f"\n# {claim}\n"
        if quote:
            body += f"\n> {quote}\n"
        if src:
            body += f"\n{src}\n"
        if variants:
            body += "\nFormulations across sources:\n" + \
                "\n".join(f"- {v}" for v in variants) + "\n"
        if extra_srcs:
            body += "\nAlso distilled in: " + \
                ", ".join(f"[[{s}]]" for s in extra_srcs) + "\n"

        new_text = fm_block + body
        if new_text != text:
            rebuilt += 1
            if args.apply:
                cp.write_text(new_text, encoding="utf-8")
    print(f"canonical bodies rebuilt: {rebuilt} "
          f"mode={'apply' if args.apply else 'dry-run'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
