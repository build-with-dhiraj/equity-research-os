#!/usr/bin/env python3
"""Patch dossier head window (frontmatter + ## One-line thesis) from a v2 grade record."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dossier_fm import load_all_dossiers, parse_frontmatter
from v2_grade_schema import validate_grade

HEAD_LIMIT = 4000

FM_KEYS_ORDER = [
    "note_type",
    "ticker",
    "company",
    "nse_symbol",
    "sector",
    "brain_model",
    "model",
    "machinery",
    "graded",
    "last_event_checked",
    "verdict",
    "verdict_v2",
    "conviction_level",
    "understanding",
    "forensic_verdict",
    "status",
    "filter_1_circle",
    "filter_2_moat",
    "filter_3_owner_earnings",
    "filter_4_management",
    "filter_5_margin_of_safety",
    "filter_6_opportunity_cost",
    "iv_low",
    "iv_base",
    "iv_high",
    "intrinsic_value_estimate",
    "intrinsic_value_low",
    "intrinsic_value_high",
    "buy_below",
    "sell_target",
    "current_price",
    "margin_of_safety_pct",
    "required_mos_pct",
    "clears_bar",
    "cites_principles",
    "kill_criteria",
    "created",
]


def _merge_fm(fm: dict, grade: dict) -> dict:
    out = dict(fm)
    out["verdict"] = grade["verdict"]
    out["verdict_v2"] = grade["verdict"]
    out["conviction_level"] = str(grade["conviction_level"])
    out["margin_of_safety_pct"] = str(round(float(grade["margin_of_safety_pct"]), 1))
    out["required_mos_pct"] = str(int(grade["required_mos_pct"]))
    out["buy_below"] = str(int(grade["buy_below"]))
    out["iv_low"] = str(int(grade["iv_low"]))
    out["iv_base"] = str(int(grade["iv_base"]))
    out["iv_high"] = str(int(grade["iv_high"]))
    out["intrinsic_value_estimate"] = str(int(grade["iv_base"]))
    out["sell_target"] = str(int(grade["sell_target"]))
    out["current_price"] = str(round(float(grade["current_price"]), 2))
    out["machinery"] = "v2"
    out["graded"] = grade.get("graded") or date.today().isoformat()
    if grade.get("last_event_checked"):
        out["last_event_checked"] = grade["last_event_checked"]
    out["brain_model"] = grade.get("brain_model", "general")
    if grade.get("understanding"):
        out["understanding"] = grade["understanding"]
    if grade.get("forensic_verdict"):
        out["forensic_verdict"] = grade["forensic_verdict"]
    if grade.get("clears_bar") is not None:
        out["clears_bar"] = "true" if grade["clears_bar"] else "false"
    return out


# Multi-line YAML list fields the flat parse_frontmatter() flattens to "" and
# would otherwise be silently dropped on round-trip. We preserve their raw block
# verbatim from the source frontmatter instead. cites_principles is handled
# separately (rebuilt from the grade), so it is NOT in this set.
PRESERVED_LIST_KEYS = ("kill_criteria",)


def _extract_raw_block(fm_text: str, key: str) -> str | None:
    """Return the verbatim `key:` block (the key line + its indented `- ` items)
    from a frontmatter body, or None if the key is absent or is a scalar."""
    lines = fm_text.splitlines()
    for i, line in enumerate(lines):
        if re.match(rf"^{re.escape(key)}\s*:", line):
            block = [line]
            for nxt in lines[i + 1 :]:
                if re.match(r"^\s+", nxt) and nxt.strip():
                    block.append(nxt)
                else:
                    break
            # only treat as a list block if it actually has indented items
            if len(block) > 1:
                return "\n".join(block)
            return None
    return None


def _fm_to_yaml(fm: dict, cites: list[str], preserved: dict[str, str] | None = None) -> str:
    preserved = preserved or {}
    lines: list[str] = []
    written = set()
    skip = {"cites_principles", *PRESERVED_LIST_KEYS}
    for k in FM_KEYS_ORDER:
        if k in skip:
            continue
        if k in fm:
            v = fm[k]
            if " " in str(v) or ":" in str(v):
                lines.append(f'{k}: "{v}"')
            else:
                lines.append(f"{k}: {v}")
            written.add(k)
    for k, v in sorted(fm.items()):
        if k in written or k in skip:
            continue
        if " " in str(v) or ":" in str(v):
            lines.append(f'{k}: "{v}"')
        else:
            lines.append(f"{k}: {v}")
    # Re-emit preserved multi-line list blocks verbatim (e.g. kill_criteria).
    for k in PRESERVED_LIST_KEYS:
        if preserved.get(k):
            lines.append(preserved[k])
    lines.append("cites_principles:")
    for c in cites:
        s = c.strip('"')
        if not s.startswith("[[") and not s.startswith('"'):
            s = f'"[[{s.strip("[]")}]]"'
        elif not s.startswith('"'):
            s = f'"{s}"'
        lines.append(f"  - {s}")
    return "\n".join(lines)


def _patch_one_line_thesis(body: str, thesis: str) -> str:
    thesis = thesis.strip()
    block = f"## One-line thesis\n\n{thesis}\n"
    if re.search(r"## One-line thesis", body):
        return re.sub(
            r"## One-line thesis(?:[^\n]*)?\s*\n+[\s\S]*?(?=\n## |\Z)",
            block.rstrip() + "\n\n",
            body,
            count=1,
        )
    m = re.search(r"^(# .+\n(?:\n>[\s\S]*?\n\n)?)", body, re.M)
    if m:
        return body[: m.end()] + block + "\n" + body[m.end() :]
    return block + "\n" + body


def apply_grade(grade: dict, *, dry_run: bool = False, strict_slugs: bool = True) -> Path:
    errs = validate_grade(grade, strict_slugs=strict_slugs)
    if errs:
        raise ValueError(f"{grade.get('ticker')}: " + "; ".join(errs))

    all_d = load_all_dossiers()
    ticker = grade["ticker"]
    if ticker not in all_d:
        raise FileNotFoundError(f"No dossier for {ticker}")
    fp, fm, text = all_d[ticker]

    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m:
        raise ValueError(f"No frontmatter in {fp}")
    merged = _merge_fm(fm, grade)
    cites = grade.get("cites_principles") or []
    preserved = {
        k: blk
        for k in PRESERVED_LIST_KEYS
        if (blk := _extract_raw_block(m.group(1), k))
    }
    body = _patch_one_line_thesis(text[m.end() :], grade["one_line_thesis"])
    new_text = "---\n" + _fm_to_yaml(merged, cites, preserved) + "\n---" + body

    if not dry_run:
        fp.write_text(new_text, encoding="utf-8")
    return fp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("grade_json", help="Path to grade JSON file or directory")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-strict-slugs", action="store_true")
    args = ap.parse_args()
    p = Path(args.grade_json)
    files = [p] if p.is_file() else sorted(p.glob("*.json"))
    ok = 0
    for f in files:
        grade = json.loads(f.read_text())
        apply_grade(grade, dry_run=args.dry_run, strict_slugs=not args.no_strict_slugs)
        print("applied", grade["ticker"])
        ok += 1
    print(f"done {ok} grades")


if __name__ == "__main__":
    main()
