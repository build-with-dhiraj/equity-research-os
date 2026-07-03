# DEPRECATED / FROZEN — 56-folder "democratic board" artifacts (PW-30, 2026-07-03)

**Do not treat anything in this directory as live.** These files are a **frozen
historical artifact**, retained under the PW-30 *deprecate-not-delete* decision for
provenance only.

## What this is

`democratic_decisions.json` (and the `votes/`, `*_facts.json`, `run_status.json`
siblings) are the output of the **full 56-folder keyword-alignment screen**:

- `data/scripts/run_democratic_board.py` runs `board_vote.cast_vote` once per
  director-folder × ticker. Each so-called "vote" is a **deterministic
  keyword-regex screen** (SELL/HOLD/DEFER/TRIM hit-counting) over the top-few
  atomics retrieved from inside that folder's vault `path_prefix`. It is **not**
  per-director reasoning or deliberation.
- `data/scripts/aggregate_democratic_votes.py` collapses those per-folder ballots
  into the consensus stored in `democratic_decisions.json`.

## Why it is frozen

- This 56-folder pipeline was **never wired into the daily loop, by design**, and
  is **scheduled by nothing**.
- It ran **once**: `democratic_decisions.json` is frozen at
  `as_of = 2026-06-20T02:26:45Z` (62 decisions, quorum 29).
- Both driver scripts now carry a `DEPRECATED as a scheduled mechanism` banner in
  their module docstrings (PW-30).

## What is live instead

The live board mechanism is the **cheap 3-folder keyword-alignment screen** in
`data/scripts/coln_director_panel.py`:

> Charlie Munger + Warren Buffett (fixed seats) + one model-matched perspective
> folder, where the third seat is gated by `MIN_DIRECTOR_NOTES` (a folder too thin
> to screen is skipped in favour of the next eligible perspective folder, else the
> screen runs as a 2-seat panel).

That screen is **advisory only** — it *flags* a col-N verdict-word contradiction for
human review; it never re-grades and never vetoes col-N publication.

## Rules

- **Do not modify `democratic_decisions.json`.** It is a fixed snapshot; leave it
  as-is for provenance.
- **Do not schedule or auto-invoke** `run_democratic_board.py` /
  `aggregate_democratic_votes.py`. They remain runnable for one-off manual
  reproduction only.
- If a fresh full-board pass is ever genuinely needed, run the two drivers by hand
  and treat the result as a new dated artifact — do not silently overwrite this one.
