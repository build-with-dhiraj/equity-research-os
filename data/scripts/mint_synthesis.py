#!/usr/bin/env python3
"""Mint cross-source synthesis bridge notes from passing xsource queries.
Every [[slug]] (atomic + theme) is verified on disk before writing."""
import json, glob, os, re, sys, textwrap
from pathlib import Path
import yaml
sys.path.insert(0, "data/scripts")
from xsource_provenance import analyze, slug_path, read_fm

VAULT = Path("/Users/pw/invest/vault")
SYNTH = VAULT / "_synthesis"
SYNTH.mkdir(exist_ok=True)

VALID_THEMES = {p.stem for p in (VAULT / "_moc" / "themes").glob("*.md")}

# question file -> (kebab slug, hand-picked 2-3 spanning MOC themes)
PLAN = {
    "q02": ("moat-pricing-power-and-inflation-protection",
            ["moats", "quality-vs-price", "intrinsic-value"]),
    "q03": ("concentration-beats-diversification-for-the-knowledgeable-investor",
            ["circle-of-competence", "quality-vs-price", "margin-of-safety"]),
    "q04": ("circle-of-competence-cuts-risk-and-the-need-for-leverage",
            ["circle-of-competence", "margin-of-safety", "temperament-and-patience"]),
    "q05": ("owner-earnings-versus-reported-accounting-earnings",
            ["owner-earnings", "intrinsic-value", "capital-allocation"]),
    "q06": ("psychology-of-human-misjudgment-in-real-investing-mistakes",
            ["mental-models", "lollapalooza-effects", "temperament-and-patience"]),
    "q07": ("when-to-sell-versus-hold-through-a-steep-decline",
            ["temperament-and-patience", "intrinsic-value", "margin-of-safety"]),
    "q08": ("insurance-float-and-disciplined-capital-allocation-compounding",
            ["capital-allocation", "compounding", "owner-earnings"]),
    "q09": ("mr-market-volatility-as-opportunity-not-risk",
            ["temperament-and-patience", "margin-of-safety", "mental-models"]),
    "q10": ("inversion-thinking-backward-to-avoid-stupidity",
            ["inversion", "mental-models", "temperament-and-patience"]),
}

def atomic_source_type(a_slug):
    ap = slug_path(a_slug)
    if not ap:
        return None, None
    fm = yaml.safe_load(ap.read_text().split("---")[1])
    sn = (fm.get("source_note") or "").strip("[]")
    rp = slug_path(sn)
    if not rp:
        return sn, None
    return sn, read_fm(rp).get("source_type", "unknown")

def pick_connects(r, n_min=4, n_max=8):
    """Pick 4-8 cited atomics that span >=2 source types."""
    seen = []
    by_type = {}
    for (a_slug, sn_slug, st) in r["atomics"]:
        if not slug_path(a_slug):
            continue
        if a_slug in [x[0] for x in seen]:
            continue
        seen.append((a_slug, st))
        by_type.setdefault(st, []).append(a_slug)
    # ensure at least one from each available type first
    chosen = []
    for st, slugs in by_type.items():
        chosen.append(slugs[0])
    # then fill up to n_max with remaining in original order
    for a_slug, st in seen:
        if a_slug not in chosen and len(chosen) < n_max:
            chosen.append(a_slug)
    return chosen[:n_max]

def main():
    created = []
    total_links = 0
    for f, (slug, themes) in PLAN.items():
        jp = f"data/manifests/xsource/{f}.json"
        r = analyze(jp)
        themes = [t for t in themes if t in VALID_THEMES]  # hard filter
        assert all(slug_path(t) for t in themes), f"bad theme in {f}"
        # Authoritative provenance comes from the RETRIEVAL (the chat JSON),
        # not the atomic's static frontmatter: r['atomics'] = (atomic, source_note, type)
        prov = {}  # atomic_slug -> (source_note_slug, source_type)
        for (a_slug, sn_slug, st) in r["atomics"]:
            prov.setdefault(a_slug, (sn_slug, st))
        connects = pick_connects(r)
        for c in connects:
            assert slug_path(c), f"unresolved atomic {c} in {f}"
            assert slug_path(prov[c][0]), f"unresolved source_note {prov[c][0]} for {c}"
        bridged_types = sorted({prov[c][1] for c in connects})
        # full source-note provenance from the query (richer than just connects)
        sources_table = dict(r["source_notes"])  # source_note -> (type, year)
        answer = r["answer"].strip()

        fm = {"source_types_bridged": bridged_types}
        # build body
        lines = ["---"]
        lines.append(f'note_type: synthesis')
        lines.append(f'question: {json.dumps(r["question"])}')
        lines.append('themes:')
        for t in themes:
            lines.append(f'  - "[[{t}]]"')
        lines.append('connects:')
        for c in connects:
            lines.append(f'  - "[[{c}]]"')
        lines.append('source_types_bridged: [' +
                     ", ".join(fm["source_types_bridged"]) + ']')
        lines.append('status: draft')
        lines.append('created: 2026-06-10')
        lines.append("---\n")
        # Title
        lines.append(f"# {r['question']}\n")
        lines.append(answer + "\n")
        # Sources bridged
        lines.append("## Sources bridged\n")
        # order: letters, meetings, speeches, youtube
        order = {"letter":0,"meeting_transcript":1,"speech":2,"video_transcript":3,"youtube":4}
        for sn_slug,(st,yr) in sorted(sources_table.items(),
                                      key=lambda kv:(order.get(kv[1][0],9), kv[1][1])):
            if slug_path(sn_slug):  # only link source notes that resolve on disk
                lines.append(f"- `{st}` {yr} — [[{sn_slug}]]")
        lines.append("")
        # Connects
        lines.append("## Connects\n")
        for c in connects:
            sn, st = prov[c]
            lines.append(f"- [[{c}]] — from `{st}` source [[{sn}]]")
        lines.append("")
        out = SYNTH / f"{slug}.md"
        out.write_text("\n".join(lines), encoding="utf-8")
        created.append(str(out))
        total_links += len(connects) + len(themes)
        print(f"{f} -> {slug}.md | {len(connects)} connects, "
              f"{len(themes)} themes, bridged={fm['source_types_bridged']}")
    print(f"\nCreated {len(created)} notes; "
          f"{total_links} new wikilink edges (connects+themes).")
    return created

if __name__ == "__main__":
    main()
