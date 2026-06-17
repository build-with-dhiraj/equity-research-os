---
note_type: index
title: "Perspectives layer (external-investor voices)"
source_layer: external-investor
last_updated: 2026-06-17
status: draft
---

# Perspectives — external-investor voices (NON-BINDING)

This tree holds **labeled, separately-scoped external-investor perspectives** — the voices of the world's best concentrated-quality investors (e.g. Nick Sleep / Nomad, Motilal Oswal QGLP, Li Lu, the Tambade brothers, credentialed Substack analysts). They are an **augmentation layer**, not the binding CIO.

**These notes are NON-BINDING, down-weighted, and labeled.** Charlie Munger & Warren Buffett (`vault/mentors/`) remain the binding CIO **by construction**:

- The default consult corpus is `binding` (`32_consult_brain.py --corpus binding`), which filters this tree out at retrieval entirely. The stock-onboarding pipeline calls with no `--corpus` flag, so it never sees these notes.
- When explicitly blended (`--corpus blended`), every note in this tree carries a per-layer RRF down-weight (`perspectives` ×0.7), so on a tie a binding Munger/Buffett note always ranks first.
- Each atomic is stamped `source_layer: external-investor` (or `substack-author`), `source_origin`, `analyst_role`, and `canon_weight`, and is distilled as a **labeled PERSPECTIVE** — opinion that talks its own book, valued for its *repeatable reasoning patterns*, never its buy calls.

## Layout

```
vault/perspectives/<author>/{atomic,raw}/
```

Mirrors the `mentors/<slug>/{atomic,raw}/` shape. `atomic` = distilled one-claim principle notes; `raw` = immutable captured source.

## Rules

- Themes are constrained to the **canonical 11 theme MOCs** in `vault/CLAUDE.md` §9. No new themes.
- Distill, don't dump (flat-indexing once dropped Recall 0.975→0.925). One claim per atomic.
- No fabricated quotes; never reproduce more than a short fair-use quote from a copyrighted source.
- Perspectives are **pitch-side** — labeled PERSPECTIVE and down-weighted so they augment, never override, the binding CIO and the v2 inversion gate.

*(Scaffolding only — no content ingested yet. See Phase 1 of the external-canon plan.)*
