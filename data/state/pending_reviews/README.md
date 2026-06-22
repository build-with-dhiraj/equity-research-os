# pending_reviews/ — L2 proposal queue (human-gated)

When `71_refresh_orchestrator.py` detects that a MATERIAL event would change a held
ticker's `verdict_v2`, `conviction_level`, or rank, it does **NOT** apply the change.
Instead it writes a proposal file here:

    data/state/pending_reviews/<TICKER>.json

The dossier head window is left **byte-identical**, the LOCKED Action Dashboard is never
re-ranked, and the Google Sheet is never touched. The proposal waits **indefinitely** for
one-click human approval (the safe default).

## Approval flow (out of scope for the orchestrator)

A human reviews `<TICKER>.json`, and if they approve, runs:

    .venv/bin/python data/scripts/apply_head_window_grade.py <approved-grade>.json

…followed by a whole-set re-rank. The orchestrator only ever *writes* proposals here.

## Schema (every field documented)

```jsonc
{
  "ticker": "TEST",                       // dossier ticker (matches frontmatter `ticker`)
  "detected_at": "2026-06-22T19:30:00",   // ISO timestamp the proposal was written
  "event": {                              // the MATERIAL event that triggered the proposal
    "date": "2026-06-21",                 //   event_date from the event index
    "type": "RESULTS",                    //   RESULTS | DEAL | FILING | GOVERNANCE
    "severity": "MATERIAL",               //   MATERIAL | RED
    "source": "indmoney",                 //   feed the event came from
    "url": null,                          //   dated source URL (may be null for INDmoney)
    "headline": "..."                     //   event headline (date stripped)
  },
  "current": {                            // the dossier's CURRENT graded state
    "verdict_v2": "AVOID",
    "conviction_level": 3,
    "rank": null                          //   rank is dashboard-derived; null if unknown
  },
  "proposed": {                           // what the refresh WOULD change it to
    "verdict_v2": "WATCH",
    "conviction_level": 4,
    "rank": null
  },
  "rationale": "...",                     // human-readable why, reconciled with the event
  "cites_principles": [                   // binding-vault slugs supporting the delta.
    "industry-context-matters"            //   MUST exist in 32_consult_brain output
  ],                                      //   (the checker fails fabricated citations)
  "status": "PENDING",                    // PENDING until a human approves/dismisses
  "head_patch": {                         // the EXACT head-window grade that WOULD be
    "...": "..."                          //   applied on approval — a full v2 grade dict
  }                                       //   consumable by apply_head_window_grade.py
}
```

A documented, real example is written by the orchestrator's forced test
(`71_refresh_orchestrator.py --test`) as `_EXAMPLE.json` so the schema is never
just prose. That `_EXAMPLE.json` is ignored by the approval flow (leading underscore).
