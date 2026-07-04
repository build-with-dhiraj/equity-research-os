#!/usr/bin/env python3
"""L5 dedup — step 4: vault-wide reference rewrite + canonical-weight backfill.

A. REWRITE INBOUND REFERENCES (binding safeguard 2):
   every wikilink anywhere in the live vault (related:, typed edges, themes,
   entity hubs, MOC/theme notes, _synthesis connects:, dossiers, positions
   cites_principles, bodies) pointing to a merged-away slug is re-pointed to
   its canonical slug (alias preserved, block-anchor dropped on retarget),
   then frontmatter lists are deduped by link target (self-links dropped) and
   exact-duplicate body bullet lines are collapsed. Only files that actually
   change are written.

B. GOLD-SET REMAP (binding safeguard 3): both gold files get merged paths
   re-pointed to the canonical path; relevant_paths deduped; every remap logged.

C. WEIGHTS BACKFILL: every live atomic without canonical_weight gets
   source_count + canonical_weight in frontmatter (textual insert before the
   closing ---; body byte-identical so the index hash / vectors are untouched).
   Formula identical to 52_l5_apply.py (letters/articles 3.0 > book/speech 2.5
   > meetings 2.0 > video/interview/podcast 1.5 > youtube/unknown 1.0; sum
   over unique sources).

D. DANGLING SCAN: zero wikilinks may point at merged-away slugs; total
   unresolved links must not exceed the pre-L5 baseline
   (data/state/l5_dangling_baseline.json).

Output: data/state/l5_rewrite_report.json
Usage: .venv/bin/python data/scripts/53_l5_links_weights.py [--apply]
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
from pathlib import Path

import yaml

VAULT = REPO_ROOT / "vault"
PLAN = REPO_ROOT / "data/state/l5_merge_plan.json"
BASELINE = REPO_ROOT / "data/state/l5_dangling_baseline.json"
OUT = REPO_ROOT / "data/state/l5_rewrite_report.json"
GOLD_FILES = [ROOT / "data/manifests/vault-gold.jsonl",
              ROOT / "data/manifests/vault-gold-scoped.jsonl"]

SOURCE_WEIGHTS = {
    "letter": 3.0, "article": 3.0, "essay": 3.0,
    "book": 2.5, "speech": 2.5,
    "meeting_transcript": 2.0, "meeting": 2.0,
    "video_transcript": 1.5, "interview": 1.5, "podcast": 1.5,
    "youtube": 1.0,
}
WIKI = re.compile(r"\[\[([^\]\|#]+)(#[^\]\|]*)?(\|[^\]]*)?\]\]")


def split_frontmatter_text(text: str):
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return None, text
    return text[4:end], text[end + 5:]


def link_slug(v: str) -> str:
    s = str(v).strip().strip("'\"")
    m = WIKI.search(s)
    if m:
        return m.group(1).strip()
    return s.replace("[[", "").replace("]]", "").split("#")[0].split("|")[0].strip()


def live_files():
    for p in sorted(VAULT.rglob("*.md")):
        if ".obsidian" in p.parts or "_archive" in p.parts:
            continue
        yield p


def rewrite_links_in_text(text: str, mapping: dict[str, str]) -> tuple[str, int]:
    n = 0

    def sub(m: re.Match) -> str:
        nonlocal n
        tgt = m.group(1).strip()
        if tgt not in mapping:
            return m.group(0)
        n += 1
        alias = m.group(3) or ""
        # anchor dropped on retarget (merged-away anchors don't exist on canonical)
        return f"[[{mapping[tgt]}{alias}]]"

    return WIKI.sub(sub, text), n


def dedupe_fm_lists(fm_text: str, self_stem: str) -> tuple[str, bool]:
    """Parse fm; dedupe list values by link target; drop self-links; re-dump
    only if changed."""
    try:
        fm = yaml.safe_load(fm_text) or {}
    except yaml.YAMLError:
        return fm_text, False
    if not isinstance(fm, dict):
        return fm_text, False
    changed = False
    for k, v in list(fm.items()):
        if not isinstance(v, list):
            continue
        seen: list[str] = []
        out = []
        for item in v:
            s = str(item).strip()
            key = link_slug(s) if "[[" in s else s
            if key == self_stem and "[[" in s:
                changed = True
                continue
            if key in seen:
                changed = True
                continue
            seen.append(key)
            out.append(item)
        if changed and out != v:
            fm[k] = out
    if not changed:
        return fm_text, False
    return yaml.safe_dump(fm, default_flow_style=False, allow_unicode=True,
                          sort_keys=False, width=1000), True


def dedupe_bullet_lines(body: str) -> tuple[str, int]:
    seen: set[str] = set()
    out = []
    dropped = 0
    for line in body.splitlines():
        ls = line.strip()
        if ls.startswith("- ") and "[[" in ls:
            if ls in seen:
                dropped += 1
                continue
            seen.add(ls)
        out.append(line)
    res = "\n".join(out)
    if body.endswith("\n") and not res.endswith("\n"):
        res += "\n"
    return res, dropped


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    plan = json.loads(PLAN.read_text())
    mapping: dict[str, str] = {}
    canon_path: dict[str, str] = {}
    for rec in plan["applied"]:
        for s in rec["merged_away"]:
            mapping[s] = rec["canonical"]
            canon_path[s] = rec["canonical_path"]
    print(f"merged slugs to re-point: {len(mapping)}")

    # ---- A. vault-wide rewrite
    files_changed = 0
    links_rewritten = 0
    fm_dedups = 0
    bullets_dropped = 0
    for p in live_files():
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        new_text, n = rewrite_links_in_text(text, mapping)
        if n == 0:
            continue
        links_rewritten += n
        fm_text, body = split_frontmatter_text(new_text)
        if fm_text is not None:
            fm_new, fm_changed = dedupe_fm_lists(fm_text, p.stem)
            body_new, dropped = dedupe_bullet_lines(body)
            if fm_changed:
                fm_dedups += 1
            bullets_dropped += dropped
            new_text = "---\n" + fm_new + ("---\n" if fm_new.endswith("\n")
                                           else "\n---\n") + body_new
        else:
            new_text, dropped = dedupe_bullet_lines(new_text)
            bullets_dropped += dropped
        if new_text != text:
            files_changed += 1
            if args.apply:
                p.write_text(new_text, encoding="utf-8")

    # ---- B. gold remap
    gold_remaps = []
    for gf in GOLD_FILES:
        lines = gf.read_text(encoding="utf-8").splitlines()
        new_lines = []
        changed = False
        for line in lines:
            if not line.strip():
                continue
            rec = json.loads(line)
            r_changed = False
            for field in ("source_note",):
                v = rec.get(field, "")
                stem = Path(v).stem
                if stem in mapping:
                    rec[field] = canon_path[stem]
                    gold_remaps.append({"file": gf.name, "field": field,
                                        "from": v, "to": rec[field],
                                        "question": rec.get("question", "")[:60]})
                    r_changed = True
            rp = rec.get("relevant_paths") or []
            new_rp = []
            for v in rp:
                stem = Path(v).stem
                if stem in mapping:
                    nv = canon_path[stem]
                    gold_remaps.append({"file": gf.name, "field": "relevant_paths",
                                        "from": v, "to": nv,
                                        "question": rec.get("question", "")[:60]})
                    v = nv
                    r_changed = True
                if v not in new_rp:
                    new_rp.append(v)
            if len(new_rp) != len(rp):
                r_changed = True
            rec["relevant_paths"] = new_rp
            changed = changed or r_changed
            new_lines.append(json.dumps(rec, ensure_ascii=False))
        if changed and args.apply:
            gf.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    # ---- C. weights backfill on all live atomics
    st_map: dict[str, str] = {}
    for p in VAULT.glob("mentors/*/raw/*.md"):
        try:
            fm_text, _ = split_frontmatter_text(p.read_text(encoding="utf-8"))
            fm = yaml.safe_load(fm_text) if fm_text else {}
            st_map[p.stem] = str((fm or {}).get("source_type", "")).strip()
        except Exception:  # noqa: BLE001
            continue
    backfilled = 0
    for p in VAULT.glob("mentors/*/atomic/*.md"):
        text = p.read_text(encoding="utf-8")
        fm_text, _ = split_frontmatter_text(text)
        if fm_text is None or "canonical_weight:" in fm_text:
            continue
        try:
            fm = yaml.safe_load(fm_text) or {}
        except yaml.YAMLError:
            continue
        srcs = fm.get("source_notes") or fm.get("source_note") or []
        srcs = srcs if isinstance(srcs, list) else [srcs]
        slugs = list(dict.fromkeys(link_slug(str(s)) for s in srcs if str(s).strip()))
        weight = round(sum(SOURCE_WEIGHTS.get(st_map.get(s, ""), 1.0)
                           for s in slugs), 2) if slugs else 1.0
        count = max(len(slugs), 1)
        end = text.find("\n---\n", 4)
        ins = f"\nsource_count: {count}\ncanonical_weight: {weight}"
        new_text = text[:end] + ins + text[end:]
        backfilled += 1
        if args.apply:
            p.write_text(new_text, encoding="utf-8")

    # ---- D. dangling scan
    stems = {p.stem for p in live_files()}
    merged_hits: dict[str, int] = {}
    unresolved = 0
    total_links = 0
    for p in live_files():
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for m in WIKI.finditer(text):
            total_links += 1
            t = m.group(1).strip()
            if t in mapping:
                merged_hits[t] = merged_hits.get(t, 0) + 1
            if t not in stems:
                unresolved += 1
    baseline = json.loads(BASELINE.read_text()) if BASELINE.exists() else {}

    report = {
        "mode": "apply" if args.apply else "dry-run",
        "merged_slugs": len(mapping),
        "files_changed": files_changed,
        "links_rewritten": links_rewritten,
        "fm_list_dedup_files": fm_dedups,
        "duplicate_bullets_dropped": bullets_dropped,
        "gold_remaps": gold_remaps,
        "atomics_weight_backfilled": backfilled,
        "dangling": {
            "links_to_merged_slugs": sum(merged_hits.values()),
            "merged_slug_hits": merged_hits,
            "total_wikilinks": total_links,
            "unresolved_links": unresolved,
            "baseline_unresolved_links": baseline.get("n_unresolved_links"),
        },
    }
    OUT.write_text(json.dumps(report, indent=1))
    print(json.dumps({**report, "gold_remaps": len(gold_remaps)}, indent=1))
    print(f"report -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
