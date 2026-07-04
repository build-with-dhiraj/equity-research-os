#!/usr/bin/env python3
"""Grow vault-gold.jsonl from 40 to >=100 WITHOUT Azure.

The L5 lesson is "pin claims, not copies": a gold Q's relevant_paths must be the
notes that actually carry the claim (the note + its real graph neighbours), so
retrieval is tested against the ACTUAL graph, not trivial self-retrieval. We keep
that discipline; we only swap the question PHRASING from an Azure paraphrase to a
deterministic transform of the note's own H1 claim sentence (which is a real
declarative sentence, e.g. "A strong partnership culture ... is crucial for
managing risk ..."). That yields a natural, note-answerable query offline.

- APPENDS to the original 40 (never regenerates them); source_notes disjoint.
- relevant_paths pinned = source note + resolved themes/source_note/related links
  (same enrichment gen_vault_gold uses), verified to exist on disk.
- stratified across CM/WB atomics + theme MOCs, deterministic seed.

Usage: grow_gold.py --vault <vault> --gold <existing 40q jsonl> --n-total 105 [--out <path>]
"""
from __future__ import annotations
import argparse, importlib.util, json, random, re, sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
# reuse gen_vault_gold's helpers (ponytail: they already exist)
spec = importlib.util.spec_from_file_location("gvg", SCRIPT_DIR / "gen_vault_gold.py")
GVG = importlib.util.module_from_spec(spec); spec.loader.exec_module(GVG)


def h1_claim(body: str) -> str:
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()
    # fallback: first non-blank, non-quote prose line
    for line in body.splitlines():
        s = line.strip()
        if s and not s.startswith(("#", ">", "-", "Source:", "*")):
            return s[:200]
    return ""


def claim_to_question(claim: str, mentor: str) -> str:
    """Deterministically turn a declarative claim sentence into a natural search
    question. Not a copy of the note title — a real query a user would type."""
    c = claim.strip().rstrip(".").strip()
    if not c:
        return ""
    # lower the first char unless it's an acronym/proper noun start we keep
    lead = c[0].lower() + c[1:] if not c[:3].isupper() else c
    who = "Munger and Buffett" if mentor in ("charlie-munger", "warren-buffett") else "the mentors"
    # Vary the frame by claim shape so the set isn't 60 identical stems.
    low = c.lower()
    if low.startswith(("avoid", "never", "don't", "do not", "beware", "resist")):
        return f"What do {who} warn against when they say {lead}?"
    if low.startswith(("focus", "seek", "prefer", "buy", "invest", "look", "prioritize", "insist", "hold")):
        return f"Why do {who} advise that investors should {lead}?"
    if " is " in low or " are " in low or low.startswith(("a ", "an ", "the ")):
        return f"What is the reasoning behind the idea that {lead}?"
    return f"According to {who}, how does it work that {lead}?"


def mentor_of(fm: dict | None, vp: str) -> str:
    m = (fm or {}).get("mentor")
    if isinstance(m, str) and m:
        return m
    if "charlie-munger" in vp:
        return "charlie-munger"
    if "warren-buffett" in vp:
        return "warren-buffett"
    return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", type=Path, required=True)
    ap.add_argument("--gold", type=Path, required=True, help="existing 40q jsonl (kept, appended to)")
    ap.add_argument("--n-total", type=int, default=105)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--seed", type=int, default=137)
    args = ap.parse_args()
    out = args.out or args.gold

    existing = [json.loads(l) for l in args.gold.read_text().splitlines() if l.strip()]
    used = {r["source_note"] for r in existing}
    need = args.n_total - len(existing)
    if need <= 0:
        print(f"already {len(existing)} >= {args.n_total}; nothing to do")
        return 0

    vault: Path = args.vault
    # Sample a generous pool disjoint from the existing source_notes, then keep the
    # first `need` that yield a usable claim + >=1 resolved neighbour.
    pool = GVG.stratified_sample(vault, args.n_total * 3, args.seed)
    rng = random.Random(args.seed)
    rng.shuffle(pool)

    added, seen_q = [], set()
    for note in pool:
        if len(added) >= need:
            break
        vp = GVG.vault_path_str(vault, note)
        if vp in used:
            continue
        text = note.read_text(encoding="utf-8")
        fm, body = GVG.split_frontmatter(text)
        claim = h1_claim(body)
        if len(claim) < 30:
            continue
        q = claim_to_question(claim, mentor_of(fm, vp))
        ql = q.lower()
        if not q or ql in seen_q:
            continue
        # pin relevant_paths: source + resolved real graph neighbours (existing on disk)
        relevant = [vp]
        for stem in GVG.wikilink_stems(fm, ("themes", "source_note", "related", "entities", "topics")):
            m = GVG.resolve_stem(vault, stem)
            if m is not None:
                rp = GVG.vault_path_str(vault, m)
                if rp not in relevant:
                    relevant.append(rp)
        if len(relevant) < 2:          # need a real graph target, not self-only
            continue
        seen_q.add(ql)
        used.add(vp)
        added.append({
            "question": q,
            "source_note": vp,
            "relevant_paths": relevant[:6],
            "title": (fm or {}).get("title") or note.stem,
        })

    all_rows = existing + added
    with out.open("w", encoding="utf-8") as f:
        for r in all_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    sizes = [len(r["relevant_paths"]) for r in added]
    print(f"kept {len(existing)} + added {len(added)} = {len(all_rows)} -> {out}")
    print(f"added relevant sizes min/max/avg: {min(sizes)}/{max(sizes)}/{sum(sizes)/len(sizes):.2f}")
    for r in added[:3]:
        print(f"  e.g. {r['question'][:80]}  ({len(r['relevant_paths'])} paths)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
