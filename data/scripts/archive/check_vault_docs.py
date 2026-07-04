#!/usr/bin/env python3
"""check_vault_docs.py — offline docs-drift assertions for the vault manual (PW-26).

Guards the three regressions PW-26 fixed, so they cannot silently return:

  (a) COUNT DRIFT   — no `_index.md` under `vault/mentors/` may contain a
                      hardcoded note-count (regex: digits immediately before
                      "raw"/"atomic", e.g. "272 raw", "5 atomic"). Counts live
                      in the Bases dashboard (`vault/_system/vault.base`), never
                      in hand-written index files (CLAUDE.md §7 Mistake-Fix #1).
  (b) ONTOLOGY DRIFT — every `note_type:` actually used in dossier
                      (`vault/research/dossiers/`) and desk (`vault/desk/`)
                      frontmatter must appear in `vault/CLAUDE.md` §3's ontology
                      table. (The manual once omitted `dossier` entirely while
                      297 dossiers used it.)
  (c) POSITIONS RETIRED — `vault/positions/` stays empty/absent. The layer was
                      retired to `vault/_archive/positions/` (PW-26); nothing
                      may be written there again.

Offline, stdlib-only, no network, no index rebuilds. Exit 0 = all pass.

Usage:
    python3 data/scripts/check_vault_docs.py          # run against this repo
    python3 data/scripts/check_vault_docs.py --test   # self-contained fixture self-test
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
import re
import sys
import tempfile
from pathlib import Path

# Script lives at <root>/data/scripts/check_vault_docs.py
DEFAULT_ROOT = Path(__file__).resolve().parents[2]

# (a) hardcoded note-count pattern inside mentor _index files
COUNT_RE = re.compile(r"\d+\s+(raw|atomic)\b", re.IGNORECASE)

# §3 ontology table rows look like:  | `dossier` | `research/dossiers/...` | ... |
ONTOLOGY_ROW_RE = re.compile(r"^\|\s*`([a-z_]+)`\s*\|")

FRONTMATTER_NOTE_TYPE_RE = re.compile(r"^note_type:\s*[\"']?([\w-]+)[\"']?\s*$")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def frontmatter_note_type(path: Path) -> str | None:
    """Line-scan the leading YAML frontmatter block for note_type.

    Deliberately regex-based (not a YAML parser): stdlib has no yaml, and a few
    dossiers carry slightly malformed frontmatter lines; the note_type line
    itself is always clean.
    """
    try:
        text = _read(path)
    except OSError:
        return None
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:200]:
        if line.strip() == "---":
            break
        m = FRONTMATTER_NOTE_TYPE_RE.match(line.strip())
        if m:
            return m.group(1)
    return None


def ontology_note_types(claude_md: Path) -> set[str]:
    """Extract the note_type values documented in CLAUDE.md §3's table."""
    if not claude_md.is_file():
        return set()
    text = _read(claude_md)
    # Scope to §3 only: from the "## 3." heading to the next "## " heading.
    m = re.search(r"^## 3\..*?$(.*?)(?=^## )", text, re.MULTILINE | re.DOTALL)
    section = m.group(1) if m else text
    found: set[str] = set()
    for line in section.splitlines():
        row = ONTOLOGY_ROW_RE.match(line.strip())
        if row and row.group(1) != "note_type":  # skip the header row
            found.add(row.group(1))
    return found


def check_index_counts(root: Path) -> list[str]:
    """(a) No mentor _index.md may hardcode note counts."""
    failures: list[str] = []
    mentors = root / "vault" / "mentors"
    if not mentors.is_dir():
        return failures
    for idx in sorted(mentors.rglob("_index.md")):
        for n, line in enumerate(_read(idx).splitlines(), 1):
            hit = COUNT_RE.search(line)
            if hit:
                failures.append(
                    f"[count-drift] {idx.relative_to(root)}:{n} hardcodes a note count "
                    f"({hit.group(0)!r}) — counts live in vault/_system/vault.base, never in _index.md"
                )
    return failures


def check_ontology(root: Path) -> list[str]:
    """(b) Every note_type used in dossier/desk frontmatter is documented in §3."""
    failures: list[str] = []
    documented = ontology_note_types(root / "vault" / "CLAUDE.md")
    if not documented:
        failures.append("[ontology] could not parse any note_type rows from vault/CLAUDE.md §3")
        return failures
    scan_dirs = [root / "vault" / "research" / "dossiers", root / "vault" / "desk"]
    for d in scan_dirs:
        if not d.is_dir():
            continue  # desk/ may not exist everywhere; only USED values are asserted
        for md in sorted(d.rglob("*.md")):
            nt = frontmatter_note_type(md)
            if nt is None:
                continue  # missing note_type is a separate (pre-existing) gap, not ontology drift
            if nt not in documented:
                failures.append(
                    f"[ontology] {md.relative_to(root)} uses note_type '{nt}' "
                    f"which is missing from vault/CLAUDE.md §3 (documented: {sorted(documented)})"
                )
    return failures


