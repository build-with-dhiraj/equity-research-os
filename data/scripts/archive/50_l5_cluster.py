#!/usr/bin/env python3
"""L5 dedup — step 1: cluster atomic notes by embedding similarity.

Pulls the 2,123 atomic vectors ALREADY in vault/.lancedb (no re-embedding),
builds a cosine-similarity graph at >= --threshold (default 0.92), and emits
merge-candidate clusters via union-find (connected components).

HARD CONSTRAINTS baked in:
  - Same-mentor only: an atomic's `mentor:` is the actual speaker (vault
    CLAUDE.md rule 2). Cross-mentor pairs >= threshold are reported but NEVER
    clustered for merge.
  - tension_with pairs are annotated on the cluster so the confirm pass can
    block them from merging.

Output: data/state/l5_clusters.json
  { "threshold": 0.92, "clusters": [ {id, members:[{slug, path, mentor, kind,
    claim, quote, inbound, source_note, ...}], pair_sims, tension_pairs} ],
    "cross_mentor_pairs": [...], "known_example_check": {...} }

Usage:
  .venv/bin/python data/scripts/50_l5_cluster.py [--threshold 0.92]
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
from collections import defaultdict
from pathlib import Path

import numpy as np
import yaml

VAULT = REPO_ROOT / "vault"
DB = VAULT / ".lancedb"
OUT = REPO_ROOT / "data/state/l5_clusters.json"

TYPED_EDGE_KEYS = ("supports", "refines", "tension_with", "example_of",
                   "generalizes", "prerequisite_of")

WIKILINK_RE = re.compile(r"\[\[([^\]\|#]+)(?:#[^\]\|]*)?(?:\|[^\]]*)?\]\]")


def split_frontmatter(text: str):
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


def as_links(v) -> list[str]:
    """Frontmatter value -> list of bare slugs."""
    if v is None:
        return []
    items = v if isinstance(v, (list, tuple)) else [v]
    out = []
    for x in items:
        s = str(x).strip().strip("'\"")
        m = WIKILINK_RE.search(s)
        if m:
            out.append(m.group(1).strip())
        elif s:
            out.append(s.replace("[[", "").replace("]]", "").split("#")[0].split("|")[0].strip())
    return out


def parse_body(body: str) -> tuple[str, str]:
    """Return (claim from H1, first blockquote)."""
    claim, quote = "", ""
    for line in body.splitlines():
        ls = line.strip()
        if not claim and ls.startswith("# "):
            claim = ls[2:].strip()
        if not quote and ls.startswith("> "):
            quote = ls[2:].strip()
        if claim and quote:
            break
    return claim, quote


def inbound_counts() -> dict[str, int]:
    """Count inbound wikilinks per target stem across the whole vault."""
    counts: dict[str, int] = defaultdict(int)
    for p in VAULT.rglob("*.md"):
        if ".obsidian" in p.parts or "_archive" in p.parts:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        self_stem = p.stem
        for m in WIKILINK_RE.finditer(text):
            tgt = m.group(1).strip()
            if tgt and tgt != self_stem:
                counts[tgt] += 1
    return counts


class DSU:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, a: int) -> int:
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a: int, b: int):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=0.92)
    ap.add_argument("--report-pair", nargs=2, default=None,
                    help="print cosine for two atomic slugs and exit")
    args = ap.parse_args()

    import lancedb
    db = lancedb.connect(str(DB))
    tbl = db.open_table("items")
    rows = [r for r in tbl.to_arrow().to_pylist() if "/atomic/" in r["vault_path"]]
    print(f"atomic rows in index: {len(rows)}")

    paths = [r["vault_path"] for r in rows]
    vecs = np.array([r["vector"] for r in rows], dtype=np.float32)
    vecs /= (np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-12)
    sims = vecs @ vecs.T

    slug_of = [Path(p).stem for p in paths]
    idx_of_slug = {s: i for i, s in enumerate(slug_of)}

    if args.report_pair:
        a, b = args.report_pair
        print(f"cos({a}, {b}) = {sims[idx_of_slug[a], idx_of_slug[b]]:.4f}")
        return 0

    # Load frontmatter for every atomic (mentor constraint + metadata).
    meta: list[dict] = []
    for p in paths:
        fp = ROOT / p.replace("vault/", "vault/", 1)
        fp = VAULT / Path(p).relative_to("vault")
        text = fp.read_text(encoding="utf-8")
        fm, body = split_frontmatter(text)
        fm = fm or {}
        claim, quote = parse_body(body)
        meta.append({
            "path": p,
            "slug": Path(p).stem,
            "mentor": str(fm.get("mentor", "")).strip(),
            "kind": str(fm.get("kind", "")).strip(),
            "claim": claim,
            "quote": quote,
            "source_note": as_links(fm.get("source_note")),
            "themes": as_links(fm.get("themes")),
            "tension_with": as_links(fm.get("tension_with")),
        })

    print("computing inbound link counts...")
    inb = inbound_counts()
    for m in meta:
        m["inbound"] = inb.get(m["slug"], 0)

    thr = args.threshold
    n = len(rows)
    iu, ju = np.triu_indices(n, k=1)
    mask = sims[iu, ju] >= thr
    pairs = list(zip(iu[mask].tolist(), ju[mask].tolist(),
                     sims[iu, ju][mask].tolist()))
    print(f"pairs >= {thr}: {len(pairs)}")

    dsu = DSU(n)
    cross_mentor = []
    same_pairs = []
    for i, j, s in pairs:
        if meta[i]["mentor"] != meta[j]["mentor"]:
            cross_mentor.append({"a": meta[i]["slug"], "b": meta[j]["slug"],
                                 "a_mentor": meta[i]["mentor"],
                                 "b_mentor": meta[j]["mentor"],
                                 "cos": round(s, 4)})
            continue
        same_pairs.append((i, j, s))
        dsu.union(i, j)

    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        groups[dsu.find(i)].append(i)
    clusters = [g for g in groups.values() if len(g) >= 2]
    clusters.sort(key=len, reverse=True)

    pair_lookup: dict[int, list] = defaultdict(list)
    for i, j, s in same_pairs:
        pair_lookup[dsu.find(i)].append((i, j, s))

    out_clusters = []
    for cid, g in enumerate(clusters):
        root = dsu.find(g[0])
        members = [meta[i] for i in sorted(g, key=lambda x: -meta[x]["inbound"])]
        slugs = {m["slug"] for m in members}
        tension_pairs = []
        for m in members:
            for t in m["tension_with"]:
                if t in slugs and t != m["slug"]:
                    tension_pairs.append(sorted([m["slug"], t]))
        tension_pairs = [list(x) for x in {tuple(x) for x in tension_pairs}]
        out_clusters.append({
            "id": cid,
            "size": len(members),
            "members": members,
            "pair_sims": [
                {"a": meta[i]["slug"], "b": meta[j]["slug"], "cos": round(s, 4)}
                for i, j, s in sorted(pair_lookup[root], key=lambda x: -x[2])
            ],
            "tension_pairs": tension_pairs,
        })

    # Known-example verification
    trio = ["focus-on-few-great-opportunities",
            "focus-on-few-high-conviction-opportunities",
            "focus-on-few-high-quality-opportunities"]
    trio_idx = [idx_of_slug.get(s) for s in trio]
    trio_check = {"trio": trio, "all_in_index": all(i is not None for i in trio_idx)}
    if trio_check["all_in_index"]:
        trio_check["pairwise_cos"] = {
            f"{trio[a]} ~ {trio[b]}": round(float(sims[trio_idx[a], trio_idx[b]]), 4)
            for a in range(3) for b in range(a + 1, 3)
        }
        roots = {dsu.find(i) for i in trio_idx}
        trio_check["same_cluster_at_threshold"] = len(roots) == 1
        if len(roots) == 1:
            trio_check["cluster_id"] = next(
                c["id"] for c in out_clusters
                if trio[0] in {m["slug"] for m in c["members"]})

    summary = {
        "threshold": thr,
        "n_atomics": n,
        "n_pairs_over_threshold": len(pairs),
        "n_same_mentor_pairs": len(same_pairs),
        "n_cross_mentor_pairs_skipped": len(cross_mentor),
        "n_clusters": len(clusters),
        "n_notes_in_clusters": sum(len(g) for g in clusters),
        "size_histogram": dict(sorted(
            ((str(sz), sum(1 for g in clusters if len(g) == sz))
             for sz in {len(g) for g in clusters}), key=lambda kv: int(kv[0]))),
        "known_example_check": trio_check,
    }
    OUT.write_text(json.dumps({"summary": summary,
                               "clusters": out_clusters,
                               "cross_mentor_pairs": cross_mentor}, indent=1))
    print(json.dumps(summary, indent=2))
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
