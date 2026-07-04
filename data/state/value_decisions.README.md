# value_decisions.json — the founder's explicit per-ticker decision ledger (PW-11)

The value-digest (`87_build_digest.py`) reads this file so a name you have **already decided on**
stops re-firing ACT_NOW every single day. A decided name drops to a quiet one-liner in the
digest's **"✅ Decided — waiting on triggers"** tail, and returns LOUD only when:

* **price crosses BELOW** its recorded `buy_below_at_decision` trigger, OR
* the **dislocation deepens materially** — price falls a further **≥ 15%** below the
  decision-time buy-below level (the `DECISION_DEEPER_DROP` threshold in `87_build_digest.py`).

Until one of those fires, the digest does **not** re-litigate a settled call.

## Two decision sources (this file WINS)

The digest merges TWO sources into one decision map:

1. `data/state/board_contradiction_adjudication.json` — the 2026-06-26 board-contradiction
   adjudication snapshot (14 names, read via its `contradictions` list; `resolution` is the
   decision word, `buy_below` is a `₹`-prefixed string).
2. **this file** — `data/state/value_decisions.json` — your explicit, current, per-ticker calls.

On any ticker present in **both**, **`value_decisions.json` overrides** the board snapshot (it is
the newer, deliberate decision). So to change how the digest treats an adjudicated name, add it
here.

## This is READ-ONLY input to the digest

The digest never writes this file, never grades, never touches the LOCKED 🎯 Action Dashboard, and
never sends a trade. This file only changes what the digest chooses to shout about vs mute. You
maintain it by hand (or a future tool may append to it) — the digest just reads it.

## Gitignore

`data/state/` is entirely gitignored, so the **live** `value_decisions.json` stays local (like the
adjudication file and `refresh_log.jsonl`). This README and `value_decisions.EXAMPLE.json` are
force-tracked so the schema is documented in-repo (mirrors the `pending_reviews/` pattern).

## Schema (every field documented)

```jsonc
{
  // top-level: a map of TICKER -> decision record. '_'-prefixed keys are ignored (README pointers).
  "IGI": {
    "decision": "FOREVER",            // your call word (free text; e.g. FOREVER / WATCH /
                                      //   UPHOLD_AVOID / DECIDED / BOUGHT / PASS). Rendered verbatim.
    "date": "2026-07-04",             // when you decided (ISO date). Optional but recommended.
    "buy_below_at_decision": 410,     // the buy-below trigger AT decision time (₹, a number OR a
                                      //   "₹410"/"1,234" string — both parse). This is what a
                                      //   later price is compared against to decide loud vs quiet.
    "note": "already a core hold — only add on a real dislocation"  // one-line why (optional).
  },

  "INDIAMART": {
    "decision": "WATCH",
    "date": "2026-06-26",
    "buy_below_at_decision": 2125,
    "note": "good business, right price only below buy-below; do not re-ask daily"
  }
}
```

A documented, real example lives in `value_decisions.EXAMPLE.json` (ignored by the digest — the
loader skips the live filename only, and the example is a separate `.EXAMPLE.json` name).
