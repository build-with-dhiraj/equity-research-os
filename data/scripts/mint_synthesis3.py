#!/usr/bin/env python3
"""Round-3: escalating-order lattice notes. q01->order2 ... q10->order11.
Each note chains the PREVIOUS round-3 note (one order higher each step) plus
retrieved cross-source atomics and existing lower-order synthesis bridges.
HARD RULE: every [[slug]] resolves on disk."""
import json, os, re, sys
from pathlib import Path
import yaml
sys.path.insert(0, "data/scripts")
import importlib, xsource_provenance, synthesis_depth
importlib.reload(xsource_provenance); importlib.reload(synthesis_depth)
from xsource_provenance import analyze, slug_path
from synthesis_depth import order_of, is_synth

VAULT = Path("/Users/pw/invest/vault")
SYNTH = VAULT / "_synthesis"
VALID_THEMES = {p.stem for p in (VAULT / "_moc" / "themes").glob("*.md")}

# query -> (round-3 slug, target order, 2-3 real MOC themes, anchor synth notes to chain)
PLAN = {
    "q01": ("opportunity-cost-shapes-capital-allocation-r3", 2,
            ["opportunity-cost", "capital-allocation"], []),
    "q02": ("opportunity-cost-patience-capital-allocation-compounding-r3", 3,
            ["opportunity-cost", "compounding", "capital-allocation"],
            ["insurance-float-and-disciplined-capital-allocation-compounding"]),
    "q03": ("temperament-opportunity-moat-patience-compounding-machine-r3", 4,
            ["compounding", "moats", "temperament-and-patience"],
            ["moat-float-patience-as-a-self-reinforcing-compounding-machine"]),
    "q04": ("competence-temperament-safety-market-patience-through-crash-r3", 5,
            ["temperament-and-patience", "margin-of-safety", "circle-of-competence"],
            ["margin-of-safety-volatility-and-the-sell-decision"]),
    "q05": ("moat-owner-earnings-float-patience-compounding-engine-r3", 6,
            ["compounding", "owner-earnings", "capital-allocation"],
            ["owner-earnings-and-capital-allocation-as-intrinsic-value-engine"]),
    "q06": ("competence-inversion-psychology-discipline-r3", 7,
            ["mental-models", "inversion", "circle-of-competence"],
            ["circle-of-competence-as-a-shield-against-misjudgment-biases",
             "inversion-and-circle-of-competence-as-paired-risk-reducers"]),
    "q07": ("full-theory-of-business-value-r3", 8,
            ["intrinsic-value", "owner-earnings", "quality-vs-price"],
            ["owner-earnings-and-capital-allocation-as-intrinsic-value-engine"]),
    "q08": ("mungers-latticework-for-rational-investing-r3", 9,
            ["mental-models", "lollapalooza-effects", "circle-of-competence"],
            ["circle-of-competence-as-a-shield-against-misjudgment-biases"]),
    "q09": ("unified-buffett-munger-philosophy-r3", 10,
            ["intrinsic-value", "circle-of-competence", "mental-models"],
            ["margin-of-safety-volatility-and-the-sell-decision"]),
    "q10": ("whole-worldview-rational-lifelong-wealth-building-r3", 11,
            ["mental-models", "temperament-and-patience", "lollapalooza-effects"],
            ["margin-of-safety-volatility-and-the-sell-decision"]),
}

CHAIN_ORDER = ["q01","q02","q03","q04","q05","q06","q07","q08","q09","q10"]

def prov_map(r):
    m = {}
    for (a, sn, st) in r["atomics"]:
        m.setdefault(a, (sn, st))
    return m

