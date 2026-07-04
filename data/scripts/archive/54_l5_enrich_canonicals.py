#!/usr/bin/env python3
"""L5 dedup — step 5: faithful merged bodies (variant formulations).

Gate diagnosis (recall_l5 first run, 0.925): replacing every member's distilled
claim with only the LLM's chosen canonical claim THREW AWAY retrieval surface —
the members' original H1 claims are themselves distilled content and the best
phrasings of the merged neuron. This script appends a "Formulations across
sources:" section to every merge-canonical: the canonical's own pre-merge claim
(from the pre-L5 backup) + each merged member's claim (from the archive),
deduped, excluding ones effectively equal to the new H1. No new content is
invented — every line existed as a distilled claim before the merge.

Idempotent: skips canonicals that already carry the section.
Usage: .venv/bin/python data/scripts/54_l5_enrich_canonicals.py [--apply]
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
MARKER = "Formulations across sources:"
MAX_VARIANTS = 4


def h1_of(path: Path) -> str:
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("# "):
                return line.strip()[2:].strip()
    except OSError:
        pass
    return ""


def norm(s: str) -> str:
    return re.sub(r"\W+", "", s.lower())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    plan = json.loads(PLAN.read_text())
    enriched = 0
    variants_added = 0
    for rec in plan["applied"]:
        cp = ROOT / rec["canonical_path"]
        if not cp.exists():
            continue
        text = cp.read_text(encoding="utf-8")
        if MARKER in text:
            continue
        new_h1 = h1_of(cp)
        cands: list[str] = []
        # canonical's own pre-merge claim (from backup)
        bak = BACKUP / Path(rec["canonical_path"]).relative_to("vault")
        c = h1_of(bak)
        if c:
            cands.append(c)
        # each merged member's claim (from archive)
        mentor = Path(rec["canonical_path"]).parts[2]
        for slug in rec["merged_away"]:
            c = h1_of(ARCHIVE / mentor / f"{slug}.md")
            if c:
                cands.append(c)
        seen = {norm(new_h1)}
        variants = []
        for c in cands:
            n = norm(c)
            if n in seen:
                continue
            seen.add(n)
            variants.append(c)
        variants = variants[:MAX_VARIANTS]
        if not variants:
            continue
        section = MARKER + "\n" + "\n".join(f"- {v}" for v in variants) + "\n"
        if not text.endswith("\n"):
            text += "\n"
        text += "\n" + section
        enriched += 1
        variants_added += len(variants)
        if args.apply:
            cp.write_text(text, encoding="utf-8")
    print(f"canonicals enriched: {enriched}  variant lines: {variants_added} "
          f"mode={'apply' if args.apply else 'dry-run'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
