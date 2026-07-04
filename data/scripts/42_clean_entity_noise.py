#!/usr/bin/env python3
"""Cheap L5-style noise gate over the raw-NER entity graph.

The raw-layer NER (41_entity_layer_raw.py) reliably extracts the real investment
case-studies (Coca-Cola, GEICO, See's, Amex, Wells Fargo, BYD...) but also mis-tags
the *furniture of financial-news transcripts* as "company": media outlets (CNBC,
Yahoo, Fortune, NYT), regulators/government (Federal Reserve, SEC, FDIC, Treasury,
Congress), and market indices (S&P 500, Nasdaq, Dow Jones). These are not Buffett/
Munger investment case-studies and, left as company hubs, would pollute the company
view and dilute retrieval before Gate 2 measures it.

Rule (reported with counts):
  DROP an entity from the graph if its slug matches a curated denylist of
  media / regulator-government / market-index / generic-noise terms. Dropping ==
  remove from data/state/raw_entity_graph.json, delete any existing hub-note, and
  strip the slug from every raw note's `entities:` frontmatter line.

This is conservative: it only touches an explicit denylist (no heuristic guessing
that could nuke a real company). Real companies that happen to be one-offs are kept.

Usage:
  .venv/bin/python data/scripts/42_clean_entity_noise.py --apply
  /Users/Dhiraj/dev/invest/.venv/bin/python data/scripts/42_clean_entity_noise.py        # dry-run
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
ENTITIES_DIR = VAULT / "entities"
GRAPH = REPO_ROOT / "data/state/raw_entity_graph.json"

# Curated denylist of slugs that are NOT investment case-studies. Grouped for the report.
MEDIA = {
    "cnbc", "yahoo", "yahoo-finance", "bloomberg", "reuters", "forbes", "fortune",
    "new-york-times", "the-new-york-times", "nyt", "wall-street-journal",
    "the-wall-street-journal", "wsj", "barron-s", "barrons", "the-economist",
    "financial-times", "ft", "business-insider", "marketwatch", "cnn", "bbc",
    "fox-business", "the-washington-post-company", "associated-press", "ap",
    "motley-fool", "the-motley-fool", "seeking-alpha", "youtube", "twitter", "x",
}
REGULATOR_GOV = {
    "federal-reserve", "the-federal-reserve", "fed", "sec",
    "securities-and-exchange-commission", "fdic", "federal-deposit-insurance-corporation",
    "treasury", "u-s-treasury", "us-treasury", "the-treasury", "irs", "congress",
    "u-s-congress", "senate", "house-of-representatives", "fannie-mae-regulator",
    "department-of-justice", "doj", "ftc", "occ", "cftc", "white-house",
    "federal-government", "u-s-government", "us-government", "the-government",
    "federal-housing-finance-agency", "fhfa",
}
INDEX_MARKET = {
    "s-p-500", "sp-500", "s-p", "standard-poor-s", "standard-and-poor-s", "nasdaq",
    "dow-jones", "dow-jones-industrial-average", "the-dow", "russell-2000",
    "nyse", "new-york-stock-exchange", "wall-street", "the-stock-market",
    "the-market", "the-economy",
}
GENERIC_NOISE = {
    "o-leary-funds", "bell-canada", "the-company", "the-business", "this-company",
    "the-fund", "the-bank", "berkshire", "the-partnership",
}

DENY = MEDIA | REGULATOR_GOV | INDEX_MARKET | GENERIC_NOISE
GROUPS = {"media": MEDIA, "regulator/gov": REGULATOR_GOV,
          "index/market": INDEX_MARKET, "generic-noise": GENERIC_NOISE}


def split_fm(t: str):
    if not t.startswith("---"):
        return None, t
    e = t.find("\n---", 3)
    if e == -1:
        return None, t
    return t[3:e].strip(), t[e + 4:]


def strip_entity_from_raws(slug: str) -> int:
    """Remove [[slug]] from every raw note's entities: line. Returns #notes touched."""
    touched = 0
    for p in sorted(VAULT.glob("mentors/*/raw/*.md")):
        try:
            t = p.read_text()
        except OSError:
            continue
        fm, body = split_fm(t)
        if fm is None or "entities:" not in fm:
            continue
        m = re.search(r"^entities:.*$", fm, re.M)
        if not m or f"[[{slug}]]" not in m.group(0):
            continue
        links = re.findall(r"\[\[([^\]]+)\]\]", m.group(0))
        links = [x for x in links if x != slug]
        if links:
            line = "entities: [" + ", ".join(f'"[[{x}]]"' for x in links) + "]"
        else:
            line = ""
        new_fm = re.sub(r"^entities:.*$", line, fm, count=1, flags=re.M)
        new_fm = "\n".join(ln for ln in new_fm.splitlines() if ln.strip() != "")
        p.write_text("---\n" + new_fm.strip() + "\n---" + body)
        touched += 1
    return touched


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write changes (default: dry-run)")
    a = ap.parse_args()

    graph = json.loads(GRAPH.read_text())
    present = {s: graph[s] for s in DENY if s in graph}

    by_group = {g: [] for g in GROUPS}
    for s in present:
        for gname, members in GROUPS.items():
            if s in members:
                by_group[gname].append(s)
                break

    print("=== entity noise gate (denylist) ===")
    for gname, slugs in by_group.items():
        if slugs:
            print(f"  {gname:14}: {len(slugs)} -> " + ", ".join(sorted(slugs)))
    print(f"  TOTAL to drop: {len(present)}")
    if not a.apply:
        print("  (dry-run; pass --apply to drop)")
        return 0

    raw_notes_touched = 0
    hubs_deleted = 0
    for s in present:
        del graph[s]
        raw_notes_touched += strip_entity_from_raws(s)
        hub = ENTITIES_DIR / f"{s}.md"
        if hub.exists():
            hub.unlink()
            hubs_deleted += 1

    GRAPH.write_text(json.dumps(graph, indent=0))
    print(json.dumps({
        "dropped_entities": len(present),
        "hub_files_deleted": hubs_deleted,
        "raw_notes_cleaned": raw_notes_touched,
        "rule": "curated denylist: media outlets + regulators/government + market "
                "indices + generic placeholders are not investment case-studies",
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
