#!/usr/bin/env python3
"""Density lever: add `related: ["[[neighbor]]", ...]` to atomic-note frontmatter.

For each atomic note we use the SAME LanceDB vectors built by 26_build_lancedb_index.py.
Neighbors are scored by exact cosine similarity (vectors normalized then dot-product), NOT by
LanceDB's opaque _distance, so the quality threshold is honest and reproducible.

Filters per atomic:
  - exclude self
  - exclude its own source_note target (already linked in frontmatter -> not a "new" edge)
  - keep only neighbors that are themselves atomic notes (related = peer atomics)
  - keep only neighbors with cosine >= THRESHOLD
  - cap at K survivors

Quality cap: if fewer than K neighbors clear the threshold, we write fewer (or none). We do NOT
lower the bar to manufacture edges. STOP-EARLY is a feature, not a failure.

SAFETY (frontmatter-only, body bytes preserved):
  - We parse the file as: raw bytes = b"---\n" + fm_block + b"\n---\n" + body_bytes
  - We rewrite ONLY the fm_block (adding/merging `related:`), re-emit "---\n{fm}---\n" + body.
  - We assert the post-write body bytes are byte-identical to the pre-write body bytes
    (sha256). If they would differ, we ABORT that file and leave it untouched.

Idempotent: if `related` already present we MERGE-dedupe (never duplicate, never shrink an
existing curated set below what we'd add). Re-running with the same index is a no-op.

Run AFTER the index is built:
  .venv/bin/python data/scripts/27_add_related_links.py \
    --vault <repo>/vault --db <repo>/vault/.lancedb \
    --k 5 --threshold 0.6 [--apply]
Without --apply it's a DRY RUN (reports counts, writes nothing).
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
import hashlib
import re
import sys
from pathlib import Path

import yaml


def split_raw(text: str) -> tuple[str | None, str]:
    """Return (frontmatter_block_text, body) where body is everything after '\n---\n'.

    frontmatter_block_text is the YAML between the fences (no fences). body is verbatim.
    """
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return None, text
    fm_block = text[4:end]
    body = text[end + 5:]
    return fm_block, body


def vault_path_str(vault: Path, note: Path) -> str:
    return f"{vault.name}/{note.relative_to(vault)}"


def slug_of(vp: str) -> str:
    return Path(vp).stem


def emit_frontmatter(fm: dict) -> str:
    """Stable YAML for the fm block (between fences)."""
    return yaml.safe_dump(fm, allow_unicode=True, sort_keys=False, default_flow_style=False)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", type=Path, required=True)
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--threshold", type=float, default=0.6)
    ap.add_argument("--apply", action="store_true", help="write changes (default: dry run)")
    args = ap.parse_args()

    vault: Path = args.vault
    import lancedb
    import numpy as np

    db = lancedb.connect(str(args.db))
    rows = db.open_table("items").to_arrow().to_pylist()

    # Build atomic-only vector matrix.
    vp_list: list[str] = []
    vecs: list[list[float]] = []
    for r in rows:
        vp = r["vault_path"]
        if "/atomic/" in vp:
            vp_list.append(vp)
            vecs.append(r["vector"])
    mat = np.asarray(vecs, dtype=np.float32)
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    matn = mat / norms  # row-normalized
    idx_of = {vp: i for i, vp in enumerate(vp_list)}
    slug_to_vp = {slug_of(vp): vp for vp in vp_list}

    # Map each atomic vault_path -> its on-disk Path and source_note slug.
    abs_of: dict[str, Path] = {}
    src_slug_of: dict[str, str | None] = {}
    for vp in vp_list:
        rel = vp.split("/", 1)[1]  # drop "vault/"
        p = vault / rel
        abs_of[vp] = p
        fm_block, _ = split_raw(p.read_text(encoding="utf-8"))
        src = None
        if fm_block is not None:
            try:
                fm = yaml.safe_load(fm_block) or {}
            except yaml.YAMLError:
                fm = {}
            sn = fm.get("source_note")
            if isinstance(sn, str):
                m = re.findall(r"\[\[([^\]]+)\]\]", sn)
                if m:
                    src = m[0].split("|")[0].strip()
        src_slug_of[vp] = src

    K = args.k
    TH = args.threshold
    touched = 0
    edges_added = 0
    early_stop = 0  # notes that got < K because of threshold
    none_written = 0
    aborted = 0
    dist_buckets = {"0.5-0.55": 0, "0.55-0.6": 0, "0.6-0.65": 0, "0.65-0.7": 0, "0.7+": 0}

    for vp in vp_list:
        i = idx_of[vp]
        sims = matn @ matn[i]
        order = np.argsort(-sims)
        own_src = src_slug_of.get(vp)
        survivors: list[str] = []
        for j in order:
            if j == i:
                continue
            cand_vp = vp_list[j]
            cand_slug = slug_of(cand_vp)
            if own_src and cand_slug == own_src:
                continue
            s = float(sims[j])
            if s < TH:
                break  # sorted desc -> no more qualify
            # bucket for diagnostics (only counts kept edges)
            if s >= 0.7:
                dist_buckets["0.7+"] += 1
            elif s >= 0.65:
                dist_buckets["0.65-0.7"] += 1
            elif s >= 0.6:
                dist_buckets["0.6-0.65"] += 1
            elif s >= 0.55:
                dist_buckets["0.55-0.6"] += 1
            else:
                dist_buckets["0.5-0.55"] += 1
            survivors.append(cand_slug)
            if len(survivors) >= K:
                break

        if len(survivors) < K:
            early_stop += 1
        if not survivors:
            none_written += 1
            continue

        # ---- frontmatter-only write with body-byte preservation ----
        p = abs_of[vp]
        original = p.read_text(encoding="utf-8")
        fm_block, body = split_raw(original)
        if fm_block is None:
            aborted += 1
            continue
        body_hash_before = hashlib.sha256(body.encode("utf-8")).hexdigest()
        try:
            fm = yaml.safe_load(fm_block) or {}
        except yaml.YAMLError:
            aborted += 1
            continue

        existing_related: list[str] = []
        if isinstance(fm.get("related"), list):
            for item in fm["related"]:
                for m in re.findall(r"\[\[([^\]]+)\]\]", str(item)):
                    existing_related.append(m.split("|")[0].strip())
        merged = list(dict.fromkeys(existing_related + survivors))  # dedupe, keep order
        new_related_field = [f"[[{s}]]" for s in merged]
        # no-op if unchanged
        if isinstance(fm.get("related"), list) and \
           [str(x) for x in fm["related"]] == new_related_field:
            continue

        new_edges = len([s for s in survivors if s not in existing_related])
        fm["related"] = new_related_field
        new_fm_block = emit_frontmatter(fm)
        new_text = f"---\n{new_fm_block}---\n{body}"

        # assert body bytes identical
        _, new_body = split_raw(new_text)
        if hashlib.sha256(new_body.encode("utf-8")).hexdigest() != body_hash_before:
            aborted += 1
            print(f"ABORT body changed: {vp}", file=sys.stderr)
            continue

        if args.apply:
            p.write_text(new_text, encoding="utf-8")
        touched += 1
        edges_added += new_edges

    print(f"mode={'APPLY' if args.apply else 'DRY-RUN'} k={K} threshold={TH}")
    print(f"atomics_total={len(vp_list)} atomics_touched={touched} edges_added={edges_added}")
    print(f"early_stop(<k survivors)={early_stop} none_written(0 survivors)={none_written} aborted={aborted}")
    print(f"kept-edge cosine buckets: {dist_buckets}")
    if touched:
        print(f"avg new edges/touched note = {edges_added/touched:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
