#!/usr/bin/env python3
"""Compute synthesis-chain DEPTH (order) for every _synthesis note.
order(atomic)=1; order(synthesis)=1+max(order(c) for c in connects).
A synthesis whose connects are all atomics => order 2.
One that connects another synthesis (meta-bridge) => order 3. Etc."""
import re, sys
from pathlib import Path
import yaml
sys.path.insert(0, "data/scripts")
from xsource_provenance import slug_path

VAULT = Path("/Users/pw/invest/vault")
SYNTH = VAULT / "_synthesis"

def is_synth(slug):
    p = slug_path(slug)
    return bool(p) and "_synthesis" in str(p)

def connects_of(slug):
    p = slug_path(slug)
    if not p:
        return []
    try:
        fm = yaml.safe_load(p.read_text().split("---")[1]) or {}
    except Exception:
        return []
    out = []
    for c in fm.get("connects", []):
        m = re.search(r"\[\[([^\]|#]+)\]\]", str(c))
        if m:
            out.append(m.group(1).strip())
    return out

_cache = {}
def order_of(slug, stack=None):
    """Order of a note. Atomic/raw/theme = 1. Synthesis = 1+max child order."""
    if not is_synth(slug):
        return 1
    if slug in _cache:
        return _cache[slug]
    stack = stack or set()
    if slug in stack:           # cycle guard
        return 2
    stack = stack | {slug}
    children = connects_of(slug)
    if not children:
        _cache[slug] = 2
        return 2
    o = 1 + max(order_of(c, stack) for c in children)
    _cache[slug] = o
    return o

def synth_order_table():
    rows = {}
    for p in sorted(SYNTH.glob("*.md")):
        rows[p.stem] = order_of(p.stem)
    return rows

if __name__ == "__main__":
    for slug, o in sorted(synth_order_table().items(), key=lambda x: -x[1]):
        print(f"order {o:2}  {slug}")
