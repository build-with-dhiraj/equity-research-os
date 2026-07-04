#!/usr/bin/env python3
"""
25_populate_moc_hubs.py — Lever 2: populate "Hub principles" in theme MOCs.

For each theme MOC in _moc/themes/*.md:
  1. Gather every atomic (mentors/*/atomic/*.md) whose frontmatter `themes`
     contains [[<theme>]].
  2. Ask Azure GPT-4.1 (via azure_llm.chat) to select the 5-10 most
     load-bearing, non-redundant, canonical atomics for that theme, returning
     for each: the slug and a <=8-word summary. (If the theme has <=10 atomics,
     all are passed and the model just orders/summarizes them.)
  3. Rewrite ONLY the "## Hub principles (the load-bearing atomics)" block
     (everything between that heading line and the next line starting with "## ")
     to a bullet list:  - [[<atomic-slug>]] — <=8-word summary
     Idempotent: re-running rewrites only this block; the rest of the MOC is
     left byte-for-byte unchanged outside that block.
  4. Source-pointer dangling-link fix (same pass): for every [[target]] in the
     "## Source pointers" block, if <target>.md does not exist but a mapped real
     raw note does (e.g. 1989-shareholder-letter -> berkshire-letter-1989),
     rewrite to the real slug; if no real note exists, un-wikilink it to plain
     text so it stops being a dangling link.

Run (LLM step) with system python after sourcing env:
    set -a && source <repo>/.env && set +a
    /usr/bin/python3 data/scripts/25_populate_moc_hubs.py [--dry-run] [--max N]

Uses azure_llm.py (Azure GPT-4.1). Falls back to a deterministic top-N-by-
title-heuristic ONLY if --no-llm is passed (for offline testing).
"""
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import argparse
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import azure_llm  # noqa: E402

VAULT = str(VAULT_DIR)
THEMES_DIR = os.path.join(VAULT, "_moc", "themes")
ATOMIC_GLOB = os.path.join(VAULT, "mentors", "*", "atomic", "*.md")

WL = re.compile(r"\[\[([^\]]+?)\]\]")
HUB_HEADING = "## Hub principles (the load-bearing atomics)"
SRC_HEADING = "## Source pointers"

# Known dangling Source-pointer remaps: pointer-slug -> real raw-note slug.
# Verified present: berkshire-letter-YYYY raw notes exist.
SRC_REMAP = {
    "1989-shareholder-letter": "berkshire-letter-1989",
    "1993-shareholder-letter": "berkshire-letter-1993",
    "1995-shareholder-letter": "berkshire-letter-1995",
    "1999-shareholder-letter": "berkshire-letter-1999",
}


def all_node_stems():
    stems = set()
    for dp, _dn, fns in os.walk(VAULT):
        for fn in fns:
            if fn.endswith(".md"):
                stems.add(fn[:-3])
    return stems


def parse_atomic(path):
    """Return (slug, h1_title, mentor) or None."""
    with open(path, "r", encoding="utf-8") as fh:
        txt = fh.read()
    slug = os.path.basename(path)[:-3]
    if not txt.startswith("---"):
        return None
    parts = txt.split("---", 2)
    if len(parts) < 3:
        return None
    fm, body = parts[1], parts[2]
    mentor = ""
    for line in fm.splitlines():
        s = line.strip()
        if s.startswith("mentor:"):
            mentor = s.split(":", 1)[1].strip()
    h1 = ""
    for line in body.splitlines():
        if line.startswith("# "):
            h1 = line[2:].strip()
            break
    return slug, h1, mentor, fm


def theme_atomics(theme, atomic_index):
    out = []
    for slug, h1, mentor, fm in atomic_index:
        themes_here = set()
        for line in fm.splitlines():
            st = line.strip()
            if st.startswith("themes:") or st.startswith("- \"[[") or st.startswith("- [["):
                for m in WL.finditer(line):
                    themes_here.add(m.group(1))
        if theme in themes_here:
            out.append((slug, h1, mentor))
    return out


