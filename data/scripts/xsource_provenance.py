#!/usr/bin/env python3
"""Resolve a vault_chat JSON's cited atomics -> their source_note raw files,
tally distinct source_types and source notes, and emit a provenance breakdown."""
import json, sys, re, glob, os
from pathlib import Path

VAULT = Path("/Users/pw/invest/vault")

# Build slug -> filepath index once
_slug_index = {}
for p in VAULT.rglob("*.md"):
    _slug_index.setdefault(p.stem, p)

def read_fm(path):
    """Cheap frontmatter reader: returns dict of top-level scalar keys."""
    fm = {}
    try:
        txt = path.read_text(encoding="utf-8")
    except Exception:
        return fm
    if not txt.startswith("---"):
        return fm
    end = txt.find("\n---", 3)
    block = txt[3:end] if end > 0 else ""
    for line in block.splitlines():
        m = re.match(r"^([a-zA-Z_]+):\s*(.+?)\s*$", line)
        if m:
            fm[m.group(1)] = m.group(2).strip().strip("'\"")
    return fm

def slug_path(slug):
    slug = slug.strip().lstrip("[").rstrip("]").split("#")[0]
    return _slug_index.get(slug)

def analyze(jpath):
    d = json.load(open(jpath))
    src_types = {}          # type -> count of atomics
    source_notes = {}       # raw slug -> (type, year)
    atomics_resolved = []
    synthesis_hits = []      # cited slugs that ARE synthesis notes (2nd-order recall)
    for s in d.get("sources", []):
        atomic_slug = s.get("slug", "")
        if "#" in atomic_slug:   # skip non-atomic anchors like CLAUDE#^p-3
            continue
        # detect: is this cited note itself a vault/_synthesis/* note?
        ap0 = slug_path(atomic_slug)
        if ap0 and "_synthesis" in str(ap0):
            synthesis_hits.append(atomic_slug)
        sn = (s.get("source_note") or "").strip()
        sn_slug = sn.lstrip("[").rstrip("]").split("#")[0]
        if not sn_slug:
            # fall back to reading atomic's own frontmatter
            ap = slug_path(atomic_slug)
            if ap:
                sn_slug = (read_fm(ap).get("source_note","")
                           .lstrip("[").rstrip("]").split("#")[0])
        if not sn_slug:
            continue
        rp = slug_path(sn_slug)
        if not rp:
            continue
        fm = read_fm(rp)
        st = fm.get("source_type", "unknown")
        yr = (fm.get("published", "") or "")[:4]
        if not yr or yr == "YYYY":
            # try to extract a 19xx/20xx year from the slug (letters, lectures)
            ym = re.search(r"(19\d{2}|20\d{2})", sn_slug)
            yr = ym.group(1) if ym else (fm.get("created", "")[:4])
        src_types[st] = src_types.get(st, 0) + 1
        source_notes[sn_slug] = (st, yr)
        atomics_resolved.append((atomic_slug, sn_slug, st))
    n_types = len(src_types)
    n_notes = len(source_notes)
    passed = (n_types >= 2) and (n_notes >= 3)
    return {
        "question": d.get("question",""),
        "answer": d.get("answer",""),
        "src_types": src_types,
        "n_types": n_types,
        "n_notes": n_notes,
        "source_notes": source_notes,
        "atomics": atomics_resolved,
        "pass": passed,
        "synthesis_hits": sorted(set(synthesis_hits)),
    }

if __name__ == "__main__":
    for jp in sys.argv[1:]:
        r = analyze(jp)
        print(f"\n=== {os.path.basename(jp)} :: PASS={r['pass']} ===")
        print("Q:", r["question"])
        print("types:", r["src_types"], "| distinct notes:", r["n_notes"])
        for sn,(st,yr) in r["source_notes"].items():
            print(f"   - {sn}  [{st} {yr}]")

def summarize_all(paths):
    out = []
    for jp in sorted(paths):
        r = analyze(jp)
        out.append(r)
    return out
