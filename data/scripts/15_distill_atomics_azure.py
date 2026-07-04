#!/usr/bin/env python3
"""Distill atomic principles from raw vault notes using Azure GPT-4.1.

Usage:
  set -a && source <repo>/.env && set +a
  python3 data/scripts/15_distill_atomics_azure.py --limit 50
  python3 data/scripts/15_distill_atomics_azure.py --all
  python3 data/scripts/15_distill_atomics_azure.py --raw berkshire-letter-2024
  python3 data/scripts/15_distill_atomics_azure.py --force --raw berkshire-letter-1986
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
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from azure_llm import distill_atomic_from_raw  # noqa: E402

RAW_ROOT = REPO_ROOT / "vault/mentors"
ATOMIC_ROOT = REPO_ROOT / "vault/mentors"
MANIFEST = REPO_ROOT / "data/manifests/atomic-distillation-azure.json"
MIN_BODY = 1500


def parse_frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    block = text[3:end]
    meta = {}
    for line in block.splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip().strip('"')
    return meta


def body_text(md: str) -> str:
    if md.startswith("---"):
        end = md.find("\n---", 3)
        if end >= 0:
            md = md[end + 4 :]
    return md.strip()


def load_distilled_stems() -> set[str]:
    stems: set[str] = set()
    if MANIFEST.exists():
        try:
            data = json.loads(MANIFEST.read_text())
            for entry in data.get("distilled", []):
                stems.add(Path(entry["raw"]).stem)
        except Exception:
            pass
    for atomic in ATOMIC_ROOT.rglob("atomic/*.md"):
        head = atomic.read_text(errors="replace")[:800]
        m = re.search(r'source_note: "\[\[([^\]]+)\]\]"', head)
        if m:
            stems.add(m.group(1))
    return stems


def load_manifest_entries() -> list[dict]:
    if not MANIFEST.exists():
        return []
    try:
        return list(json.loads(MANIFEST.read_text()).get("distilled", []))
    except Exception:
        return []


def _yaml_scalar(v) -> str:
    """Render a scalar frontmatter value, quoting strings that need it."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    s = str(v)
    # Quote anything with YAML-significant chars or leading/trailing space.
    if s == "" or s != s.strip() or any(c in s for c in ':#[]{}",\'') :
        return json.dumps(s)  # JSON string == valid double-quoted YAML scalar
    return s


def write_atomic(mentor: str, spec: dict, source_path: Path,
                 atomic_dir: Path | None = None) -> Path:
    """Stamp one atomic note.

    Back-compat: when called as before (mentor atomics), output is unchanged.
    The OPTIONAL new fields below are written ONLY when present in `spec`, so
    existing mentor distillation is byte-identical. They are the external-layer
    tags (Phase 0): a perspectives/canon writer supplies them; the mentor writer
    does not. `atomic_dir` lets an external-layer caller target
    vault/perspectives/<author>/atomic or vault/canon/<source>/atomic instead of
    the default mentors/<mentor>/atomic.
    """
    if atomic_dir is None:
        atomic_dir = ATOMIC_ROOT / mentor / "atomic"
    atomic_dir.mkdir(parents=True, exist_ok=True)
    out = atomic_dir / f"{spec['slug']}.md"
    if out.exists():
        return out
    themes_yaml = json.dumps(spec.get("themes") or [])
    quote = spec.get("quote") or ""
    fm = f"""---
note_type: atomic
kind: {spec.get('kind', 'principle')}
mentor: {mentor}
themes: {themes_yaml}
source_note: "[[{source_path.stem}]]"
status: draft
created: {datetime.now(timezone.utc).date().isoformat()}
distillation_path: azure-gpt-4.1
"""
    # --- Optional external-layer tags (Phase 0; omitted when not provided) ---
    # source_layer: external-investor | academic-canon | substack-author
    # source_origin: free-form provenance string
    # analyst_role: forensic | valuation | moat | capital-allocation | behavioral | banks | null
    # canon_weight: float (per-layer down-weight hint)
    # applies_to_filter / applies_to_model: existing scoped-retrieval columns (list)
    if spec.get("source_layer"):
        fm += f"source_layer: {_yaml_scalar(spec['source_layer'])}\n"
    if spec.get("source_origin"):
        fm += f"source_origin: {_yaml_scalar(spec['source_origin'])}\n"
    if spec.get("analyst_role"):
        fm += f"analyst_role: {_yaml_scalar(spec['analyst_role'])}\n"
    if spec.get("canon_weight") is not None:
        fm += f"canon_weight: {_yaml_scalar(spec['canon_weight'])}\n"
    if spec.get("applies_to_filter"):
        fm += f"applies_to_filter: {json.dumps(spec['applies_to_filter'])}\n"
    if spec.get("applies_to_model"):
        fm += f"applies_to_model: {json.dumps(spec['applies_to_model'])}\n"
    fm += f"""---

# {spec['claim']}

"""
    if quote:
        fm += f"> {quote}\n\n"
    fm += f"Source: [[{source_path.stem}]]\n"
    out.write_text(fm)
    return out


