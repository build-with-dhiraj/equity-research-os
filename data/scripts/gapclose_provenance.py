#!/usr/bin/env python3
"""Gap-close provenance: for each gap query's retrieved citations, tally the
distinct source_types reached. Unlike xsource_provenance, this ALSO honors a
retrieved synthesis note's `source_types_bridged` AND resolves the DJCO
meeting_transcript notes it links to in-body, so a synthesis bridge counts as
the cross-source evidence it is. PASS = >=2 distinct source_types reached."""
import json
import re
import sys
from pathlib import Path

VAULT = Path("/Users/pw/invest/vault")
_idx = {}
for p in VAULT.rglob("*.md"):
    _idx.setdefault(p.stem, p)


def read_fm(path):
    fm = {}
    try:
        txt = path.read_text(encoding="utf-8")
    except Exception:
        return fm, ""
    if not txt.startswith("---"):
        return fm, txt
    end = txt.find("\n---", 3)
    block = txt[3:end] if end > 0 else ""
    body = txt[end + 4:] if end > 0 else txt
    for line in block.splitlines():
        m = re.match(r"^([a-zA-Z_]+):\s*(.+?)\s*$", line)
        if m:
            fm[m.group(1)] = m.group(2).strip().strip("'\"")
    return fm, body


def spath(slug):
    slug = slug.strip().lstrip("[").rstrip("]").split("#")[0]
    return _idx.get(slug)


def analyze(jpath):
    d = json.load(open(jpath))
    types = {}                 # source_type -> count of distinct reaching notes
    reached_notes = {}         # raw slug -> (type, year)
    djco_notes = set()         # specific djco-meeting-* notes reached
    bridge_used = []
    for s in d.get("sources", []):
        slug = s.get("slug", "")
        if "#" in slug:
            continue
        p = spath(slug)
        if not p:
            continue
        fm, body = read_fm(p)
        nt = fm.get("note_type")

        if nt == "synthesis":
            # Count its bridged types, and resolve the DJCO meeting notes it cites.
            bridged = re.search(r"source_types_bridged:\s*\[([^\]]*)\]", p.read_text())
            btypes = [t.strip() for t in bridged.group(1).split(",")] if bridged else []
            bridge_used.append((slug, btypes))
            for djco in set(re.findall(r"\[\[(djco-meeting-\d{4})", body)):
                djco_notes.add(djco)
                rp = spath(djco)
                if rp:
                    rfm, _ = read_fm(rp)
                    st = rfm.get("source_type", "?")
                    yr = (rfm.get("published", "") or rfm.get("year", ""))[:4]
                    types[st] = types.get(st, 0) + 1
                    reached_notes[djco] = (st, yr)
            # Also resolve other in-body cited atomics' source notes (youtube etc.)
            for at in set(re.findall(r"\[\[([a-z0-9-]+)\]\]", body)):
                ap = spath(at)
                if not ap:
                    continue
                afm, _ = read_fm(ap)
                if afm.get("note_type") != "atomic":
                    continue
                sn = afm.get("source_note", "").lstrip("[").rstrip("]").split("#")[0]
                rp = spath(sn)
                if not rp:
                    continue
                rfm, _ = read_fm(rp)
                st = rfm.get("source_type", "?")
                if sn not in reached_notes:
                    types[st] = types.get(st, 0) + 1
                    reached_notes[sn] = (st, (rfm.get("published", "") or "")[:4])
            continue

        # atomic -> follow source_note
        sn = (s.get("source_note") or "").strip()
        sn = sn.lstrip("[").rstrip("]").split("#")[0]
        if not sn and nt == "atomic":
            sn = fm.get("source_note", "").lstrip("[").rstrip("]").split("#")[0]
        if not sn:
            continue
        rp = spath(sn)
        if not rp:
            continue
        rfm, _ = read_fm(rp)
        st = rfm.get("source_type", "?")
        yr = (rfm.get("published", "") or "")[:4]
        if sn.startswith("djco-meeting-"):
            djco_notes.add(sn)
        if sn not in reached_notes:
            types[st] = types.get(st, 0) + 1
            reached_notes[sn] = (st, yr)

    n_types = len(types)
    return {
        "question": d.get("question", ""),
        "types": types,
        "n_types": n_types,
        "djco_notes": sorted(djco_notes),
        "bridge_used": bridge_used,
        "reached_notes": reached_notes,
        "pass": n_types >= 2 and len(djco_notes) >= 1,
    }


if __name__ == "__main__":
    for jp in sys.argv[1:]:
        r = analyze(jp)
        mark = "PASS" if r["pass"] else "FAIL"
        print(f"\n=== {Path(jp).name} :: {mark} ===")
        print("Q:", r["question"])
        print("source_types reached:", r["types"], "| distinct types:", r["n_types"])
        print("DJCO meeting_transcript notes cited:", r["djco_notes"] or "NONE")
        for b, bt in r["bridge_used"]:
            print(f"  bridge: {b}  bridged={bt}")
