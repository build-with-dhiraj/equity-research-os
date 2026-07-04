# Positions — RETIRED (archived 2026-07-03, PW-26)

These notes (19 `<TICKER>.md` theses + the original folder README, preserved here as `_original-README.md`) were the vault's **originally-declared "pipeline integration layer"** — one `positions/<TICKER>.md` per holding, carrying a `cites_principles` array. They have been **retired to `_archive/`** and must **not** be updated.

## Why they were retired

Two independent audits (`vault/research/cto-cio-system-review-2026-07.md` #11, `vault/research/methodology-deep-dive-2026-07.md`) confirmed by hand:

1. **Never integrated — a silo with 0 inbound links.** All 20 notes had zero inbound backlinks (tool-verified: RELIANCE / TRENT / IKS / WAAREERTL each 0). Nothing in the live pipeline read or wrote them.
2. **Superseded v1 rubric.** Their frontmatter carries the dead v1 7-factor rubric (`f1_moat … f7_convergence`, `master_score`, `principles_score`) that the live v2 machinery replaced with verdict / conviction / IV / margin-of-safety grading.
3. **Stale and divergent.** Prices, `status: draft`, and citation slugs drifted from reality — e.g. `IGI.md` here shows `current_price: 360.95` and cites `[[seek-enduring-moats]]`, while the live `IGI` dossier shows `current_price: 373.0` and cites different slugs. Only 20 positions ever existed against 307 dossiers and ~243 dashboard rows.

## What replaced them (the real canonical layer)

The **grade + citation carrier is the dossier layer**: `vault/research/dossiers/<TICKER>.md` (`note_type: dossier`; path is the `DOSSIER_DIR` constant in `data/scripts/dossier_fm.py`). Each dossier's frontmatter carries the live `verdict` / `verdict_v2` / `conviction_level` / `intrinsic_value_estimate` / `margin_of_safety_pct` / `cites_principles`, and its head window (frontmatter + first ~4,000 chars) is the RAG-embedded, refresh-editable region. See `vault/CLAUDE.md` §3 (the `dossier` ontology row) and §10 (Integration).

## Rules for this archive

- **Do not update these files.** They are frozen for history only.
- **Do not re-link to them.** Any live grade/citation work happens in the dossier layer.
- Kept under version control (via `git mv`) so `git log --follow` reconstructs each note's history.