def check_positions_retired(root: Path) -> list[str]:
    """(c) vault/positions/ stays empty or absent (retired to _archive/positions/)."""
    failures: list[str] = []
    positions = root / "vault" / "positions"
    if positions.is_dir():
        stray = [p for p in positions.rglob("*") if p.is_file()]
        for p in stray:
            failures.append(
                f"[positions-retired] {p.relative_to(root)} exists — vault/positions/ was retired "
                f"(PW-26); the canonical layer is vault/research/dossiers/, history is in vault/_archive/positions/"
            )
    return failures


def run_checks(root: Path) -> list[str]:
    failures: list[str] = []
    failures += check_index_counts(root)
    failures += check_ontology(root)
    failures += check_positions_retired(root)
    return failures


# ---------------------------------------------------------------- self-test --

_PASSING_CLAUDE = """\
# Vault Operating Manual

## 3. Note Types (the `note_type` ontology)

| `note_type` | Lives in | Purpose | Average length |
|---|---|---|---|
| `schema` | `CLAUDE.md` only | Rules. | 1 |
| `raw` | `mentors/<slug>/raw/` | Sources. | 1 |
| `atomic` | `mentors/<slug>/atomic/` | Principles. | 1 |
| `dossier` | `research/dossiers/<TICKER>.md` | Canonical carrier. | 1 |
| `index` | `mentors/<slug>/_index.md` | TOC. | 1 |

## 4. Next section
"""

_PASSING_INDEX = """\
---
note_type: index
mentor: test-mentor
last_updated: 2026-07-03
status: draft
---

# Test Mentor — Index

Structure-only. Counts live in `_system/vault.base`. Every 20 new atomic notes, re-curate.
"""

_FAILING_INDEX = """\
---
note_type: index
mentor: test-mentor
---

## Status

As of 9 Jun 2026: **272 raw** notes ingested, **2 atomic** principles distilled.
"""

_PASSING_DOSSIER = """\
---
note_type: dossier
ticker: TEST
---

# Test dossier
"""

_FAILING_DOSSIER = """\
---
note_type: bogus-type
ticker: TEST
---

# Undocumented note_type
"""


def _mk(root: Path, rel: str, content: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def self_test() -> int:
    ok = True

    def expect(cond: bool, label: str) -> None:
        nonlocal ok
        print(("  PASS  " if cond else "  FAIL  ") + label)
        if not cond:
            ok = False

    with tempfile.TemporaryDirectory(prefix="check_vault_docs_test_") as td:
        root = Path(td)

        # --- green fixture: everything as PW-26 left the real vault ---
        _mk(root, "vault/CLAUDE.md", _PASSING_CLAUDE)
        _mk(root, "vault/mentors/test-mentor/_index.md", _PASSING_INDEX)
        _mk(root, "vault/research/dossiers/TEST.md", _PASSING_DOSSIER)
        (root / "vault" / "positions").mkdir(parents=True)  # empty dir is fine
        failures = run_checks(root)
        expect(failures == [], f"green fixture yields no failures (got {failures})")

        # --- (a) count drift is caught ---
        _mk(root, "vault/mentors/test-mentor/_index.md", _FAILING_INDEX)
        failures = run_checks(root)
        expect(any("[count-drift]" in f for f in failures), "hardcoded '272 raw' count is caught")
        _mk(root, "vault/mentors/test-mentor/_index.md", _PASSING_INDEX)

        # --- (b) undocumented note_type is caught; missing note_type is NOT ---
        _mk(root, "vault/research/dossiers/BOGUS.md", _FAILING_DOSSIER)
        failures = run_checks(root)
        expect(any("[ontology]" in f for f in failures), "undocumented note_type 'bogus-type' is caught")
        (root / "vault/research/dossiers/BOGUS.md").unlink()
        _mk(root, "vault/research/dossiers/NOFM.md", "# no frontmatter at all\n")
        failures = run_checks(root)
        expect(failures == [], "a dossier with NO note_type does not fail the ontology check")

        # --- (c) resurrected positions/ file is caught ---
        _mk(root, "vault/positions/ZOMBIE.md", "---\nnote_type: position\n---\n")
        failures = run_checks(root)
        expect(any("[positions-retired]" in f for f in failures), "a file re-appearing in vault/positions/ is caught")

    print("\nself-test:", "GREEN" if ok else "RED")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--test", action="store_true", help="run the self-contained fixture self-test")
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="repo root (default: inferred from script path)")
    args = ap.parse_args()

    if args.test:
        return self_test()

    failures = run_checks(args.root)
    if failures:
        print(f"check_vault_docs: {len(failures)} failure(s) against {args.root}")
        for f in failures:
            print("  " + f)
        return 1
    print(f"check_vault_docs: OK — mentor _index count-free, ontology complete, positions/ retired ({args.root})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
