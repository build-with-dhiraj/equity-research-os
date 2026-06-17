---
note_type: index
title: "Canon layer (academic / technical methods)"
source_layer: academic-canon
last_updated: 2026-06-17
status: draft
---

# Canon — academic / technical methods (NON-BINDING)

This tree holds **labeled, separately-scoped academic and technical methods** — the technique a PhD/MBA-grade analyst masters (e.g. Damodaran on valuation and financial-firm valuation, Mauboussin on competitive advantage and base rates, Porter's Five Forces, forensic-accounting red-flag patterns). Canon is **a tool, not a voice**: how to value a bank, how to size a position, how to spot an earnings-quality red flag — extracted as a reusable METHOD.

**These notes are NON-BINDING, down-weighted, and labeled.** Charlie Munger & Warren Buffett (`vault/mentors/`) remain the binding CIO **by construction**:

- The default consult corpus is `binding` (`32_consult_brain.py --corpus binding`), which filters this tree out at retrieval entirely. The stock-onboarding pipeline calls with no `--corpus` flag, so it never sees these notes.
- When explicitly blended (`--corpus blended`), every note in this tree carries a per-layer RRF down-weight (`canon` ×0.5) — the lowest weight — so on a tie a binding Munger/Buffett note always ranks first.
- Each atomic is stamped `source_layer: academic-canon`, `source_origin`, `analyst_role` (forensic | valuation | moat | capital-allocation | behavioral | banks), and `canon_weight`, and is distilled as a **reusable METHOD**, never a verbatim reproduction.

## Layout

```
vault/canon/<source>/{atomic,raw}/
```

Mirrors the `mentors/<slug>/{atomic,raw}/` shape. `atomic` = distilled one-method principle notes; `raw` = immutable captured source.

## Rules

- Themes are constrained to the **canonical 11 theme MOCs** in `vault/CLAUDE.md` §9. No new themes.
- Distill the reusable **method**, don't dump the source (flat-indexing once dropped Recall 0.975→0.925). One method per atomic.
- Never reproduce more than a short fair-use quote from a copyrighted source; extract the technique, not the text.
- Canon is technique, not temperament — it informs *how* to value/check, never *whether* to buy. The binding CIO and the v2 inversion gate remain the arbiter.

*(Scaffolding only — no content ingested yet. See Phase 2 of the external-canon plan.)*
