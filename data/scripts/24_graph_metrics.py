#!/usr/bin/env python3
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

# DEPRECATED: over-counts top-hub-share; use the canonical obsidian-graph-audit CLI for graph health.
"""
24_graph_metrics.py — Read-only Obsidian graph-health auditor.

Implements the 8-dimension graph-health rubric:
  ~/.claude/skills/obsidian-vault-architect/references/graph-health-rubric.md

Nodes  = every *.md file under the vault (node id = filename stem, no .md).
Edges  = every [[target]] occurrence in BOTH frontmatter values AND body text.
         - strip #^anchor and |alias from target
         - count an edge only when <target>.md exists somewhere in the vault
         - dangling links (target not found) are ignored for the graph but
           reported separately as a count.
Degree / community metrics treat edges as UNDIRECTED.
Link density uses DIRECTED edge count (total directed edges / total notes).

Run with the venv Python (3.11) for Louvain modularity:
    .venv/bin/python 24_graph_metrics.py --out <path>
If networkx / python-louvain are unavailable, a clearly-labeled
connected-components modularity PROXY is computed instead.

READ-ONLY: never writes to the vault.
"""
import argparse
import json
import os
import re
import sys
from collections import defaultdict

VAULT_ROOT = str(VAULT_DIR)

# [[target]] / [[target|alias]] / [[target#heading]] / [[target#^block]]
WIKILINK_RE = re.compile(r"\[\[([^\]]+?)\]\]")


def strip_target(raw):
    """Strip alias (|...) and anchors (#..., #^...) from a wikilink target."""
    t = raw.strip()
    # alias first: target|alias
    if "|" in t:
        t = t.split("|", 1)[0]
    # heading / block anchor
    if "#" in t:
        t = t.split("#", 1)[0]
    return t.strip()


def split_frontmatter(text):
    """Return (frontmatter_text, body_text). Frontmatter delimited by leading '---'."""
    if not text.startswith("---"):
        return "", text
    # find the closing '---' on its own line after the first
    lines = text.split("\n")
    if lines[0].strip() != "---":
        return "", text
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            fm = "\n".join(lines[1:i])
            body = "\n".join(lines[i + 1:])
            return fm, body
    # no closing delimiter -> treat all as body (malformed)
    return "", text


def collect_files(root):
    files = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            if fn.endswith(".md"):
                files.append(os.path.join(dirpath, fn))
    return files


def grade(value, bands, higher_better):
    """
    bands: list of (letter, threshold) in order A,B,C,D.
    higher_better=True  -> grade A if value >= bands[A][1], etc.
    higher_better=False -> grade A if value <= bands[A][1], etc.
    Anything failing all four bands -> 'F'.
    """
    for letter, thr in bands:
        if higher_better:
            if value >= thr:
                return letter
        else:
            if value <= thr:
                return letter
    return "F"


def grade_modularity(m):
    # A 0.40-0.65, B 0.30-0.75, C 0.20-0.85, else D/F
    if 0.40 <= m <= 0.65:
        return "A"
    if 0.30 <= m <= 0.75:
        return "B"
    if 0.20 <= m <= 0.85:
        return "C"
    # below 0.20 (amorphous) or above 0.85 (extreme silo) -> D/F
    # Use D for mild miss, F for severe.
    if m < 0.20:
        return "F" if m < 0.10 else "D"
    # m > 0.85
    return "F" if m > 0.92 else "D"