def priority_key(raw_path: Path) -> tuple[int, str]:
    stem = raw_path.stem.lower()
    if stem.startswith("berkshire-cnbc-meeting-"):
        return (0, stem)
    if stem.startswith("buffett-partnership-letter-"):
        return (1, stem)
    if stem.startswith("berkshire-letter-"):
        return (2, stem)
    if "psychology-of-human-misjudgment" in stem or "elementary-worldly-wisdom" in stem:
        return (3, stem)
    return (9, stem)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=10, help="Max new raw notes to distill (ignored with --all)")
    parser.add_argument("--all", action="store_true", help="Distill all eligible undistilled raw notes")
    parser.add_argument("--raw", default="", help="Only distill raw notes whose stem contains this substring")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-distill even if already tracked (requires --raw)",
    )
    args = parser.parse_args()
    if args.force and not args.raw:
        parser.error("--force requires --raw STEM")

    done_stems = load_distilled_stems()
    manifest_entries = load_manifest_entries()
    by_raw = {e["raw"]: e for e in manifest_entries}

    candidates: list[Path] = []
    for raw_path in RAW_ROOT.rglob("raw/*.md"):
        if args.raw and args.raw not in raw_path.stem:
            continue
        if raw_path.stem in done_stems and not args.force:
            continue
        text = body_text(raw_path.read_text())
        if len(text) < MIN_BODY:
            continue
        candidates.append(raw_path)

    candidates.sort(key=priority_key)
    max_count = len(candidates) if args.all else args.limit

    mode = "force" if args.force else "normal"
    print(
        f"Eligible ({mode}): {len(candidates)} | processing: {max_count} | already done: {len(done_stems)}",
        flush=True,
    )

    count = 0
    skipped = 0
    for raw_path in candidates:
        if count >= max_count:
            break
        meta = parse_frontmatter(raw_path.read_text())
        mentor = meta.get("mentor") or raw_path.parts[-3]
        if mentor == "joint":
            mentor = "warren-buffett"
        title = meta.get("title") or raw_path.stem
        text = body_text(raw_path.read_text())
        print(f"Distilling {raw_path.name}...", flush=True)
        try:
            atomics = distill_atomic_from_raw(text, mentor=mentor, source_title=title, max_principles=3,
                                              context=str(raw_path))
        except Exception as e:
            print(f"  skip: {raw_path} — {e}", flush=True)
            skipped += 1
            continue
        written = []
        for spec in atomics:
            if not spec.get("slug") or not spec.get("claim"):
                continue
            spec["slug"] = re.sub(r"[^a-z0-9-]+", "-", spec["slug"].lower()).strip("-")[:80]
            p = write_atomic(mentor, spec, raw_path)
            written.append(str(p))
        entry = {"raw": str(raw_path), "atomics": written, "at": datetime.now(timezone.utc).isoformat()}
        by_raw[str(raw_path)] = entry
        done_stems.add(raw_path.stem)
        count += 1
        print(f"  -> {len(written)} atomics", flush=True)
        if not written:
            print("  warn: no atomics written (will remain eligible without --force)", flush=True)

    manifest = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "distilled": list(by_raw.values()),
        "stats": {"processed": count, "skipped_errors": skipped, "total_tracked": len(by_raw)},
    }
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=2))
    print(f"Done. Distilled {count} new raw notes ({skipped} errors).")


if __name__ == "__main__":
    main()
