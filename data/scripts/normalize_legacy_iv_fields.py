#!/usr/bin/env python3
"""normalize_legacy_iv_fields.py — ONE-SHOT, FRONTMATTER-ONLY removal of stale v1 IV siblings.

WHY (PW-38)
  The L2 loop writes iv_low/iv_base/iv_high/sell_target but never clears legacy frontmatter
  keys (intrinsic_value_low, intrinsic_value_high, sell). Dossiers that carry BOTH sets can
  show contradictory metadata (e.g. INDIAMART 2026-07-04 re-grade).

WHAT
  For each dossier with a COMPLETE v2 IV set AND at least one legacy key present, DELETE the
  legacy top-level frontmatter lines only. Prose body bytes are preserved verbatim.

CLI
  python3 normalize_legacy_iv_fields.py                 # dry-run (default)
  python3 normalize_legacy_iv_fields.py --dry-run
  python3 normalize_legacy_iv_fields.py --apply         # write (orchestrator-gated)
  python3 normalize_legacy_iv_fields.py --test          # offline fixtures

STANDARD LIBRARY ONLY.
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
import difflib
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import dossier_fm  # noqa: E402

DEFAULT_DOSSIER_DIR = REPO_ROOT / "vault" / "research" / "dossiers"
_FM_LINE_RE = re.compile(r"^(?P<indent>\s*)(?P<key>[A-Za-z0-9_]+):(?P<sep>\s*)(?P<val>.*)$")
REMOVE_KEYS = set(dossier_fm.LEGACY_IV_FM_KEYS)


class DossierPlan:
    def __init__(self, path: Path):
        self.path = path
        self.removals: list[str] = []
        self.new_text: str | None = None
        self.error: str | None = None

    @property
    def changed(self) -> bool:
        return bool(self.removals) and self.new_text is not None and self.error is None


def _split_frontmatter(text: str) -> tuple[list[str], int, int] | None:
    if not text.startswith("---"):
        return None
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return lines, 0, i
    return None


def plan_dossier(path: Path) -> DossierPlan:
    plan = DossierPlan(path)
    try:
        text = path.read_text(encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        plan.error = f"unreadable: {exc}"
        return plan

    split = _split_frontmatter(text)
    if split is None:
        plan.error = "no well-formed frontmatter block"
        return plan
    lines, open_idx, close_idx = split
    fm = dossier_fm.parse_frontmatter(text)
    if not dossier_fm.has_complete_v2_iv_set(fm):
        return plan
    if not dossier_fm.has_legacy_iv_extras(fm):
        return plan

    fm_lines = lines[open_idx + 1: close_idx]
    keep_fm: list[str] = []
    for ln in fm_lines:
        m = _FM_LINE_RE.match(ln)
        if m and m.group("indent") == "" and m.group("key") in REMOVE_KEYS:
            plan.removals.append(m.group("key"))
            continue
        keep_fm.append(ln)
    if not plan.removals:
        return plan

    new_lines = lines[: open_idx + 1] + keep_fm + lines[close_idx:]
    plan.new_text = "\n".join(new_lines)
    return plan


def _body_preserved(old: str, new: str) -> bool:
    o = _split_frontmatter(old)
    n = _split_frontmatter(new)
    if o is None or n is None:
        return False
    _, _, oc = o
    _, _, nc = n
    return "\n".join(old.split("\n")[oc + 1:]) == "\n".join(new.split("\n")[nc + 1:])


def run(dossier_dir: Path, *, apply: bool, diff_sample: int) -> int:
    files = sorted(dossier_dir.glob("*.md"))
    plans = [plan_dossier(p) for p in files]
    affected = [p for p in plans if p.changed]
    disagree = []
    for p in files:
        try:
            fm = dossier_fm.parse_frontmatter(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        bad, reasons = dossier_fm.legacy_iv_disagrees_with_v2(fm)
        if bad:
            disagree.append((p.name, reasons))

    print(f"[normalize-legacy-iv] dossiers scanned : {len(files)}")
    print(f"[normalize-legacy-iv] would remove keys : {len(affected)} dossier(s)")
    print(f"[normalize-legacy-iv] disagreeing sets: {len(disagree)} dossier(s)")
    if diff_sample and affected:
        print(f"\n--- diff sample (first {min(diff_sample, len(affected))}) ---")
        for plan in affected[:diff_sample]:
            old = plan.path.read_text(encoding="utf-8").splitlines(keepends=True)
            new = (plan.new_text or "").splitlines(keepends=True)
            print("".join(difflib.unified_diff(
                old, new, fromfile=f"a/{plan.path.name}", tofile=f"b/{plan.path.name}", n=2)))

    if apply:
        for plan in affected:
            assert plan.new_text is not None
            assert _body_preserved(plan.path.read_text(encoding="utf-8"), plan.new_text)
            plan.path.write_text(plan.new_text, encoding="utf-8")
        print(f"[normalize-legacy-iv] applied removals to {len(affected)} dossier(s)")
    else:
        print("[normalize-legacy-iv] dry-run only — pass --apply to write")
    return 0


def test_mode() -> int:
    import tempfile

    ok = True

    def check(label: str, cond: bool) -> None:
        nonlocal ok
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")
        ok &= cond

    tmp = Path(tempfile.mkdtemp(prefix="norm_iv_"))
    body = "\n\n## One-line thesis\n\nFrozen prose: sell: 3040 must stay.\n"
    fm = (
        "---\n"
        "ticker: FIX\n"
        "iv_low: 1500\niv_base: 2000\niv_high: 2600\nsell_target: 2600\n"
        "intrinsic_value_low: 2080\nintrinsic_value_high: 3040\nsell: 3040\n"
        "---"
    )
    fp = tmp / "FIX.md"
    fp.write_text(fm + body, encoding="utf-8")
    plan = plan_dossier(fp)
    check("fixture plans legacy key removal", plan.changed and set(plan.removals) == REMOVE_KEYS)
    check("body bytes preserved", plan.new_text is not None and _body_preserved(fm + body, plan.new_text))
    parsed = dossier_fm.parse_frontmatter(plan.new_text or "")
    check("legacy keys gone after plan", not dossier_fm.has_legacy_iv_extras(parsed))

    # v2-only dossier untouched
    fp2 = tmp / "CLEAN.md"
    fp2.write_text(
        "---\nticker: CLEAN\niv_low: 1\niv_base: 2\niv_high: 3\nsell_target: 3\n---\n\nbody\n",
        encoding="utf-8",
    )
    check("v2-only dossier unchanged", not plan_dossier(fp2).changed)

    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="explicit dry-run (default)")
    ap.add_argument("--apply", action="store_true", help="write removals (orchestrator-gated)")
    ap.add_argument("--dossier-dir", type=Path, default=DEFAULT_DOSSIER_DIR)
    ap.add_argument("--diff-sample", type=int, default=3)
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args()
    if args.test:
        return test_mode()
    if args.apply and args.dry_run:
        print("choose --apply OR --dry-run, not both", file=sys.stderr)
        return 2
    return run(args.dossier_dir, apply=args.apply, diff_sample=args.diff_sample)


if __name__ == "__main__":
    raise SystemExit(main())