def worst_grade(grades):
    order = "ABCDF"
    worst = "A"
    for g in grades:
        if order.index(g) > order.index(worst):
            worst = g
    return worst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="dump JSON metrics to this path")
    ap.add_argument("--root", default=VAULT_ROOT)
    args = ap.parse_args()
    root = args.root

    files = collect_files(root)
    # node id = filename stem (basename without .md). Obsidian resolves by stem.
    node_ids = set()
    stem_to_paths = defaultdict(list)
    for p in files:
        stem = os.path.basename(p)[:-3]
        node_ids.add(stem)
        stem_to_paths[stem].append(p)

    total_notes = len(files)

    # Directed edges (source -> target), and dangling tally.
    directed_edges = 0
    dangling = 0
    dangling_examples = defaultdict(int)
    # undirected adjacency (set of neighbors) for degree/community
    adj = defaultdict(set)
    # weighted undirected edge multiplicities for Louvain
    edge_weight = defaultdict(int)  # frozenset({a,b}) -> count
    fm_wikilink_notes = 0  # notes with >=1 wikilink in any frontmatter value

    for p in files:
        src = os.path.basename(p)[:-3]
        with open(p, "r", encoding="utf-8") as fh:
            text = fh.read()
        fm, body = split_frontmatter(text)

        # frontmatter wikilink adoption
        if fm and WIKILINK_RE.search(fm):
            fm_wikilink_notes += 1

        # edges from BOTH frontmatter and body
        for chunk in (fm, body):
            if not chunk:
                continue
            for m in WIKILINK_RE.finditer(chunk):
                tgt = strip_target(m.group(1))
                if not tgt:
                    continue
                if tgt in node_ids:
                    directed_edges += 1
                    if tgt != src:
                        adj[src].add(tgt)
                        adj[tgt].add(src)
                        key = frozenset((src, tgt))
                        edge_weight[key] += 1
                else:
                    dangling += 1
                    if len(dangling_examples) < 50:
                        dangling_examples[tgt] += 1

    # Degrees (undirected, unique neighbors)
    degrees = {n: len(adj[n]) for n in node_ids}
    deg_values = list(degrees.values())

    orphans = sum(1 for d in deg_values if d == 0)
    near_orphans = sum(1 for d in deg_values if d == 1)
    connected2 = sum(1 for d in deg_values if d >= 2)

    pct = lambda c: (100.0 * c / total_notes) if total_notes else 0.0

    # (1) link density = directed edges / total notes
    link_density = directed_edges / total_notes if total_notes else 0.0

    # (5)(6) hub metrics — by undirected unique-neighbor degree
    sorted_hubs = sorted(degrees.items(), key=lambda kv: kv[1], reverse=True)
    total_undirected_edges = sum(deg_values) / 2.0  # each undirected edge counted twice
    hub1 = sorted_hubs[0] if sorted_hubs else (None, 0)
    hub2 = sorted_hubs[1] if len(sorted_hubs) > 1 else (None, 0)
    # top-hub edge-share: edges incident to #1 node / total undirected edges
    top_hub_share = (100.0 * hub1[1] / total_undirected_edges) if total_undirected_edges else 0.0
    # top:next ratio
    if hub2[1] > 0:
        top_next_ratio = hub1[1] / hub2[1]
    else:
        top_next_ratio = 1.0  # only one hub exists -> grade A by default (ratio<=2)

    # (7) modularity — Louvain if available, else proxy
    modularity_method = None
    modularity = None
    try:
        import networkx as nx
        import community as community_louvain  # python-louvain

        G = nx.Graph()
        G.add_nodes_from(node_ids)
        for key, w in edge_weight.items():
            a, b = tuple(key)
            G.add_edge(a, b, weight=w)
        partition = community_louvain.best_partition(G, weight="weight", random_state=42)
        modularity = community_louvain.modularity(partition, G, weight="weight")
        modularity_method = "louvain (python-louvain, seed=42, weighted)"
    except Exception as e:  # pragma: no cover
        # Connected-components modularity PROXY (clearly labeled).
        import networkx as _nx_fallback  # noqa
        try:
            import networkx as nx
            G = nx.Graph()
            G.add_nodes_from(node_ids)
            for key in edge_weight:
                a, b = tuple(key)
                G.add_edge(a, b)
            comps = list(nx.connected_components(G))
            communities = comps
        except Exception:
            # pure-stdlib union-find proxy
            parent = {n: n for n in node_ids}

            def find(x):
                while parent[x] != x:
                    parent[x] = parent[parent[x]]
                    x = parent[x]
                return x

            def union(a, b):
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[ra] = rb

            for key in edge_weight:
                a, b = tuple(key)
                union(a, b)
            groups = defaultdict(set)
            for n in node_ids:
                groups[find(n)].add(n)
            communities = list(groups.values())
        # Newman modularity from a fixed partition (connected components)
        m_edges = total_undirected_edges
        if m_edges > 0:
            node_comm = {}
            for ci, comm in enumerate(communities):
                for n in comm:
                    node_comm[n] = ci
            # sum over communities of (e_c/m - (d_c/2m)^2)
            from collections import Counter as _C
            intra = _C()
            degsum = _C()
            for n in node_ids:
                degsum[node_comm[n]] += degrees[n]
            for key in edge_weight:
                a, b = tuple(key)
                if node_comm[a] == node_comm[b]:
                    intra[node_comm[a]] += 1
            mod = 0.0
            for ci in set(node_comm.values()):
                ec = intra[ci]
                dc = degsum[ci]
                mod += (ec / m_edges) - (dc / (2 * m_edges)) ** 2
            modularity = mod
        else:
            modularity = 0.0
        modularity_method = ("PROXY: connected-components Newman modularity "
                             "(python-louvain unavailable: %s)" % type(e).__name__)

    # (8) frontmatter-wikilink adoption
    fm_adoption = pct(fm_wikilink_notes)

    # ---- assemble metrics with grades ----
    dims = []

    dims.append({
        "n": 1, "name": "Link density", "value": round(link_density, 4),
        "display": "%.3f" % link_density,
        "grade": grade(link_density, [("A", 4.0), ("B", 2.5), ("C", 1.5), ("D", 0.8)], True),
    })
    orphan_pct = pct(orphans)
    dims.append({
        "n": 2, "name": "Orphan %", "value": round(orphan_pct, 4),
        "display": "%.2f%%" % orphan_pct,
        "grade": grade(orphan_pct, [("A", 10), ("B", 20), ("C", 30), ("D", 40)], False),
    })
    near_pct = pct(near_orphans)
    dims.append({
        "n": 3, "name": "Near-orphan %", "value": round(near_pct, 4),
        "display": "%.2f%%" % near_pct,
        "grade": grade(near_pct, [("A", 15), ("B", 25), ("C", 35), ("D", 45)], False),
    })
    conn_pct = pct(connected2)
    dims.append({
        "n": 4, "name": "Connected >=2 %", "value": round(conn_pct, 4),
        "display": "%.2f%%" % conn_pct,
        "grade": grade(conn_pct, [("A", 75), ("B", 60), ("C", 45), ("D", 30)], True),
    })
    dims.append({
        "n": 5, "name": "Top-hub edge-share", "value": round(top_hub_share, 4),
        "display": "%.2f%%" % top_hub_share,
        "grade": grade(top_hub_share, [("A", 5), ("B", 10), ("C", 15), ("D", 20)], False),
    })
    dims.append({
        "n": 6, "name": "Top:next hub ratio", "value": round(top_next_ratio, 4),
        "display": "%.3f" % top_next_ratio,
        "grade": grade(top_next_ratio, [("A", 2.0), ("B", 3.0), ("C", 5.0), ("D", 8.0)], False),
    })
    dims.append({
        "n": 7, "name": "Modularity", "value": round(modularity, 4),
        "display": "%.4f" % modularity,
        "grade": grade_modularity(modularity),
    })
    dims.append({
        "n": 8, "name": "Frontmatter-wikilink adoption", "value": round(fm_adoption, 4),
        "display": "%.2f%%" % fm_adoption,
        "grade": grade(fm_adoption, [("A", 80), ("B", 60), ("C", 40), ("D", 20)], True),
    })

    overall = worst_grade([d["grade"] for d in dims])

    result = {
        "vault_root": root,
        "total_notes": total_notes,
        "directed_edges": directed_edges,
        "undirected_edges": int(total_undirected_edges),
        "dangling_links": dangling,
        "dangling_examples": dict(sorted(dangling_examples.items(), key=lambda kv: -kv[1])[:20]),
        "orphans": orphans,
        "near_orphans": near_orphans,
        "connected_ge2": connected2,
        "top_hub": {"id": hub1[0], "degree": hub1[1]},
        "next_hub": {"id": hub2[0], "degree": hub2[1]},
        "frontmatter_wikilink_notes": fm_wikilink_notes,
        "modularity_method": modularity_method,
        "dimensions": dims,
        "overall_grade": overall,
    }

    # ---- print readable table ----
    print("=" * 78)
    print("OBSIDIAN GRAPH-HEALTH AUDIT  (read-only)")
    print("vault: %s" % root)
    print("notes: %d | directed edges: %d | undirected edges: %d | dangling: %d"
          % (total_notes, directed_edges, int(total_undirected_edges), dangling))
    print("modularity method: %s" % modularity_method)
    print("top hub: %s (deg %d) | next: %s (deg %d)"
          % (hub1[0], hub1[1], hub2[0], hub2[1]))
    print("-" * 78)
    print("%-3s %-32s %-12s %-6s" % ("#", "Dimension", "Value", "Grade"))
    print("-" * 78)
    for d in dims:
        print("%-3d %-32s %-12s %-6s" % (d["n"], d["name"], d["display"], d["grade"]))
    print("-" * 78)
    print("OVERALL GRADE (worst-of-8): %s" % overall)
    print("=" * 78)

    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2)
        print("Wrote JSON: %s" % args.out)

    return 0


if __name__ == "__main__":
    sys.exit(main())
