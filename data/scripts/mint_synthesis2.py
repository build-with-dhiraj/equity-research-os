#!/usr/bin/env python3
"""Round-2 synthesis bridge notes. Second-order: connects may include
existing round-1 synthesis slugs (meta-bridges between bridges).
Every [[slug]] (atomic, theme, synthesis) is verified on disk before writing."""
import json, glob, os, re, sys
from pathlib import Path
import yaml
sys.path.insert(0, "data/scripts")
import importlib, xsource_provenance
importlib.reload(xsource_provenance)
from xsource_provenance import analyze, slug_path, read_fm

VAULT = Path("/Users/pw/invest/vault")
SYNTH = VAULT / "_synthesis"
VALID_THEMES = {p.stem for p in (VAULT / "_moc" / "themes").glob("*.md")}

# query -> (round-2 unique slug, hand-picked 2-3 spanning MOC themes)
PLAN = {
    "q01": ("temperament-in-the-shareholder-letters-holding-through-panics",
            ["temperament-and-patience", "margin-of-safety", "capital-allocation"]),
    "q02": ("opportunity-cost-new-investment-versus-cash-or-holding",
            ["opportunity-cost", "capital-allocation", "margin-of-safety"]),
    "q03": ("shareholder-letters-on-patience-and-the-compounding-machine",
            ["compounding", "temperament-and-patience", "capital-allocation"]),
    "q04": ("moat-float-patience-as-a-self-reinforcing-compounding-machine",
            ["compounding", "moats", "capital-allocation"]),
    "q05": ("circle-of-competence-as-a-shield-against-misjudgment-biases",
            ["circle-of-competence", "mental-models", "temperament-and-patience"]),
    "q06": ("margin-of-safety-volatility-and-the-sell-decision",
            ["margin-of-safety", "intrinsic-value", "temperament-and-patience"]),
    "q07": ("owner-earnings-and-capital-allocation-as-intrinsic-value-engine",
            ["owner-earnings", "intrinsic-value", "capital-allocation"]),
    "q08": ("inversion-and-circle-of-competence-as-paired-risk-reducers",
            ["inversion", "circle-of-competence", "mental-models"]),
}

def pick_connects(r, n_max=8):
    """Pick atomics spanning >=2 source types, PLUS any routed synthesis notes."""
    by_type = {}
    seen = []
    for (a_slug, sn_slug, st) in r["atomics"]:
        ap = slug_path(a_slug)
        if not ap or "_synthesis" in str(ap):  # synthesis handled separately
            continue
        if a_slug in [x[0] for x in seen]:
            continue
        seen.append((a_slug, st))
        by_type.setdefault(st, []).append(a_slug)
    chosen = []
    for st, slugs in by_type.items():   # one per source type first (breadth)
        chosen.append(slugs[0])
    for a_slug, st in seen:
        if a_slug not in chosen and len(chosen) < n_max:
            chosen.append(a_slug)
    atomics = chosen[:n_max]
    # meta-bridges: the round-1 synthesis notes this query routed through
    meta = list(r["synthesis_hits"])
    return atomics, meta

def prov_map(r):
    m = {}
    for (a_slug, sn_slug, st) in r["atomics"]:
        m.setdefault(a_slug, (sn_slug, st))
    return m

def main():
    created = []
    tot_atomic_links = 0
    tot_meta_links = 0
    tot_theme_links = 0
    for f, (slug, themes) in PLAN.items():
        jp = f"data/manifests/xsource2/{f}.json"
        r = analyze(jp)
        themes = [t for t in themes if t in VALID_THEMES]
        assert all(slug_path(t) for t in themes), f"bad theme in {f}: {themes}"
        prov = prov_map(r)
        atomics, meta = pick_connects(r)
        # verify every slug resolves
        for c in atomics:
            assert slug_path(c), f"unresolved atomic {c}"
            assert slug_path(prov[c][0]), f"unresolved src note {prov[c][0]}"
        for ms in meta:
            assert slug_path(ms), f"unresolved synthesis {ms}"
            assert "_synthesis" in str(slug_path(ms)), f"{ms} not a synthesis note"
        connects = atomics + meta
        bridged = sorted({prov[c][1] for c in atomics} | ({"synthesis"} if meta else set()))
        answer = r["answer"].strip()
        sources_table = dict(r["source_notes"])

        L = ["---", "note_type: synthesis",
             f"question: {json.dumps(r['question'])}", "themes:"]
        for t in themes: L.append(f'  - "[[{t}]]"')
        L.append("connects:")
        for c in connects: L.append(f'  - "[[{c}]]"')
        L.append("source_types_bridged: [" + ", ".join(bridged) + "]")
        L.append("round: 2")
        L.append("status: draft")
        L.append("created: 2026-06-10")
        L.append("---\n")
        L.append(f"# {r['question']}\n")
        L.append(answer + "\n")
        L.append("## Sources bridged\n")
        order = {"letter":0,"meeting_transcript":1,"speech":2,"video_transcript":3,"youtube":4}
        for sn,(st,yr) in sorted(sources_table.items(),
                                 key=lambda kv:(order.get(kv[1][0],9), kv[1][1])):
            if slug_path(sn):
                L.append(f"- `{st}` {yr} — [[{sn}]]")
        if meta:
            L.append("")
            L.append("## Bridges to round-1 synthesis (meta-pathways)\n")
            for ms in meta:
                L.append(f"- [[{ms}]]")
        L.append("")
        L.append("## Connects\n")
        for c in atomics:
            sn, st = prov[c]
            L.append(f"- [[{c}]] — from `{st}` source [[{sn}]]")
        for ms in meta:
            L.append(f"- [[{ms}]] — round-1 synthesis bridge (meta-link)")
        L.append("")
        out = SYNTH / f"{slug}.md"
        assert not out.exists(), f"SLUG COLLISION: {slug}"
        out.write_text("\n".join(L), encoding="utf-8")
        created.append(str(out))
        tot_atomic_links += len(atomics)
        tot_meta_links += len(meta)
        tot_theme_links += len(themes)
        print(f"{f} -> {slug}.md | atomics={len(atomics)} meta={len(meta)} "
              f"themes={len(themes)} bridged={bridged}")
    print(f"\nCreated {len(created)} round-2 notes")
    print(f"  cross-source atomic links: {tot_atomic_links}")
    print(f"  meta-bridge (synth->synth) links: {tot_meta_links}")
    print(f"  theme-MOC links: {tot_theme_links}")
    print(f"  TOTAL new frontmatter edges: "
          f"{tot_atomic_links+tot_meta_links+tot_theme_links}")
    return created

if __name__ == "__main__":
    main()