def _robust_json_array(raw):
    """Parse a JSON array even if the model emitted trailing commas / stray text.
    Falls back to extracting the first [...] span and stripping trailing commas."""
    try:
        return json.loads(raw)
    except Exception:
        pass
    # extract the outermost array span
    start = raw.find("[")
    end = raw.rfind("]")
    if start != -1 and end != -1 and end > start:
        span = raw[start:end + 1]
    else:
        span = raw
    # remove trailing commas before } or ]
    span = re.sub(r",(\s*[}\]])", r"\1", span)
    try:
        return json.loads(span)
    except Exception:
        pass
    # last resort: regex-extract slug/summary pairs directly
    items = []
    for m in re.finditer(
        r'"slug"\s*:\s*"([^"]+)"\s*,\s*"summary"\s*:\s*"([^"]*)"', span
    ):
        items.append({"slug": m.group(1), "summary": m.group(2)})
    if items:
        return items
    # also handle summary-before-slug ordering
    for m in re.finditer(
        r'"summary"\s*:\s*"([^"]*)"\s*,\s*"slug"\s*:\s*"([^"]+)"', span
    ):
        items.append({"slug": m.group(2), "summary": m.group(1)})
    if items:
        return items
    raise ValueError("could not parse JSON array from model output")


def _clean_summary(text, max_words=8):
    """Trim to <=max_words and drop a trailing conjunction/comma so the summary
    reads as a complete phrase rather than a mid-sentence fragment."""
    summ = text.strip().rstrip(".").strip()
    words = summ.split()
    if len(words) > max_words:
        words = words[:max_words]
    # drop trailing dangling connector words / punctuation
    drop = {"the", "a", "an", "and", "or", "to", "of", "for", "in", "on",
            "with", "by", "that", "as", "must", "which", "their", "his", "its"}
    while words and (words[-1].rstrip(",").lower() in drop or words[-1].endswith(",")):
        words[-1] = words[-1].rstrip(",")
        if words[-1].lower() in drop:
            words.pop()
        else:
            break
    return " ".join(words).rstrip(",").strip()


