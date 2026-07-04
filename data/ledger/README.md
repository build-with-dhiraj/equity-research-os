# data/ledger/ — the DECISION LEDGER (PW-21)

This directory is the **regulatory backbone** for the SEBI Research-Analyst path.
The binding requirement: *"Why did the system advise X on date D?"* must be
answerable **off-machine, forever**. Every time the loop changes a graded field on
a held name, one immutable row is appended here recording the old value, the new
value, what triggered it, who applied it, and the exact code + corpus version that
produced it.

## The contract (why this dir is different from `data/state/`)

| Property        | `data/ledger/` (here)            | `data/state/` (cache)          |
|-----------------|----------------------------------|--------------------------------|
| git-tracked     | **YES** (this dir + the .jsonl)  | NO (gitignored)                |
| append-only     | **YES** — history never rewritten| n/a (rewritten every cycle)    |
| off-machine backup | **YES** (nightly, `backup_ledger.sh`) | NO (rebuildable/ephemeral) |
| purpose         | durable decision audit trail     | run-control scratch + caches   |

`data/state/` is the gitignored working cache (refresh_log.jsonl, pending_reviews/,
value_decisions.json, event_index.sqlite, …). It is regenerated/rewritten and is not
a system of record. **The ledger is the system of record for grade changes** — it is
tracked, append-only, and backed up so it survives a laptop wipe (the whole point of
PW-21).

## Files

- **`decision_ledger.jsonl`** — the live append-only ledger (seeded empty and
  git-TRACKED from day one; rows are appended in place). Written **only** by
  `data/scripts/decision_ledger.py::emit`, called from the two apply paths below.
  Never edit it by hand; never rewrite prior lines.
- **`_EXAMPLE.jsonl`** — a documented, real-shape example of every row kind (the schema
  is never just prose). The leading underscore marks it as a fixture, not live data.
- **`RESTORE.md`** — the restore drill: exact commands to reconstruct "what did the
  system say about `<TICKER>` on date D" from `decision_ledger.jsonl` + `event_index.sqlite`.

## Row schema (every field; all keys always present)

```jsonc
{
  "ts":               "2026-07-04T14:03:11+05:30", // IST ISO-8601 WITH +05:30 offset
  "ticker":           "IGI",                        // dashboard ticker (= dossier `ticker`)
  "field":            "verdict_v2",                 // the graded field that changed (enum below)
  "old":              "WATCH",                      // prior value (JSON scalar or null)
  "new":              "COMPOUND",                   // new value  (JSON scalar or null)
  "trigger_event_id": "IGI|2026-07-01|RESULTS|nseindia", // event provenance key, or null
  "actor":            "loop-L2",                    // WHO applied it (enum below)
  "code_sha":         "45537c9b…",                  // `git rev-parse HEAD` at write ("unknown" on fail)
  "corpus_hash":      "lancedb-manifest:4db0431d…"  // LanceDB index version fingerprint, or null
}
```

### `field` enum (the graded fields the loop may move + record)
`verdict` · `verdict_v2` · `conviction` · `iv_base` · `iv_low` · `iv_high` · `mos`
· `rank` · `buy_below` · `sell_target`

An **L1** refresh (`_apply_l1`) carries verdict/conviction/IV **unchanged**, so it
normally records **zero** rows — the ledger is driven by what *actually* changed, not
by the tier label. An **L2 IV/conviction/verdict re-grade** (`_apply_iv_regrade`)
records one row per field it moved. A **re-rank publish** records one `rank` row per
ticker whose rank moved.

### `actor` enum (WHO applied the change)
- `loop-L1` — `71_refresh_orchestrator.py` L1 one-line head refresh (`_apply_l1`).
- `loop-L2` — `71_refresh_orchestrator.py` L2 IV / conviction / verdict re-grade
  (`_apply_iv_regrade`, driven by `_handle_iv_event` ROUTE B).