def pick_atomics(r, n=5):
    """cross-source atomics (non-synthesis), one per type first for breadth."""
    by_type, seen = {}, []
    for (a, sn, st) in r["atomics"]:
        ap = slug_path(a)
        if not ap or "_synthesis" in str(ap):
            continue
        if a in [x[0] for x in seen]:
            continue
        seen.append((a, st)); by_type.setdefault(st, []).append(a)
    chosen = [v[0] for v in by_type.values()]
    for a, st in seen:
        if a not in chosen and len(chosen) < n:
            chosen.append(a)
    return chosen[:n]

def main():
    created = []
    prev_slug = None
    tot_atomic = tot_meta = tot_theme = 0
    orders_final = {}
    for f in CHAIN_ORDER:
        slug, target, themes, anchors = PLAN[f]
        r = analyze(f"data/manifests/xsource3/{f}.json")
        themes = [t for t in themes if t in VALID_THEMES]
        assert all(slug_path(t) for t in themes), f"bad theme {f}"
        prov = prov_map(r)
        atomics = pick_atomics(r)
        # meta-bridges: previous round-3 note (climbs order) + plan anchors that
        #   were actually retrieved + any retrieved synth at/above order target-2
        meta = []
        if prev_slug:
            meta.append(prev_slug)              # the climbing chain link
        for a in anchors:
            if a not in meta and slug_path(a):
                meta.append(a)
        # also fold in retrieved existing synth notes for breadth (dedup)
        for s in r["synthesis_hits"]:
            if s not in meta and s != slug and slug_path(s):
                meta.append(s)
        meta = meta[:6]
        connects = atomics + meta
        # verify
        for c in atomics:
            assert slug_path(c), f"unresolved atomic {c}"
            assert slug_path(prov[c][0]), f"unresolved srcnote {prov[c][0]}"
        for m in meta:
            assert slug_path(m) and "_synthesis" in str(slug_path(m)), f"bad meta {m}"
        bridged = sorted({prov[c][1] for c in atomics} | ({"synthesis"} if meta else set()))
        answer = r["answer"].strip()
        sources_table = dict(r["source_notes"])

        L = ["---", "note_type: synthesis",
             f"question: {json.dumps(r['question'])}",
             f"target_order: {target}", "themes:"]
        for t in themes: L.append(f'  - "[[{t}]]"')
        L.append("connects:")
        for c in connects: L.append(f'  - "[[{c}]]"')
        L.append("source_types_bridged: [" + ", ".join(bridged) + "]")
        L.append("round: 3")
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
        L.append("")
        L.append("## Chained synthesis bridges (meta / higher-order pathways)\n")
        for m in meta:
            L.append(f"- [[{m}]] (order {order_of(m)})")
        L.append("")
        L.append("## Connects\n")
        for c in atomics:
            sn, st = prov[c]
            L.append(f"- [[{c}]] — from `{st}` source [[{sn}]]")
        for m in meta:
            L.append(f"- [[{m}]] — synthesis bridge (order {order_of(m)})")
        L.append("")
        out = SYNTH / f"{slug}.md"
        assert not out.exists(), f"COLLISION {slug}"
        out.write_text("\n".join(L), encoding="utf-8")
        # register the new note in the shared slug index so the next note in the
        # chain (and order_of) can resolve it; invalidate depth cache
        xsource_provenance._slug_index[slug] = out
        import synthesis_depth as sd
        sd._cache.clear()
        achieved = order_of(slug)
        orders_final[slug] = (target, achieved)
        created.append(str(out))
        tot_atomic += len(atomics); tot_meta += len(meta); tot_theme += len(themes)
        prev_slug = slug
        print(f"{f} -> {slug}.md | target={target} ACHIEVED={achieved} | "
              f"atomics={len(atomics)} meta={len(meta)} bridged={bridged}")
    print(f"\nCreated {len(created)} | atomic_links={tot_atomic} "
          f"meta_links={tot_meta} theme_links={tot_theme} "
          f"TOTAL={tot_atomic+tot_meta+tot_theme}")
    print("highest order achieved:", max(a for _,a in orders_final.values()))
    return created

if __name__ == "__main__":
    main()
