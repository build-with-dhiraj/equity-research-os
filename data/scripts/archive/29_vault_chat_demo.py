#!/usr/bin/env python3
"""Run the 3 demo questions, verify every cited slug resolves on disk, dump manifest."""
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
sys.path.insert(0, str(SCRIPT_DIR))

import importlib.util
spec = importlib.util.spec_from_file_location("vault_chat", SCRIPT_DIR / "29_vault_chat.py")
vc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vc)

QUESTIONS = [
    "What does Charlie Munger mean by the psychology of human misjudgment?",
    "How does Warren Buffett decide whether a business has a durable moat?",
    "When should a long-term investor actually sell a stock?",
]

# index slugs -> disk path, to verify any [[slug]] mentioned in an answer resolves.
_SLUG_INDEX: dict[str, str] = {}
for p in VAULT.rglob("*.md"):
    _SLUG_INDEX.setdefault(p.stem, str(p))

_WIKILINK = re.compile(r"\[\[([^\]#|]+)")


def resolves(slug: str) -> bool:
    return slug.strip() in _SLUG_INDEX


def main() -> int:
    out = []
    for q in QUESTIONS:
        res = vc.answer_question(q, k=10, mentor=None)

        # every slug cited in the prose
        cited_in_answer = sorted({s.strip() for s in _WIKILINK.findall(res["answer"])})
        unresolved_answer = [s for s in cited_in_answer if not resolves(s)]

        # every source slug
        src_slugs = [s["slug"] for s in res["sources"]]
        unresolved_sources = [s["slug"] for s in res["sources"] if not s["resolves"]]

        res["_check"] = {
            "cited_slugs_in_answer": cited_in_answer,
            "unresolved_in_answer": unresolved_answer,
            "source_slugs": src_slugs,
            "unresolved_sources": unresolved_sources,
            "all_resolve": not unresolved_answer and not unresolved_sources,
        }
        out.append(res)

        print("=" * 88)
        print("Q:", q)
        print("-" * 88)
        print(res["answer"])
        print("-" * 88)
        print("Source slugs:", src_slugs)
        print("Cited-in-answer slugs:", cited_in_answer)
        print("Unresolved (answer):", unresolved_answer or "NONE")
        print("Unresolved (sources):", unresolved_sources or "NONE")
        print("ALL CITED SLUGS RESOLVE:", res["_check"]["all_resolve"])
        print()

    manifest = REPO_ROOT / "data" / "manifests" / "vault-chat-demo.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({"questions": out}, indent=2), encoding="utf-8")
    print("Manifest:", manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
