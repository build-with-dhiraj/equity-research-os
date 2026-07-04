#!/usr/bin/env python3
"""L5 dedup — step 3: apply confirmed merges (NO LLM calls).

Reads the confirm ledger (data/state/l5_dedup_progress.json) + cluster metadata
(data/state/l5_clusters.json) and for every confirmed merge-group:

  1. PIN check: an atomic whose slug collides with the stem of ANY non-atomic
     vault note (theme MOC, entity hub, raw, ...) may be canonical but is NEVER
     merged away (rewriting its inbound links would retarget links that belong
     to the colliding note, e.g. [[circle-of-competence]] -> theme MOC).
  2. Canonical = pinned member if any, else most inbound links
     (tie: longer body, then slug).
  3. Canonical note rewritten: LLM canonical claim as H1; up to MAX_QUOTES
     distinct verbatim member quotes each with its Source line (no fabricated
     text — quotes are copied verbatim from members); frontmatter gains
     source_notes (all provenances), source_count, canonical_weight,
     merged_from, merged_slugs, l5_merged_at; themes/related/typed-edges/
     entities/applies_to_* are unioned (group-internal + self links dropped).
  4. Members MOVE to vault/_archive/merged-atomics/<mentor>/<slug>.md with
     `merged_into`/`archived_at` added to frontmatter (body byte-identical).

canonical_weight formula (documented, binding for L5):
  per-source weights by raw note source_type —
    letter/article/essay 3.0 > book/speech 2.5 > meeting(_transcript) 2.0 >
    video_transcript/interview/podcast 1.5 > youtube/unknown 1.0
  canonical_weight = sum over UNIQUE sources. A claim in a Berkshire letter +
  5 meetings = 13.0 >> one offhand youtube remark = 1.0.

Output: data/state/l5_merge_plan.json (applied merges, weights, skips).
Dry-run by default; --apply to write.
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
import shutil
import sys
from pathlib import Path

import yaml

VAULT = REPO_ROOT / "vault"
ARCHIVE = VAULT / "_archive/merged-atomics"
CLUSTERS = REPO_ROOT / "data/state/l5_clusters.json"
LEDGER = REPO_ROOT / "data/state/l5_dedup_progress.json"
PLAN = REPO_ROOT / "data/state/l5_merge_plan.json"
TODAY = "2026-06-12"
MAX_QUOTES = 4
MAX_THEMES = 5
MAX_RELATED = 8

TYPED_EDGE_KEYS = ("supports", "refines", "tension_with", "example_of",
                   "generalizes", "prerequisite_of")
SOURCE_WEIGHTS = {
    "letter": 3.0, "article": 3.0, "essay": 3.0,
    "book": 2.5, "speech": 2.5,
    "meeting_transcript": 2.0, "meeting": 2.0,
    "video_transcript": 1.5, "interview": 1.5, "podcast": 1.5,
    "youtube": 1.0,
}
WIKI = re.compile(r"\[\[([^\]\|#]+)(?:#[^\]\|]*)?(?:\|[^\]]*)?\]\]")


def split_frontmatter(text: str):
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return None, text
    try:
        fm = yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError:
        return None, text
    if not isinstance(fm, dict):
        return None, text
    return fm, text[end + 5:]


def link_slug(v: str) -> str:
    s = str(v).strip().strip("'\"")
    m = WIKI.search(s)
    if m:
        return m.group(1).strip()
    return s.replace("[[", "").replace("]]", "").split("#")[0].split("|")[0].strip()


def as_raw_list(v) -> list[str]:
    if v is None:
        return []
    items = v if isinstance(v, (list, tuple)) else [v]
    return [str(x).strip() for x in items if str(x).strip()]


def source_type_map() -> dict[str, str]:
    out = {}
    for p in VAULT.glob("mentors/*/raw/*.md"):
        try:
            fm, _ = split_frontmatter(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if fm:
            out[p.stem] = str(fm.get("source_type", "")).strip()
    return out


def weight_for(source_slugs: list[str], st_map: dict[str, str]) -> float:
    return round(sum(SOURCE_WEIGHTS.get(st_map.get(s, ""), 1.0)
                     for s in dict.fromkeys(source_slugs)), 2)


def extract_quotes(body: str) -> list[str]:
    """Return blockquote blocks (consecutive '> ' lines joined)."""
    quotes, cur = [], []
    for line in body.splitlines():
        if line.strip().startswith(">"):
            cur.append(line.strip().lstrip(">").strip())
        else:
            if cur:
                quotes.append(" ".join(cur).strip())
                cur = []
    if cur:
        quotes.append(" ".join(cur).strip())
    return [q for q in quotes if q]


def norm_quote(q: str) -> str:
    return re.sub(r"\W+", "", q.lower())[:400]


def fm_dump(fm: dict) -> str:
    return yaml.safe_dump(fm, default_flow_style=False, allow_unicode=True,
                          sort_keys=False, width=1000)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    clusters = json.loads(CLUSTERS.read_text())
    led = json.loads(LEDGER.read_text())
    # Slugs are NOT globally unique (both mentors can hold the same slug), but
    # they ARE unique within one cluster (same-mentor folders). Scope the
    # metadata lookup by cluster_id to avoid cross-mentor metadata collisions.
    meta_by_cluster: dict[int, dict[str, dict]] = {}
    for c in clusters["clusters"]:
        meta_by_cluster[c["id"]] = {m["slug"]: m for m in c["members"]}

    # Pinned = atomic slug collides with the stem of ANY OTHER live vault note
    # (theme MOC, entity hub, raw, or the other mentor's same-named atomic).
    # Wikilinks resolve by stem, so merging such a note away would make the
    # vault-wide rewrite retarget links that belong to the colliding note.
    # Pinned notes may be canonical but are never merged away — which also
    # guarantees every merged-away slug is globally unique among live notes.
    stem_counts: dict[str, int] = {}
    for p in VAULT.rglob("*.md"):
        if ".obsidian" in p.parts or "_archive" in p.parts:
            continue
        stem_counts[p.stem] = stem_counts.get(p.stem, 0) + 1

    st_map = source_type_map()
    applied, skipped = [], []
    n_groups = 0

    for uid, unit in sorted(led["units"].items()):
        if unit.get("status") != "confirmed":
            continue
        for g in unit.get("groups", []):
            n_groups += 1
            meta_by_slug = meta_by_cluster.get(unit.get("cluster_id"), {})
            slugs = [s for s in g["members"] if s in meta_by_slug]
            metas = [meta_by_slug[s] for s in slugs]
            # existence check
            metas = [m for m in metas if (ROOT / m["path"]).exists()]
            if len(metas) < 2:
                skipped.append({"unit": uid, "members": g["members"],
                                "reason": "fewer-than-2-on-disk"})
                continue
            mentors = {m["mentor"] for m in metas}
            if len(mentors) != 1:
                skipped.append({"unit": uid, "members": g["members"],
                                "reason": "cross-mentor"})
                continue
            pinned = [m for m in metas if stem_counts.get(m["slug"], 1) >= 2]
            if len(pinned) > 1:
                # keep highest-inbound pinned as canonical; other pinned stay live
                pinned.sort(key=lambda m: -m["inbound"])
                keep_out = {m["slug"] for m in pinned[1:]}
                metas = [m for m in metas if m["slug"] not in keep_out]
                if len(metas) < 2:
                    skipped.append({"unit": uid, "members": g["members"],
                                    "reason": "pin-conflict"})
                    continue
                pinned = pinned[:1]
            if pinned:
                canonical = pinned[0]
            else:
                canonical = sorted(
                    metas, key=lambda m: (-m["inbound"],
                                          -len(m.get("claim", "")),
                                          m["slug"]))[0]
            others = [m for m in metas if m["slug"] != canonical["slug"]]
            if not others:
                skipped.append({"unit": uid, "members": g["members"],
                                "reason": "no-mergeable-members"})
                continue

            # ---- parse all member files
            parsed = []
            for m in [canonical] + others:
                fp = ROOT / m["path"]
                text = fp.read_text(encoding="utf-8")
                fm, body = split_frontmatter(text)
                parsed.append({"meta": m, "path": fp, "fm": fm or {},
                               "body": body, "text": text})
            can = parsed[0]

            # ---- provenance union
            source_notes_raw: list[str] = []
            for p_ in parsed:
                for s in as_raw_list(p_["fm"].get("source_notes")) or \
                         as_raw_list(p_["fm"].get("source_note")):
                    if s not in source_notes_raw:
                        source_notes_raw.append(s)
            source_slugs = list(dict.fromkeys(
                link_slug(s) for s in source_notes_raw))
            group_slugs = {p_["meta"]["slug"] for p_ in parsed}

            def union_links(key: str, drop: set[str], cap: int | None = None):
                out = []
                for p_ in parsed:
                    for v in as_raw_list(p_["fm"].get(key)):
                        sl = link_slug(v)
                        if sl in drop or sl == canonical["slug"]:
                            continue
                        if sl not in [link_slug(x) for x in out]:
                            out.append(f"[[{sl}]]")
                return out[:cap] if cap else out

            new_fm = dict(can["fm"])  # canonical's keys preserved
            new_fm["themes"] = union_links("themes", set(), MAX_THEMES) or \
                as_raw_list(can["fm"].get("themes"))
            new_fm["related"] = union_links("related", group_slugs, MAX_RELATED)
            for k in TYPED_EDGE_KEYS:
                u = union_links(k, group_slugs)
                if u:
                    new_fm[k] = u
                elif k in new_fm:
                    del new_fm[k]
            for k in ("applies_to_model", "applies_to_filter", "entities"):
                vals = []
                for p_ in parsed:
                    for v in as_raw_list(p_["fm"].get(k)):
                        vv = link_slug(v)
                        if vv and vv not in vals:
                            vals.append(vv)
                if vals:
                    if k == "entities":
                        new_fm[k] = [f"[[{v}]]" for v in vals]
                    else:
                        new_fm[k] = vals
            new_fm["source_notes"] = source_notes_raw
            new_fm["source_count"] = len(source_slugs)
            new_fm["canonical_weight"] = weight_for(source_slugs, st_map)
            new_fm["merged_from"] = len(parsed)
            new_fm["merged_slugs"] = [p_["meta"]["slug"] for p_ in parsed[1:]]
            new_fm["l5_merged_at"] = TODAY

            # ---- body: canonical claim + distinct verbatim quotes w/ sources
            claim = (g.get("canonical_claim") or "").strip() or \
                can["meta"]["claim"]
            seen_q: set[str] = set()
            quote_blocks: list[str] = []
            for p_ in parsed:
                qsrc = (as_raw_list(p_["fm"].get("source_note")) or [""])[0]
                for q in extract_quotes(p_["body"]):
                    nq = norm_quote(q)
                    if nq in seen_q:
                        continue
                    seen_q.add(nq)
                    src_slug_full = link_slug(qsrc) if qsrc else ""
                    anchor = ""
                    mm = re.search(r"#(\^[^\]\|]+)", qsrc)
                    if mm:
                        anchor = "#" + mm.group(1)
                    src = f"[[{src_slug_full}{anchor}]]" if src_slug_full else ""
                    block = f"> {q}\n" + (f"\nSource: {src}\n" if src else "")
                    quote_blocks.append(block)
                    if len(quote_blocks) >= MAX_QUOTES:
                        break
                if len(quote_blocks) >= MAX_QUOTES:
                    break
            body = f"# {claim}\n\n" + "\n".join(quote_blocks)
            if len(source_slugs) > 1:
                body += "\nAlso distilled in: " + ", ".join(
                    f"[[{s}]]" for s in source_slugs[1:]) + "\n"
            new_text = "---\n" + fm_dump(new_fm) + "---\n\n" + body

            rec = {
                "unit": uid,
                "canonical": canonical["slug"],
                "canonical_path": can["meta"]["path"],
                "canonical_claim": claim,
                "merged_away": [p_["meta"]["slug"] for p_ in parsed[1:]],
                "merged_paths": [p_["meta"]["path"] for p_ in parsed[1:]],
                "source_count": new_fm["source_count"],
                "canonical_weight": new_fm["canonical_weight"],
                "pinned_canonical": bool(pinned),
            }

            if args.apply:
                can["path"].write_text(new_text, encoding="utf-8")
                for p_ in parsed[1:]:
                    mentor = p_["meta"]["mentor"]
                    dest_dir = ARCHIVE / mentor
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    # textual frontmatter insert keeps body byte-identical
                    t = p_["text"]
                    if t.startswith("---\n"):
                        end = t.find("\n---\n", 4)
                        ins = (f"\nmerged_into: \"[[{canonical['slug']}]]\""
                               f"\narchived_at: {TODAY}")
                        t = t[:end] + ins + t[end:]
                    else:
                        t = (f"---\nmerged_into: \"[[{canonical['slug']}]]\""
                             f"\narchived_at: {TODAY}\n---\n\n") + t
                    (dest_dir / p_["path"].name).write_text(t, encoding="utf-8")
                    p_["path"].unlink()
            applied.append(rec)

    plan = {
        "applied": applied, "skipped": skipped,
        "n_groups_confirmed": n_groups,
        "n_groups_applied": len(applied),
        "n_notes_merged_away": sum(len(r["merged_away"]) for r in applied),
        "mode": "apply" if args.apply else "dry-run",
    }
    PLAN.write_text(json.dumps(plan, indent=1))
    print(json.dumps({k: v for k, v in plan.items() if k not in
                      ("applied", "skipped")}, indent=1))
    print(f"skipped: {len(skipped)}; plan -> {PLAN}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
