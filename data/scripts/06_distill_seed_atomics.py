#!/usr/bin/env python3
"""Create seed atomic principle notes from high-signal raw sources.

Reads selected raw notes and emits draft atomics with source_note backlinks.
This is a rules-based seed pass — not LLM synthesis.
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

import re
from datetime import datetime, timezone
from pathlib import Path


SEEDS = [
    {
        "mentor": "warren-buffett",
        "raw_slug": "warren-buffett-lecture-university-of-florida-1998",
        "atomics": [
            {
                "slug": "circle-of-competence-stay-inside",
                "kind": "principle",
                "themes": ["circle-of-competence"],
                "anchor": "^ts-",
                "needle": "circle of competence",
                "claim": "Buffett frames investing as staying inside a circle of competence — knowing what you understand and refusing to act outside it.",
            },
            {
                "slug": "intrinsic-value-discount-to-value",
                "kind": "principle",
                "themes": ["intrinsic-value", "margin-of-safety"],
                "needle": "intrinsic value",
                "claim": "Price is what you pay; value is what you get. Margin of safety exists when market price sits below conservatively estimated intrinsic value.",
            },
            {
                "slug": "wonderful-business-at-fair-price",
                "kind": "heuristic",
                "themes": ["quality-vs-price", "moats"],
                "needle": "wonderful company",
                "claim": "Shift from buying fair businesses cheaply to buying wonderful businesses at fair prices — quality and durability matter more than initial bargain.",
            },
        ],
    },
    {
        "mentor": "warren-buffett",
        "raw_slug": "berkshire-letter-2024",
        "atomics": [
            {
                "slug": "thumb-sucking-delay-correction",
                "kind": "heuristic",
                "themes": ["temperament-and-patience", "mental-models"],
                "needle": "thumb-sucking",
                "claim": "Delaying correction of mistakes is the cardinal personnel sin — Munger called it thumb-sucking; problems cannot be wished away.",
            },
            {
                "slug": "owner-earnings-vs-accounting-earnings",
                "kind": "principle",
                "themes": ["owner-earnings", "intrinsic-value"],
                "needle": "owner earnings",
                "claim": "Owner earnings — reported earnings plus non-cash charges minus capital required to maintain competitive position — better approximates economic earnings than GAAP alone.",
            },
        ],
    },
    {
        "mentor": "charlie-munger",
        "raw_slug": "charlie-munger-psychology-of-human-misjudgment",
        "atomics": [
            {
                "slug": "psychology-of-human-misjudgment-lollapalooza",
                "kind": "mental-model",
                "themes": ["mental-models", "lollapalooza-effects"],
                "needle": "lollapalooza",
                "claim": "Multiple cognitive biases acting together produce extreme outcomes — Munger's lollapalooza effect explains why rational models alone fail in markets and organizations.",
            },
            {
                "slug": "inversion-avoid-stupidity",
                "kind": "principle",
                "themes": ["inversion"],
                "needle": "invert",
                "claim": "Invert, always invert — solve hard problems by asking what would guarantee failure, then systematically avoid those paths.",
            },
        ],
    },
]


def find_anchor(raw_text: str, needle: str) -> str:
    needle_l = needle.lower()
    for line in raw_text.splitlines():
        if needle_l in line.lower() and "^ts-" in line:
            m = re.search(r"\^ts-\d+", line)
            if m:
                return m.group(0)
        if needle_l in line.lower() and "^p-" in line:
            m = re.search(r"\^p-\d+", line)
            if m:
                return m.group(0)
    return "^p-1"


def write_atomic(mentor: str, raw_slug: str, spec: dict, raw_text: str) -> Path | None:
    atomic_dir = ROOT / "vault/mentors" / mentor / "atomic"
    atomic_dir.mkdir(parents=True, exist_ok=True)
    out = atomic_dir / f"{spec['slug']}.md"
    if out.exists():
        return None
    anchor = find_anchor(raw_text, spec.get("needle", ""))
    themes_yaml = "\n".join(f'  - "[[{t}]]"' for t in spec["themes"])
    today = datetime.now(timezone.utc).date().isoformat()
    body = f"""---
note_type: atomic
mentor: {mentor}
kind: {spec['kind']}
source_note: "[[{raw_slug}#{anchor}]]"
themes:
{themes_yaml}
status: draft
created: {today}
merged_from: 1
---

# {spec['claim'].split('—')[0].strip()}

## Claim

{spec['claim']}

## When this applies

- Evaluating whether you truly understand a business before sizing a position
- Designing checklists to counteract bias in committee decisions

## When this does NOT apply

- When the edge is purely statistical/quantitative with verified backtests (process edge, not narrative edge)
- When time-critical risk management overrides slow conviction-building

## Related

- Source: [[{raw_slug}]]
"""
    out.write_text(body)
    return out


def main():
    written = 0
    for seed in SEEDS:
        raw_path = ROOT / "vault/mentors" / seed["mentor"] / "raw" / f"{seed['raw_slug']}.md"
        if not raw_path.exists():
            print(f"SKIP missing raw: {raw_path.name}")
            continue
        raw_text = raw_path.read_text()
        for spec in seed["atomics"]:
            if write_atomic(seed["mentor"], seed["raw_slug"], spec, raw_text):
                written += 1
                print(f"Wrote {spec['slug']}")
    print(f"total_new_atomics={written}")


if __name__ == "__main__":
    main()