def select_hubs_llm(theme, atomics, want_min=5, want_max=10):
    """Ask GPT-4.1 to pick load-bearing atomics. Returns list of (slug, summary)."""
    # Build a compact candidate list (cap to keep prompt reasonable).
    cand = atomics
    if len(cand) > 120:
        # pre-trim deterministically by title length proxy is risky; just send
        # first 120 by slug-sorted order; the model still picks canonical ones.
        cand = sorted(atomics)[:120]
    lines = []
    for slug, h1, mentor in cand:
        title = h1 if h1 else slug
        lines.append(f"- slug: {slug} | mentor: {mentor} | title: {title}")
    listing = "\n".join(lines)
    target_n = min(want_max, max(want_min, min(want_max, len(cand))))
    prompt = f"""You are curating the "Hub principles" of a Munger/Buffett value-investing
theme Map of Content. Theme: "{theme}".

From the candidate atomic notes below, select the {want_min}-{want_max} MOST
load-bearing, foundational, NON-REDUNDANT principles for this theme — the ones a
reader should anchor on first. Prefer canonical/foundational claims; avoid
near-duplicates that make the same point.

Return STRICT JSON only: an array of objects, each:
  {{"slug": "<exact slug from the list>", "summary": "<<=8 words, no trailing period>"}}

Rules:
- Use ONLY slugs that appear verbatim in the candidate list.
- summary must be <= 8 words, concrete, no quotes, no markdown.
- Pick {target_n} items if that many strong distinct ones exist; fewer only if the
  theme genuinely has fewer distinct foundational ideas.

Candidates ({len(cand)} total):
{listing}
"""
    raw = azure_llm.chat(
        [
            {"role": "system", "content": "You curate value-investing knowledge maps. Output strict JSON only."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.1,
        max_tokens=4000,
    )
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    data = _robust_json_array(raw)
    valid_slugs = {s for s, _h, _m in atomics}
    out = []
    seen = set()
    for item in data:
        slug = str(item.get("slug", "")).strip()
        summ = _clean_summary(str(item.get("summary", "")))
        if slug in valid_slugs and slug not in seen:
            out.append((slug, summ))
            seen.add(slug)
    return out


def select_hubs_fallback(theme, atomics, want_max=10):
    """Deterministic offline fallback: take up to want_max, summary = trimmed H1."""
    out = []
    for slug, h1, _mentor in sorted(atomics)[:want_max]:
        summ = _clean_summary(h1 or slug.replace("-", " "))
        out.append((slug, summ))
    return out


def rewrite_hub_block(text, bullets):
    """Replace the Hub principles block content. Returns (new_text, changed)."""
    lines = text.split("\n")
    # find hub heading
    h_idx = None
    for i, ln in enumerate(lines):
        if ln.strip() == HUB_HEADING:
            h_idx = i
            break
    if h_idx is None:
        return text, False, "no-hub-heading"
    # find next "## " heading after it
    end_idx = len(lines)
    for j in range(h_idx + 1, len(lines)):
        if lines[j].startswith("## "):
            end_idx = j
            break
    # build new block: heading, blank, intro line, blank, bullets, blank
    new_block = [
        HUB_HEADING,
        "",
        "The load-bearing atomics for this theme (curated; re-run `25_populate_moc_hubs.py` to refresh):",
        "",
    ]
    for slug, summ in bullets:
        if summ:
            new_block.append(f"- [[{slug}]] — {summ}")
        else:
            new_block.append(f"- [[{slug}]]")
    new_block.append("")
    new_lines = lines[:h_idx] + new_block + lines[end_idx:]
    new_text = "\n".join(new_lines)
    return new_text, (new_text != text), "ok"


def fix_source_pointers(text, node_stems):
    """Remap/un-wikilink dangling links in the Source pointers block.
    Returns (new_text, cleared_count)."""
    lines = text.split("\n")
    s_idx = None
    for i, ln in enumerate(lines):
        if ln.strip().startswith(SRC_HEADING):
            s_idx = i
            break
    if s_idx is None:
        return text, 0
    end_idx = len(lines)
    for j in range(s_idx + 1, len(lines)):
        if lines[j].startswith("## "):
            end_idx = j
            break
    cleared = 0

    def repl(m):
        nonlocal cleared
        raw_target = m.group(1)
        # strip alias/anchor for existence check
        base = raw_target.split("|", 1)[0].split("#", 1)[0].strip()
        if base in node_stems:
            return m.group(0)  # valid link, leave as-is
        # dangling: try remap
        if base in SRC_REMAP and SRC_REMAP[base] in node_stems:
            cleared += 1
            return f"[[{SRC_REMAP[base]}]]"
        # no real target -> un-wikilink to plain text (keep readable label)
        cleared += 1
        label = raw_target.split("|", 1)[-1] if "|" in raw_target else base
        return f"`{label}`"

    for k in range(s_idx, end_idx):
        lines[k] = WL.sub(repl, lines[k])
    return "\n".join(lines), cleared


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-llm", action="store_true", help="use deterministic fallback selection")
    ap.add_argument("--max", type=int, default=None, help="limit number of MOCs (debug)")
    ap.add_argument("--only", default=None, help="comma-separated theme slugs to process")
    args = ap.parse_args()

    node_stems = all_node_stems()
    atomic_paths = sorted(glob.glob(ATOMIC_GLOB))
    atomic_index = []
    for p in atomic_paths:
        rec = parse_atomic(p)
        if rec:
            atomic_index.append(rec)

    moc_paths = sorted(glob.glob(os.path.join(THEMES_DIR, "*.md")))
    only = set(args.only.split(",")) if args.only else None

    report = {}
    total_src_cleared = 0
    processed = 0
    for mp in moc_paths:
        theme = os.path.basename(mp)[:-3]
        if only and theme not in only:
            continue
        if args.max is not None and processed >= args.max:
            break
        processed += 1
        ats = theme_atomics(theme, atomic_index)
        n_atomics = len(ats)
        if n_atomics == 0:
            bullets = []
        elif args.no_llm:
            bullets = select_hubs_fallback(theme, ats)
        else:
            try:
                bullets = select_hubs_llm(theme, ats)
            except Exception as e:
                bullets = select_hubs_fallback(theme, ats)
                report.setdefault("_llm_errors", {})[theme] = str(e)[:200]

        with open(mp, "r", encoding="utf-8") as fh:
            text = fh.read()
        new_text, changed, status = rewrite_hub_block(text, bullets)
        new_text, src_cleared = fix_source_pointers(new_text, node_stems)
        total_src_cleared += src_cleared

        report[theme] = {
            "atomics_citing": n_atomics,
            "hub_principles_written": len(bullets),
            "hub_status": status,
            "src_pointers_cleared": src_cleared,
            "file_changed": (new_text != text),
        }

        if not args.dry_run and new_text != text:
            with open(mp, "w", encoding="utf-8") as fh:
                fh.write(new_text)

    report["_totals"] = {
        "mocs_processed": processed,
        "total_src_pointers_cleared": total_src_cleared,
        "dry_run": args.dry_run,
        "llm": (not args.no_llm),
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
