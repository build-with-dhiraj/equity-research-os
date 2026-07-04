# RESTORE drill — "What did the system say about X on date D?"

The SEBI-RA question this ledger exists to answer. This drill reconstructs, from
the ledger + the event index, the system's advised state for any ticker on any
past date, and the provenance of every change that produced it. Run it start to
finish at least once (it takes ~2 minutes) so the first real use is not the drill.

Inputs (both are in the nightly off-machine backup taken by `backup_ledger.sh`):

- `data/ledger/decision_ledger.jsonl` — append-only rows: every graded-field
  change (old → new, actor, trigger, code/corpus version). Git-tracked too, so
  GitHub history is a second, independent copy.
- `data/state/event_index.sqlite` — the `events` table with the detected
  material events (headline, severity, source, url, applied_state).

> After a machine loss: pull the repo (ledger comes with it) or copy both files
> back from the backup destination (`$BACKUP_DEST/ledger/` and
> `$BACKUP_DEST/event_index.sqlite`), then run the same commands.

---

## Step 1 — the advised state of `<TICKER>` as of date D

The state on date D is: **for each graded field, the `new` value of the LAST
ledger row at-or-before D** (rows are appended in time order; `ts` is IST ISO, so
string comparison is chronological).

```bash
TICKER=IGI
D=2026-07-04                      # end of day D, IST

jq -s --arg t "$TICKER" --arg d "${D}T23:59:59+05:30" '
  map(select(.ticker == $t and .ts <= $d))
  | sort_by(.ts)
  | group_by(.field)
  | map(last)
  | map({field, value: .new, as_of: .ts, actor, trigger_event_id})
' data/ledger/decision_ledger.jsonl
```

Output: one object per graded field the system had CHANGED by date D — the
verdict/conviction/IV/rank in force at close of D, each with the timestamp,
actor, and triggering event that put it there.

**Baseline note:** the ledger records *changes* from its go-live (2026-07,
PW-21) onward. A field never changed since go-live is not in the ledger; its
value on date D is the dossier frontmatter at the repo commit current on D:

```bash
git log -1 --before="${D}T23:59:59+05:30" --format=%H -- vault/research/dossiers/${TICKER}.md
git show <that-sha>:vault/research/dossiers/${TICKER}.md | head -40   # frontmatter block
```

(The ledger's `code_sha` on any row near D gives you the same anchor commit.)

## Step 2 — WHY: join each change back to its triggering event

`trigger_event_id` is the composite key `ticker|event_date|event_type|source`
into the `events` table (`null` for re-rank rows — a re-rank is a consequence of
prior graded changes, not one event).

```bash
# split a trigger_event_id and look up the event row(s):
sqlite3 -header -column data/state/event_index.sqlite "
  SELECT ticker, event_date, event_type, severity, source, url, headline, applied_state
  FROM events
  WHERE ticker='IGI' AND event_date='2026-07-01'
    AND event_type='RESULTS' AND source='nseindia';"
```

That returns the dated headline/source/url — the audit answer to *"advised on
what basis?"*. The row's `code_sha` (`git show <sha>` works in the repo) pins the
exact grading code, and `corpus_hash` pins the brain-index version consulted.

## Step 3 — the full decision history for the name (optional but persuasive)

```bash
jq -s --arg t "$TICKER" '
  map(select(.ticker == $t)) | sort_by(.ts)
  | map("\(.ts)  \(.field): \(.old) -> \(.new)  [\(.actor)]  \(.trigger_event_id // "-")")
  | .[]
' -r data/ledger/decision_ledger.jsonl
```

---

## Worked example (runnable against the tracked `_EXAMPLE.jsonl` fixture)

Question: *"What did the system say about IGI on 2026-07-04, and why?"*

```bash
jq -s '
  map(select(.ticker == "IGI" and .ts <= "2026-07-04T23:59:59+05:30"))
  | sort_by(.ts) | group_by(.field) | map(last)
  | map({field, value: .new, as_of: .ts, actor, trigger_event_id})
' data/ledger/_EXAMPLE.jsonl
```

Result:

```json
[
  { "field": "iv_base",    "value": 4200,       "as_of": "2026-07-04T14:03:11+05:30",
    "actor": "loop-L2",    "trigger_event_id": "IGI|2026-07-01|RESULTS|nseindia" },
  { "field": "verdict_v2", "value": "COMPOUND", "as_of": "2026-07-04T14:03:11+05:30",
    "actor": "loop-L2",    "trigger_event_id": "IGI|2026-07-01|RESULTS|nseindia" }
]
```

Reading: **on 2026-07-04 the system's advised word on IGI was COMPOUND with
iv_base ₹4,200**, set by the loop's L2 re-grade at 14:03 IST, triggered by the
NSE results event of 2026-07-01 (Step 2 on that composite key returns the
headline + URL), produced by code `45537c9b…` against brain index
`lancedb-manifest:4db0431d…`. Before that row, the last `old` value shows the
prior word (WATCH) — the ledger carries both sides of every change.

## Verifying ledger integrity (spot-check)

- Append-only: every line is standalone JSON; `jq -s 'length' decision_ledger.jsonl`
  equals `wc -l`. Any parse error means tampering/corruption — compare against
  the GitHub copy and the nightly backup.
- Cross-check a sample row's `code_sha` exists in repo history: `git cat-file -t <sha>`.