- `rerank`  — `82_rerank_guard.py` guarded re-rank publish (`run_guard`, after the
  live write succeeds AND all post-write consistency checks pass).
- `human`   — a manual apply (e.g. an approved `pending_reviews/` proposal). Reserved
  for the human-gated path; the loop never writes `human`.

### `trigger_event_id` — the event-provenance key
Format: `ticker|event_date|event_type|source` (e.g. `IGI|2026-07-01|RESULTS|nseindia`).
This is a **composite key into the `event_index` `events` table**, not the sqlite
rowid. Reason: `SELECT * FROM events` (the loop's query, 71) never surfaces `rowid`,
and adding it would change that query contract (out of scope, wide blast radius). The
composite key is stable and joins back to the events row (see `RESTORE.md`). A
re-rank has **no single triggering event** (it is a consequence of prior graded
changes), so its rows carry `trigger_event_id: null`.

### `corpus_hash` — the brain/index version stamp
A cheap, stable fingerprint of the LanceDB index **version**: a sha256 of the
`vault/.lancedb/__manifest` directory listing (relative path + size + mtime of every
manifest file), prefixed `lancedb-manifest:`. It changes exactly when the index is
rebuilt/reindexed. We fingerprint the **manifest, not the full index** — the index
(`vault/.lancedb/`) is gitignored and rebuildable. Returns **null** (documented, not
an error) when the manifest is absent (e.g. a machine where the vault is not yet
indexed, such as a fresh git worktree).

## How autocommit interacts (staging the ledger in the loop's auto-PR)

`data/scripts/76_autocommit_refresh.sh` runs at the end of an armed loop cycle and
opens a zero-touch auto-PR. Its long-standing SAFETY ASSERT guards **dossiers**: no
graded frontmatter field may change on a staged `vault/research/dossiers/*.md` (an L1
edit must never move a grade). PW-21 adds the ledger to that same auto-PR via a
**separate, explicitly-scoped step**:

- The ledger is staged with its own pathspec (`data/ledger/*.jsonl`) and does **NOT**
  pass through the dossier graded-field assert. That assert exists to catch an L1 path
  illegitimately changing a dossier grade; the ledger, by contrast, is the *audit
  record of legitimate grade changes* and therefore legitimately contains graded-field
  names (`verdict`, `conviction`, …) as data. Running it through the dossier assert
  would be a category error (and would abort every cycle that recorded a real re-grade).
- The dossier assert itself is untouched and still fires on the dossier pathspec.

So a loop cycle that applied a re-grade or published a re-rank will carry both the
dossier head-window edit(s) **and** the new ledger row(s) in the same auto-PR, keeping
the tracked ledger in lock-step with the changes it records.

## Phase-2 migration candidates (NOT moved in this PR)

Several durable-but-untracked artifacts currently live in the gitignored
`data/state/` cache. They are **audit-relevant** and arguably belong under a tracked,
backed-up split like this one — but each has multiple readers, so moving them is a
separate change with real blast radius. Recorded here (with grep reader-counts under
`data/scripts/`, `2026-07-04`) as explicit phase-2 candidates; **left in place for
now**:

| Artifact (`data/state/…`)               | reader files in `data/scripts/` | note |
|-----------------------------------------|:---:|------|
| `refresh_log.jsonl`                      | 5   | highest blast radius; the loop's run log |
| `value_digest.jsonl`                     | 3   | value-digest timeseries |
| `fundamentals_at_grade.json`             | 3   | fundamentals snapshot at grade time |
| `board_contradiction_adjudication.json` | 0*  | *referenced by vault docs, not scripts |
| `value_decisions.json` (PW-11)           | 0*  | *created at runtime; opportunity-cost ledger |
| `event_index.sqlite`                     | —   | already **backed up** by `backup_ledger.sh` (not moved: it is the loop's live DB) |

`*` "0 readers in `data/scripts/`" means only vault/markdown docs reference them today;
a move would still need those references updated. Do **not** move any of these as part
of PW-21.
