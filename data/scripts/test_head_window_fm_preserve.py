#!/usr/bin/env python3
"""Head-window write must NEVER drop a pre-existing frontmatter key.

WHY THIS EXISTS
---------------
apply_head_window_grade rebuilds the WHOLE frontmatter block from the flat
dossier_fm.parse_frontmatter() dict plus a fixed key template, so any key that
dict cannot round-trip used to be silently deleted on write:

  * inline lists (`aliases: [ZOMATO]`) — parse_frontmatter skips `[...]` values
    outright, so the key never reached the writer (ETERNAL.md lost its alias);
  * multi-line list blocks (`tags:`) — flattened to an empty scalar, items gone
    (only the hardcoded `kill_criteria` was rescued);
  * `cites_principles` — unconditionally rebuilt from the caller's `cites` list,
    which on the L1 / IV-regrade path comes from a live brain consult that
    frequently returns []; 161 dossiers were wiped to zero principles even though
    vault/CLAUDE.md requires >=1.

This test writes a THROWAWAY dossier in a tempdir, points the loader at it, and
asserts a full apply_grade() round-trip loses nothing. The real vault is never
read or written: dossier_fm.DOSSIER_DIR is repointed, and the at-grade vitals
snapshot (the only other writer + the only network call) is stubbed out.

Run:  .venv/bin/python data/scripts/test_head_window_fm_preserve.py
      (exit 0 = nothing dropped; exit 1 = a key was lost)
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

import re  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402

import dossier_fm  # noqa: E402
import apply_head_window_grade as ahwg  # noqa: E402

DOSSIER = """---
note_type: dossier
ticker: TESTCO
company: Test Company Ltd
aliases: [ZOMATO]
yfinance_symbol: ETERNAL.NS
sector: Platform
verdict: WATCH
conviction_level: 2
intrinsic_value_low: 111
intrinsic_value_high: 222
sell: 333
tags:
  - equity/india
  - platform
kill_criteria:
  - "Take-rate compression below 3%"
  - "Founder exit"
cites_principles:
  - "[[circle-of-competence]]"
  - "[[margin-of-safety]]"
---

# Test Company Ltd

## One-line thesis

Old thesis line that will be replaced by the grade.

## Business

Frozen research prose below the head window.
"""

GRADE = {
    "ticker": "TESTCO",
    "company": "Test Company Ltd",
    "brain_model": "platform",
    "understanding": "adequate",
    "conviction_level": 3,
    "verdict": "COMPOUND",
    "iv_low": 100,
    "iv_base": 150,
    "iv_high": 200,
    "margin_of_safety_pct": 12.0,
    "required_mos_pct": 30,
    "buy_below": 105,
    "sell_target": 200,
    "current_price": 132.0,
    "clears_bar": False,
    "cites_principles": [],          # the wipe trigger: consult returned nothing
    "one_line_thesis": "A throwaway thesis long enough to clear validation.",
}


def _top_level_keys(text: str) -> set[str]:
    """Unindented `key:` names in the first frontmatter block. Deliberately a
    LOCAL scan, not the writer's own helper — the oracle must not be the code
    under test, or the test passes by sharing the writer's blind spots."""
    fm = re.match(r"---\n(.*?)\n---", text, re.S).group(1)
    return set(re.findall(r"^([^\s:#][^:]*?)\s*:", fm, re.M))


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        fp = tmp / "TESTCO.md"
        fp.write_text(DOSSIER, encoding="utf-8")

        # Repoint the loader at the tempdir and neutralise the only other writer /
        # network call, so the REAL vault is untouched by this test.
        real_dir = dossier_fm.DOSSIER_DIR
        dossier_fm.DOSSIER_DIR = tmp
        ahwg._snapshot_at_grade_vitals = lambda ticker, grade: None
        try:
            assert dossier_fm.DOSSIER_DIR != real_dir, "tempdir repoint failed"
            ahwg.apply_grade(GRADE, strict_slugs=False)
        finally:
            dossier_fm.DOSSIER_DIR = real_dir

        after = fp.read_text(encoding="utf-8")

    before_keys = _top_level_keys(DOSSIER)
    after_keys = _top_level_keys(after)
    # The three legacy IV keys are deliberately deleted by _merge_fm().
    lost = before_keys - after_keys - set(dossier_fm.LEGACY_IV_FM_KEYS)
    assert not lost, f"frontmatter keys DROPPED by the head-window write: {sorted(lost)}"

    assert "aliases: [ZOMATO]" in after, "inline list `aliases` lost its value"
    assert "- equity/india" in after and "- platform" in after, "tags items lost"
    assert "Take-rate compression below 3%" in after, "kill_criteria items lost"
    assert "[[circle-of-competence]]" in after and "[[margin-of-safety]]" in after, (
        "cites_principles WIPED by an empty consult result")
    # The intentional deletions must still happen.
    for legacy in dossier_fm.LEGACY_IV_FM_KEYS:
        assert f"\n{legacy}:" not in after, f"legacy key {legacy} resurrected"

    print(f"PASS — head-window write preserved all {len(before_keys)} frontmatter "
          f"keys (minus the 3 intentional legacy-IV deletions).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
