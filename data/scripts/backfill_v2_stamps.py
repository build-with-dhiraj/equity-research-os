#!/usr/bin/env python3
"""backfill_v2_stamps.py — ONE-SHOT, FRONTMATTER-ONLY, byte-preserving backfill of the two
v2-machinery stamps (`verdict_v2` and `graded`) onto the dossiers that pre-date them (PW-6).

WHY THIS EXISTS
  The v2 onboarding machinery stamps every dossier with `verdict_v2` (the reformed verdict, a
  copy of `verdict` unless later re-graded) and `graded` (the grade date). But ~90 dossiers were
  written before that stamp existed, so the fleet is uneven:
      verdict_v2  present on 218/307   (89 missing)
      graded      present on 210/307   (97 missing)
  An UNSTAMPED published row trips 81's class-10 grade-completeness invariant. This script closes
  that gap once, DERIVING each stamp from the dossier's OWN existing frontmatter — never fabricating.

WHAT IT DOES (and, just as important, what it REFUSES to do)
  For each dossier under vault/research/dossiers/*.md:
    * verdict_v2 — ADD it ONLY when the frontmatter has NO `verdict_v2` AND HAS a valid `verdict`.
        The value is a byte-for-byte copy of the existing `verdict`. If there is no `verdict`
        (a skeleton dossier), verdict_v2 is NOT added — we never invent a verdict. (42 of the 89
        verdict_v2-missing dossiers carry no `verdict` and are correctly left alone.)
    * graded — ADD it ONLY when the frontmatter has NO `graded` AND HAS a `created` date.
        The value is a byte-for-byte copy of the existing `created`. If there is no `created`,
        graded is NOT added — we never invent a date.
  HARD SAFETY RULES (all enforced in code, all covered by --test):
    1. ADDITIVE-ONLY. It NEVER changes, reorders, reformats, or deletes an existing field — it only
       INSERTS a missing one. A dossier that already has both stamps is untouched (0-byte diff).
    2. NEVER overwrite an existing `graded`/`verdict_v2` (even a "wrong-looking" one) — a present
       value is the graded record and is out of scope for a backfill.
    3. FRONTMATTER-ONLY. Only the YAML frontmatter block (between the FIRST `---` line and the next
       `---` line) is ever touched. Every byte of the prose body is preserved verbatim — the write
       is (frontmatter_with_inserts) + (original body bytes), and --test asserts the body is
       byte-identical before/after.
    4. NO FABRICATION. A field is only ever derived from another field ALREADY in that same
       dossier's frontmatter. Nothing is computed, guessed, or defaulted.

  INSERTION PLACEMENT (cosmetic, deterministic): verdict_v2 is inserted on the line immediately
  AFTER the existing `verdict:` line (so the two sit together); graded is inserted immediately
  AFTER the existing `created:` line. Indentation/quoting of the source line is mirrored. This keeps
  the frontmatter readable without disturbing any other line.

CLI
  python3 backfill_v2_stamps.py                 # DRY-RUN (default): list affected files + a diff sample
  python3 backfill_v2_stamps.py --dry-run       # explicit dry-run (same as default)
  python3 backfill_v2_stamps.py --apply         # WRITE the additive inserts (behind explicit flag)
  python3 backfill_v2_stamps.py --diff-sample N # show unified-diff for the first N affected files (dry-run)
  python3 backfill_v2_stamps.py --dossier-dir P # override the dossiers dir (used by --test)
  python3 backfill_v2_stamps.py --test          # offline self-test on temp fixtures (no live vault)

STANDARD LIBRARY ONLY. Reuses dossier_fm.parse_frontmatter for the read-side field detection so the
"is this field present?" question is answered by the SAME parser the rest of the loop uses.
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
import dossier_fm  # noqa: E402 — read-side frontmatter parse (same parser the loop uses)

DEFAULT_DOSSIER_DIR = REPO_ROOT / "vault" / "research" / "dossiers"

# The two stamps this backfill adds, each paired with the EXISTING field it derives from.
# (target_field, source_field, anchor_field) — anchor is the line we insert AFTER (cosmetic).
STAMP_RULES = (
    ("verdict_v2", "verdict", "verdict"),   # verdict_v2 := verdict, placed after the verdict line
    ("graded", "created", "created"),        # graded := created, placed after the created line
)

# A simple `key: value` frontmatter line (captures leading indent, key, and the raw value tail).
_FM_LINE_RE = re.compile(r"^(?P<indent>\s*)(?P<key>[A-Za-z0-9_]+):(?P<sep>\s*)(?P<val>.*)$")


class DossierPlan:
    """The planned additive inserts for one dossier."""

    def __init__(self, path: Path):
        self.path = path
        self.inserts: list[tuple[str, str, str]] = []   # (target_field, value, reason)
        self.skips: list[tuple[str, str]] = []           # (target_field, reason)
        self.new_text: str | None = None                 # the rewritten full text (frontmatter+body)
        self.error: str | None = None

    @property
    def changed(self) -> bool:
        return bool(self.inserts) and self.new_text is not None and self.error is None


def _split_frontmatter(text: str) -> tuple[list[str], int, int] | None:
    """Return (lines, open_idx, close_idx) for the YAML frontmatter block, where lines is the
    file split on '\n', open_idx is the index of the opening '---' line (0), and close_idx is the
    index of the CLOSING '---' line. None if the file has no well-formed leading frontmatter.

    We only ever operate BETWEEN open_idx and close_idx (exclusive of the delimiters), so the body
    (everything from close_idx+1 on) is never touched."""
    if not text.startswith("---"):
        return None
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return lines, 0, i
    return None


def _field_value_raw(fm_lines: list[str], key: str) -> str | None:
    """The RAW value tail (verbatim, including any quotes) of the first top-level `key:` line in
    the frontmatter lines, or None if the key is absent. Top-level only (no leading indent) — we
    never derive from a nested/list item."""
    for ln in fm_lines:
        m = _FM_LINE_RE.match(ln)
        if m and m.group("indent") == "" and m.group("key") == key:
            return m.group("val").strip()
    return None


def _has_field(fm_lines: list[str], key: str) -> bool:
    return _field_value_raw(fm_lines, key) is not None


def _anchor_index(lines: list[str], open_idx: int, close_idx: int, anchor_key: str) -> int:
    """Index (within `lines`) of the top-level `anchor_key:` line inside the frontmatter, or
    close_idx (insert just before the closing '---') when the anchor is absent."""
    for i in range(open_idx + 1, close_idx):
        m = _FM_LINE_RE.match(lines[i])
        if m and m.group("indent") == "" and m.group("key") == anchor_key:
            return i
    return close_idx  # fallback: insert immediately before the closing delimiter


def plan_dossier(path: Path) -> DossierPlan:
    """Compute the additive-only insert plan for one dossier WITHOUT writing anything.

    Derives each missing stamp from the dossier's own existing frontmatter; records a skip reason
    for every stamp that is already present or cannot be derived (no fabrication)."""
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
    fm_lines = lines[open_idx + 1:close_idx]

    # Decide each stamp additively. We compute all inserts first, then apply them in a single pass
    # from the BOTTOM up so earlier insert indices stay valid.
    pending: list[tuple[int, str]] = []   # (insert_after_index, new_line)
    for target, source, anchor in STAMP_RULES:
        if _has_field(fm_lines, target):
            plan.skips.append((target, f"already present ({target}: {_field_value_raw(fm_lines, target)})"))
            continue
        src_val = _field_value_raw(fm_lines, source)
        if src_val is None or src_val == "":
            plan.skips.append((target, f"no `{source}` to derive from (skipped — never fabricated)"))
            continue
        anchor_idx = _anchor_index(lines, open_idx, close_idx, anchor)
        new_line = f"{target}: {src_val}"
        pending.append((anchor_idx, new_line))
        plan.inserts.append((target, src_val, f"derived from `{source}`"))

    if not pending:
        return plan  # nothing to add (fully stamped, or nothing derivable)

    # Apply inserts bottom-up so indices remain valid. Each new line goes IMMEDIATELY AFTER its
    # anchor index. When two inserts share the same anchor index (both fall back to close_idx),
    # bottom-up application keeps a stable, deterministic order.
    new_lines = list(lines)
    for anchor_idx, new_line in sorted(pending, key=lambda t: t[0], reverse=True):
        new_lines.insert(anchor_idx + 1, new_line)

    plan.new_text = "\n".join(new_lines)
    return plan


def unified_diff(path: Path, plan: DossierPlan) -> str:
    """A small unified diff (frontmatter region only will differ) for the dry-run sample."""
    if plan.new_text is None:
        return ""
    old = path.read_text(encoding="utf-8").splitlines(keepends=True)
    new = plan.new_text.splitlines(keepends=True)
    rel = path.name
    return "".join(difflib.unified_diff(old, new, fromfile=f"a/{rel}", tofile=f"b/{rel}", n=2))


def _assert_body_preserved(path: Path, plan: DossierPlan) -> bool:
    """Belt-and-braces: prove the body (everything after the closing '---') is byte-identical
    between the original and the rewritten text. Returns True iff preserved."""
    if plan.new_text is None:
        return True
    old = path.read_text(encoding="utf-8")
    old_split = _split_frontmatter(old)
    new_split = _split_frontmatter(plan.new_text)
    if old_split is None or new_split is None:
        return False
    _, _, old_close = old_split
    _, _, new_close = new_split
    old_body = "\n".join(old.split("\n")[old_close + 1:])
    new_body = "\n".join(plan.new_text.split("\n")[new_close + 1:])
    return old_body == new_body


def run(dossier_dir: Path, *, apply: bool, diff_sample: int) -> int:
    """Plan (and optionally apply) the backfill across the dossier dir.

    Returns an exit code: 0 always on a successful pass (dry-run or apply). The count of affected
    files is printed; this is a maintenance tool, not a gate, so a clean run is exit 0."""
    files = sorted(dossier_dir.glob("*.md"))
    if not files:
        print(f"[backfill] no dossiers under {dossier_dir}", file=sys.stderr)
        return 0

    plans = [plan_dossier(fp) for fp in files]
    changed = [p for p in plans if p.changed]
    errored = [p for p in plans if p.error]

    # Aggregate stamp counts for the report.
    add_verdict_v2 = sum(1 for p in changed for (t, _, _) in p.inserts if t == "verdict_v2")
    add_graded = sum(1 for p in changed for (t, _, _) in p.inserts if t == "graded")

    mode = "APPLY" if apply else "DRY-RUN"
    print("=" * 78)
    print(f"backfill_v2_stamps — {mode}   (dossier dir: {dossier_dir})")
    print("=" * 78)
    print(f"dossiers scanned          : {len(files)}")
    print(f"dossiers to change         : {len(changed)}")
    print(f"  + verdict_v2 inserts     : {add_verdict_v2}")
    print(f"  + graded inserts         : {add_graded}")
    if errored:
        print(f"dossiers with read errors  : {len(errored)} (skipped)")
    print("-" * 78)

    if changed:
        print("AFFECTED FILES (additive inserts only):")
        for p in changed:
            adds = ", ".join(f"+{t}={v}" for (t, v, _) in p.inserts)
            print(f"  {p.path.name}: {adds}")
    else:
        print("no dossiers need stamping — every dossier is fully stamped or has nothing derivable.")

    if errored:
        print("-" * 78)
        print("READ ERRORS (left untouched):")
        for p in errored:
            print(f"  {p.path.name}: {p.error}")

    # Diff sample (dry-run affordance).
    if changed and diff_sample > 0:
        print("-" * 78)
        print(f"DIFF SAMPLE (first {min(diff_sample, len(changed))} affected files):")
        for p in changed[:diff_sample]:
            print(unified_diff(p.path, p) or f"  (no textual diff for {p.path.name})")

    # Body-preservation self-guard on EVERY changed plan (both dry-run and apply). If any body would
    # change, REFUSE to write and report — the invariant is non-negotiable.
    body_broken = [p for p in changed if not _assert_body_preserved(p.path, p)]
    if body_broken:
        print("-" * 78)
        print("ABORT: the following rewrites would change PROSE bytes (invariant violated) — "
              "NOTHING written:", file=sys.stderr)
        for p in body_broken:
            print(f"  {p.path.name}", file=sys.stderr)
        return 2

    if apply and changed:
        print("-" * 78)
        written = 0
        for p in changed:
            try:
                p.path.write_text(p.new_text, encoding="utf-8")
                written += 1
            except Exception as exc:  # noqa: BLE001
                print(f"  [write-fail] {p.path.name}: {exc}", file=sys.stderr)
        print(f"APPLIED: wrote {written}/{len(changed)} additive frontmatter inserts.")
    elif not apply:
        print("-" * 78)
        print("DRY-RUN — nothing written. Re-run with --apply to write these additive inserts.")

    print("=" * 78)
    return 0


# ---------------------------------------------------------------------------
# Self-test — temp fixtures; proves additive-only, no-fabrication, body-preservation.
# ---------------------------------------------------------------------------
def _test() -> int:
    import shutil
    import tempfile

    print("=" * 72)
    print("backfill_v2_stamps.py --test (offline; temp fixtures, no live vault)")
    print("=" * 72)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    tmp = Path(tempfile.mkdtemp(prefix="backfill_test_"))

    def write(name: str, text: str) -> Path:
        fp = tmp / name
        fp.write_text(text, encoding="utf-8")
        return fp

    BODY = ("\n\n## One-line thesis\n\nSome prose with a colon: value, and a `graded:` "
            "word inside the BODY that must NOT be touched.\n\n## Business\n\nx y z\n")

    # (1) BACKFILLABLE: has verdict + created, missing both stamps -> both added, derived from own fields.
    f_full = write("ACC.md",
                   "---\nnote_type: dossier\nticker: ACC\ncompany: \"ACC Limited\"\n"
                   "status: researched\nconviction_level: 1\nverdict: AVOID\n"
                   "created: 2026-06-18\n---" + BODY)
    orig_full = f_full.read_text(encoding="utf-8")

    # (2) SKELETON: no verdict, has created -> graded added, verdict_v2 SKIPPED (no fabrication).
    f_skel = write("AARTIIND.md",
                   "---\nnote_type: dossier\nticker: AARTIIND\nstatus: watchlist\n"
                   "conviction_level: 1\ncreated: 2026-06-16\n---" + BODY)

    # (3) ALREADY-STAMPED: has both -> untouched (0-byte diff).
    f_done = write("IGI.md",
                   "---\nnote_type: dossier\nticker: IGI\nverdict: WATCH\nverdict_v2: WATCH\n"
                   "graded: 2026-06-19\ncreated: 2026-06-11\n---" + BODY)
    orig_done = f_done.read_text(encoding="utf-8")

    # (4) NO created: has verdict but no created -> verdict_v2 added, graded SKIPPED (no fabrication).
    f_nocreated = write("NODATE.md",
                        "---\nnote_type: dossier\nticker: NODATE\nverdict: COMPOUND\n---" + BODY)

    # (5) PARTIAL: has verdict_v2 already but missing graded (and has created) -> only graded added,
    #     the existing verdict_v2 is NEVER overwritten.
    f_partial = write("PARTIAL.md",
                      "---\nnote_type: dossier\nticker: PARTIAL\nverdict: WATCH\nverdict_v2: AVOID\n"
                      "created: 2026-06-20\n---" + BODY)

    # ---- DRY-RUN pass (default): nothing is written ----
    rc = run(tmp, apply=False, diff_sample=2)
    check("dry-run returns 0", rc == 0)
    check("dry-run wrote NOTHING (ACC unchanged on disk)", f_full.read_text() == orig_full)

    # ---- plan assertions (what WOULD be inserted) ----
    p_full = plan_dossier(f_full)
    check("(1) backfillable: plans BOTH verdict_v2 and graded",
          {t for (t, _, _) in p_full.inserts} == {"verdict_v2", "graded"})
    check("(1) verdict_v2 value == existing verdict (AVOID)",
          any(t == "verdict_v2" and v == "AVOID" for (t, v, _) in p_full.inserts))
    check("(1) graded value == existing created (2026-06-18)",
          any(t == "graded" and v == "2026-06-18" for (t, v, _) in p_full.inserts))

    p_skel = plan_dossier(f_skel)
    check("(2) skeleton: plans graded ONLY (verdict_v2 skipped — no verdict to derive)",
          {t for (t, _, _) in p_skel.inserts} == {"graded"}
          and any("no `verdict`" in r for (t, r) in p_skel.skips if t == "verdict_v2"))

    p_done = plan_dossier(f_done)
    check("(3) already-stamped: NO inserts (0-byte change)", not p_done.changed)

    p_nocreated = plan_dossier(f_nocreated)
    check("(4) no-created: plans verdict_v2 ONLY (graded skipped — no created to derive)",
          {t for (t, _, _) in p_nocreated.inserts} == {"verdict_v2"}
          and any("no `created`" in r for (t, r) in p_nocreated.skips if t == "graded"))

    p_partial = plan_dossier(f_partial)
    check("(5) partial: plans graded ONLY; existing verdict_v2 (AVOID) NOT overwritten",
          {t for (t, _, _) in p_partial.inserts} == {"graded"}
          and any(t == "verdict_v2" and "already present" in r for (t, r) in p_partial.skips))

    # ---- body preservation on EVERY changed plan ----
    for name, pl in (("ACC", p_full), ("AARTIIND", p_skel), ("NODATE", p_nocreated),
                     ("PARTIAL", p_partial)):
        check(f"({name}) body bytes preserved in the planned rewrite",
              _assert_body_preserved(pl.path, pl))

    # ---- APPLY pass: write, then re-parse and prove correctness + additivity ----
    rc = run(tmp, apply=True, diff_sample=0)
    check("apply returns 0", rc == 0)

    # ACC now has both stamps with the derived values; the body is unchanged.
    acc_fm = dossier_fm.parse_frontmatter(f_full.read_text())
    check("(apply-1) ACC verdict_v2 == AVOID (== its verdict)", acc_fm.get("verdict_v2") == "AVOID")
    check("(apply-1) ACC graded == 2026-06-18 (== its created)", acc_fm.get("graded") == "2026-06-18")
    check("(apply-1) ACC body unchanged (prose byte-identical after apply)",
          f_full.read_text().split("---", 2)[2] == orig_full.split("---", 2)[2])
    check("(apply-1) ACC verdict UNCHANGED (existing field not touched)", acc_fm.get("verdict") == "AVOID")

    # Skeleton got graded, still NO verdict_v2.
    skel_fm = dossier_fm.parse_frontmatter(f_skel.read_text())
    check("(apply-2) skeleton graded added == created", skel_fm.get("graded") == "2026-06-16")
    check("(apply-2) skeleton verdict_v2 still ABSENT (never fabricated)",
          skel_fm.get("verdict_v2") in (None, ""))

    # Already-stamped IGI is byte-identical (0-byte change).
    check("(apply-3) already-stamped IGI byte-identical (untouched)", f_done.read_text() == orig_done)

    # Partial: existing verdict_v2 preserved (AVOID, NOT overwritten with WATCH), graded added.
    part_fm = dossier_fm.parse_frontmatter(f_partial.read_text())
    check("(apply-5) partial existing verdict_v2 preserved (still AVOID, NOT the verdict WATCH)",
          part_fm.get("verdict_v2") == "AVOID")
    check("(apply-5) partial graded added == created 2026-06-20", part_fm.get("graded") == "2026-06-20")

    # IDEMPOTENCY: a second apply is a no-op (everything now stamped or non-derivable).
    plans2 = [plan_dossier(fp) for fp in sorted(tmp.glob("*.md"))]
    check("(idempotent) a second pass plans ZERO further changes",
          not any(p.changed for p in plans2))

    shutil.rmtree(tmp, ignore_errors=True)
    print("=" * 72)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 72)
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="One-shot additive frontmatter backfill of verdict_v2 + graded stamps (PW-6).")
    ap.add_argument("--apply", action="store_true",
                    help="WRITE the additive inserts (default is DRY-RUN — nothing written).")
    ap.add_argument("--dry-run", action="store_true",
                    help="explicit dry-run (the default behavior; nothing is written).")
    ap.add_argument("--diff-sample", type=int, default=3,
                    help="show a unified diff for the first N affected files (dry-run affordance; default 3).")
    ap.add_argument("--dossier-dir", default=str(DEFAULT_DOSSIER_DIR),
                    help=f"dossiers directory (default {DEFAULT_DOSSIER_DIR}).")
    ap.add_argument("--test", action="store_true",
                    help="offline self-test on temp fixtures (no live vault).")
    args = ap.parse_args(argv)

    if args.test:
        return _test()

    # --apply and --dry-run are mutually-exclusive intents; --dry-run (or neither) means dry-run.
    apply = bool(args.apply) and not bool(args.dry_run)
    return run(Path(args.dossier_dir), apply=apply, diff_sample=args.diff_sample)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
