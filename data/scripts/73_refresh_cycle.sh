#!/bin/bash
# =============================================================================
# 73_refresh_cycle.sh — Phase-5 WRAPPER for the News & Results Refresh Loop.
#
# Drives one full cycle: kill-switch → token guard → build-sweep-universe →
# detect → orchestrate → publish → verify → token accounting → value-digest →
# dashboard-drift audit (read-only, PW-6). It is the single entry point the
# LaunchAgent (com.invest.news-refresh) invokes once per day at 10:00.
#
# The sweep universe is re-derived from the LIVE Action Dashboard (~241 names) at the start
# of every cycle (stage 1b), so a newly-onboarded dashboard row auto-joins the sweep with no
# manual step. That build is READ-ONLY on the dashboard and degrade-safe (keeps the last good
# manifest on a failed read; the cycle still runs).
#
# ---------------------------------------------------------------------------
# WRITE SAFETY — read this before flipping anything ON.
#   This wrapper makes NO dossier or Sheet writes by DEFAULT. Two flags gate writes,
#   both OFF unless explicitly exported:
#
#     REFRESH_APPLY   (unset|0  = DRY-RUN, default)  → when 1, passes --apply to 71 so L1
#                                head-window edits are written. STILL never touches the Sheet.
#     PUBLISH_SHEET   (unset|0  = dry-run, default)  → when set, 75 attempts the GATED live
#                                Sheet write (gid-guarded; never the LOCKED dashboard).
#
#   With BOTH unset (the shipped default), 71 runs in dry-run and 75 only prints rows —
#   zero dossier edits, zero Sheet calls. The LaunchAgent leaves both UNSET.
#
#   71 NEVER receives --apply-sheet from this wrapper (Sheet "Why" propagation stays a
#   separate, explicit human action). The LOCKED 🎯 Action Dashboard is never written.
# ---------------------------------------------------------------------------
# EXIT CODES
#   0  cycle ran; stop condition evaluated
#      (last_status = done | stale-input | incomplete | paused | budget-exhausted)
#   3  token budget exhausted (pre-check tripped) — cycle aborted before any work
#   (any non-zero from a stage is logged but the rollup keys final status on 72 + freshness)
#
#   last_status semantics (data/state/news_refresh.last_status):
#     done         clean AND fresh — 72 stop condition satisfied, news input fresh.
#     stale-input  72's freshness gate wrote data/state/DEGRADED (dump stale/missing/malformed).
#                  NOT a verify bug — the loop had no fresh news to reason over (make-it-real
#                  safety signal). Distinct from `incomplete`.
#     degraded     a SANCTIONED sheet-write stage failed (stage 4 publish 75 exit≠0, or the
#                  stage 3c re-rank 82 exit≠0). The cycle is NOT aborted (degrade-safe) but the
#                  status must never lie `done` when a sanctioned write to the sheet failed
#                  (e.g. dead OAuth on publish). Reason persisted to news_refresh.sheet_write_fail.
#     incomplete   a real 72 stop-condition failure (pending L2 / schema / recall / board / …).
#     paused       kill-switch active (loop-pause-all in STATE.md).
#     budget-exhausted  token budget spent before any work (exit 3).
#   HEARTBEAT (data/state/news_refresh.last_success): ISO ts written ONLY on a `done` cycle.
# =============================================================================
set -uo pipefail   # NOT -e: we want every stage to run and be logged, then roll up.

REPO_ROOT="/Users/Dhiraj/dev/invest"
PY="${REPO_ROOT}/.venv/bin/python"
SCRIPTS="${REPO_ROOT}/data/scripts"

# Resolve an absolute `node` for 75's headless Sheets writer. Under launchd PATH is minimal,
# so a bare `node` would not resolve; 75 honours the NODE_BIN env override. Prefer a node on
# PATH, else fall back to the common Homebrew / /usr/local locations.
if command -v node >/dev/null 2>&1; then
  export NODE_BIN="$(command -v node)"
elif [ -x /opt/homebrew/bin/node ]; then
  export NODE_BIN="/opt/homebrew/bin/node"
elif [ -x /usr/local/bin/node ]; then
  export NODE_BIN="/usr/local/bin/node"
fi
STATE_DIR="${REPO_ROOT}/data/state"
LOG="${STATE_DIR}/news_refresh.cron.log"
STATUS_FILE="${STATE_DIR}/news_refresh.last_status"
STATE_MD="${REPO_ROOT}/STATE.md"
TRIPPED="${STATE_DIR}/token_budget.json.tripped"
# DEGRADED flag: written by 72's freshness gate (stage 5) when the primary news dump is
# stale/missing/malformed. The rollup reads it to set status=stale-input (distinct from a real
# verify failure) and to withhold the last_success heartbeat. LAST_SUCCESS is the heartbeat a
# later watchdog reads — written ONLY on a clean AND fresh cycle.
DEGRADED_FLAG="${STATE_DIR}/DEGRADED"
LAST_SUCCESS_FILE="${STATE_DIR}/news_refresh.last_success"
# Sheet-write-fail reason file: written by the rollup when a SANCTIONED sheet-write stage
# (stage 4 publish 75, stage 3c re-rank 82) exits non-zero. Distinct from the DEGRADED
# (stale-input) flag — a failed sanctioned write is NOT a stale input. The heartbeat watchdog
# reads last_status=="degraded" and surfaces this reason. Cleared at the START of each cycle.
SHEET_WRITE_FAIL_FILE="${STATE_DIR}/news_refresh.sheet_write_fail"
# Dashboard-drift marker + report (PW-6): the read-only whole-board drift auditor (81) runs at the
# TERMINAL stage 6d (after ALL sheet writes + token accounting) and writes its report JSON here. If
# 81 finds GATING drift (its classes 1/2/5 — cell≠dossier / verdict-word / rank inversion), the
# stage writes the DRIFT_MARKER file the heartbeat's dashboard-drift probe reads. This marker is
# DELIBERATELY SEPARATE from DEGRADED/SHEET_WRITE_FAIL — 81 must NEVER flip last_status by itself
# (it is pure observability; a drift is a data-hygiene alert, not a loop stop-condition). Both are
# cleared at the START of each cycle so THIS run's audit alone decides them.
DASHBOARD_DRIFT_MARKER="${STATE_DIR}/news_refresh.dashboard_drift"
DASHBOARD_CONSISTENCY_REPORT="${STATE_DIR}/dashboard_consistency_report.json"
# Brain-reverted marker (PW-7): written by stage 3b when a post-L1 index rebuild drops
# Recall@10 below the HARD floor and the pre-rebuild LanceDB backup is restored. Its PRESENCE
# means the LIVE brain is the LAST-GOOD index, NOT this cycle's rebuild — a degraded rebuild
# was caught and rolled back instead of being served. The heartbeat's brain-reverted probe reads
# it. Like DEGRADED / dashboard-drift it is CLEARED at cycle start so only THIS run's rebuild
# decides it. Distinct from DEGRADED (stale INPUT) — this is a degraded OUTPUT (bad rebuild).
BRAIN_REVERTED_MARKER="${STATE_DIR}/news_refresh.brain_reverted"
# Rerank-corrupt marker (PW-37): written by 82 when _auto_revert fails after a re-rank
# write anomaly — LOCKED sheet may be mid-corruption. NOT cleared at cycle start;
# operator must manually restore + clear before re-rank resumes. 73 stage-3c refuses
# re-rank while present; heartbeat probe (i) alarms.
RERANK_CORRUPT_MARKER="${STATE_DIR}/news_refresh.rerank_corrupt"

CEILING="${REFRESH_TOKEN_CEILING:-200000}"

mkdir -p "${STATE_DIR}"

# --- tiny log-rotate at start: truncate if > 1MB (mirrors keeping the cron log bounded) ---
if [ -f "${LOG}" ]; then
  SIZE=$(wc -c < "${LOG}" 2>/dev/null | tr -d ' ')
  if [ -n "${SIZE}" ] && [ "${SIZE}" -gt 1048576 ]; then
    : > "${LOG}"
    echo "$(date '+%Y-%m-%d %H:%M:%S') [rotate] cron log exceeded 1MB — truncated" >> "${LOG}"
  fi
fi

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "${LOG}"; }
set_status() { echo "$1" > "${STATUS_FILE}"; }

log "=================================================================="
log "[start] 73_refresh_cycle  apply=${REFRESH_APPLY:-0}  publish_sheet=${PUBLISH_SHEET:-0}  ceiling=${CEILING}"

# ---------------------------------------------------------------------------
# (0) KILL-SWITCH pre-check — an ACTIVE bare `loop-pause-all` line in STATE.md.
#     Reuse 71's loop_paused() so the wrapper and orchestrator agree byte-for-byte
#     on what "active" means (not in a comment, not in a code fence).
# ---------------------------------------------------------------------------
PAUSED=$("${PY}" - "${STATE_MD}" <<'PYEOF'
import sys
from pathlib import Path
sys.path.insert(0, "/Users/Dhiraj/dev/invest/data/scripts")
from importlib import import_module
mod = import_module("71_refresh_orchestrator")
print("1" if mod.loop_paused(Path(sys.argv[1])) else "0")
PYEOF
)
if [ "${PAUSED}" = "1" ]; then
  log "[stage 0] KILL-SWITCH ACTIVE (loop-pause-all) — PAUSED no-op, exit 0"
  set_status "paused"
  log "[done] last_status=paused"
  exit 0
fi
log "[stage 0] kill-switch clear (loop RUNNING)"

# ---------------------------------------------------------------------------
# (1) TOKEN GUARD pre — abort BEFORE any consult/edit if today's budget is spent.
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/74_token_guard.py" --phase pre --ceiling "${CEILING}" >> "${LOG}" 2>&1
GUARD_PRE=$?
log "[stage 1] 74 token-guard pre exit=${GUARD_PRE}"
if [ "${GUARD_PRE}" -ne 0 ]; then
  log "[stage 1] token budget exhausted — aborting cycle (no detect/orchestrate). see ${TRIPPED}"
  set_status "budget-exhausted"
  log "[done] last_status=budget-exhausted"
  exit 3
fi

# --- DEGRADED flag lifecycle: clear ANY stale flag at the START of a real cycle ---------------
# We only reach here once past BOTH early-exits (kill-switch, token budget), i.e. we are
# committed to running the full detect→…→verify pipeline. Clearing the flag now means THIS
# cycle's freshness verdict is decided solely by 72's freshness gate at stage 5 (which re-writes
# the flag iff the just-fetched dump is still stale) — a past-stale flag can never perpetually
# wedge the loop into stale-input once the input recovers. (72 also clears on fresh; this is the
# belt-and-braces reset that also covers the case where 72 crashes before its own gate runs.)
rm -f "${DEGRADED_FLAG}" 2>/dev/null && log "[stage 1] cleared stale DEGRADED flag (fresh cycle; 72 will re-set it iff input still stale)" || true
# Same lifecycle for the sheet-write-fail reason: clear it now so THIS cycle's rollup decides it
# solely from this run's stage-4/3c exit codes — a past sheet-write failure never perpetually
# wedges the watchdog into "sheet-write-failed" once the write path recovers.
rm -f "${SHEET_WRITE_FAIL_FILE}" 2>/dev/null || true
# Same lifecycle for the dashboard-drift marker (PW-6): clear it now so THIS cycle's stage-6d 81
# audit alone decides it — a past drift never perpetually wedges the drift probe once the board is
# reconciled. (Only the MARKER is cleared here; the report JSON is overwritten in place by 81.)
rm -f "${DASHBOARD_DRIFT_MARKER}" 2>/dev/null || true
# Same lifecycle for the brain-reverted marker (PW-7): clear it now so THIS cycle's stage-3b
# rebuild alone decides it — a past revert never perpetually wedges the brain-reverted probe once
# a later rebuild is healthy again.
rm -f "${BRAIN_REVERTED_MARKER}" 2>/dev/null || true

# ---------------------------------------------------------------------------
# (1b) BUILD SWEEP UNIVERSE — re-derive the FULL Action Dashboard (~241) from the LIVE
#      dashboard col B into data/manifests/dashboard_universe.json. This runs FIRST (before
#      detect/orchestrate/verify) so a newly-onboarded dashboard row auto-joins the sweep
#      THIS cycle. READ-ONLY on the dashboard — never writes a cell.
#
#      DEGRADE-SAFE: build_sweep_universe.py keeps the last good manifest and exits non-zero
#      if the live read fails (network/auth/empty). We log that but DO NOT abort the cycle —
#      detect→orchestrate→verify still run on the last good manifest (and sweep_tickers()
#      itself degrades dashboard→held→legacy). The universe can never silently shrink.
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/build_sweep_universe.py" >> "${LOG}" 2>&1
SWEEP_BUILD=$?
if [ "${SWEEP_BUILD}" -eq 0 ]; then
  log "[stage 1b] build_sweep_universe OK — dashboard_universe.json refreshed from live dashboard"
else
  log "[stage 1b] build_sweep_universe exit=${SWEEP_BUILD} (live read failed) — KEEPING last good manifest; cycle continues degrade-safe"
fi

# ---------------------------------------------------------------------------
# (1c) SHAREHOLDING (OPTIONAL, quarterly) — fetch FII/DII/promoter shareholding-DELTAS from
#      screener.in into an ownership dump, folded into the event index at the DETECT step below
#      via 70 --ownership-dump (source="indmoney:ownership", classified FILING/MATERIAL).
#
#      OFF BY DEFAULT (REFRESH_SHAREHOLDING unset): the daily cron stays L0-only / 0 network
#      beyond the news dump. Shareholding is filed QUARTERLY, so this only needs to run a few
#      times a year (set REFRESH_SHAREHOLDING=1 right after the SHP filing window). The 70
#      UNIQUE(ticker,event_date,dedup_key) makes a same-quarter re-run add 0 new rows, so it is
#      safe to leave on. DEGRADE-SAFE: a source outage / 404 / no-table is skipped+logged by
#      fetch_shareholding.py; a missing/empty dump is skipped by 70 --ownership-dump; either way
#      the cycle continues. NEVER fabricates a holding number (Phase-2 mandate).
# ---------------------------------------------------------------------------
SHP_DUMP="${STATE_DIR}/shareholding_dump.json"
OWNERSHIP_FLAG=""
if [ "${REFRESH_SHAREHOLDING:-0}" != "0" ] && [ -n "${REFRESH_SHAREHOLDING:-}" ]; then
  "${PY}" "${SCRIPTS}/fetch_shareholding.py" --out "${SHP_DUMP}" \
      --min-delta "${SHP_MIN_DELTA:-0.5}" --sleep "${SHP_SLEEP:-1.5}" >> "${LOG}" 2>&1
  SHP=$?
  log "[stage 1c] fetch_shareholding exit=${SHP} (screener.in ownership deltas -> ${SHP_DUMP})"
  if [ -f "${SHP_DUMP}" ]; then
    OWNERSHIP_FLAG="--ownership-dump ${SHP_DUMP}"
  fi
else
  log "[stage 1c] shareholding fetch SKIPPED (REFRESH_SHAREHOLDING unset; quarterly cadence)"
fi

# ---------------------------------------------------------------------------
# (1d) FETCH NEWS (make-it-real Phase 2) — pull REAL dated+cited corporate announcements from the
#      NSE corporate-announcements API into the PRIMARY news dump 70 ingests below. This is the
#      headless "FETCH" half the loop was missing: without it an unattended cron re-read a STALE
#      dump and reported "nothing material" whether or not anything happened. fetch_news.py is
#      stdlib-only, degrade-safe per-ticker/source, and NEVER fabricates a date/number/citation.
#
#      Runs UNCONDITIONALLY every cycle (unlike quarterly 1c) — news is the daily signal the loop
#      exists to watch. It sweeps the SAME universe (dashboard ∪ held) via sweep_tickers(), so it
#      auto-covers newly-onboarded rows. READ-ONLY on the dashboard (a public exchange API).
#
#      DEGRADE-SAFE, fetch to a TEMP file then PROMOTE only on success (the whole discipline):
#        * fetch_news.py exit codes: 0 = the run COMPLETED with at least one ticker fetched (incl. a
#          legit QUIET DAY, where the fetch succeeded but found 0 material — that is success). It
#          always writes a dump with a FRESH _meta.fetched_at. 4 = TOTAL FETCH FAILURE: EVERY
#          requested ticker failed to fetch for a network/parse reason (a total NSE outage/block) —
#          the dump it wrote is fresh-but-BLIND. Any other non-zero = the dump write itself raised.
#        * So we DO NOT let it overwrite the live dump directly. It writes to ${NEWS_DUMP}.tmp; we
#          PROMOTE (mv) to ${NEWS_DUMP} ONLY when it exits 0. On exit 4 (blind outage) OR any other
#          non-zero we KEEP the last good ${NEWS_DUMP} untouched, log, and continue — 70 then
#          re-ingests the last good dump (idempotent, 0 new rows). Because a blind-outage dump is
#          NOT promoted, the last-good ages in place; the time-based freshness gate (72, stage 5 /
#          the early freshness-only check) then correctly trips as the last-good ages past its 26h
#          ceiling -> stale-input + alert, never a silent "nothing material". 72 ALSO fails CLOSED
#          on a dump whose _meta records a total fetch failure (belt-and-braces), so even if such a
#          dump were ever the live one, the gate catches it regardless of its timestamp.
#
#      ~243-ticker wall-clock: at --sleep 1.5 this is ~6-8 min of politeness-throttled GETs; well
#      inside the daily cycle budget and deliberately gentle on the bot-hostile NSE source.
# ---------------------------------------------------------------------------
NEWS_DUMP="${STATE_DIR}/news_dump_auto.json"
NEWS_DUMP_TMP="${NEWS_DUMP}.tmp"
NEWS_TOTAL_FETCH_FAILURE_EXIT=4   # fetch_news.EXIT_TOTAL_FETCH_FAILURE (a BLIND dump — do NOT promote)
"${PY}" "${SCRIPTS}/fetch_news.py" --out "${NEWS_DUMP_TMP}" \
    --since-hours "${NEWS_SINCE_HOURS:-48}" --sleep "${NEWS_SLEEP:-1.5}" >> "${LOG}" 2>&1
NEWS_FETCH=$?
if [ "${NEWS_FETCH}" -eq 0 ] && [ -s "${NEWS_DUMP_TMP}" ]; then
  mv -f "${NEWS_DUMP_TMP}" "${NEWS_DUMP}"
  log "[stage 1d] fetch_news OK — NSE corporate-announcements -> ${NEWS_DUMP} (fresh primary dump promoted)"
elif [ "${NEWS_FETCH}" -eq "${NEWS_TOTAL_FETCH_FAILURE_EXIT}" ]; then
  # TOTAL FETCH FAILURE (blind outage): the tmp dump is fresh-but-blind. Do NOT promote it — keep the
  # last-good so the time-based freshness gate ages it out into stale-input, rather than serving a
  # fresh-timestamped empty dump that would read "nothing material".
  rm -f "${NEWS_DUMP_TMP}" 2>/dev/null
  log "[stage 1d] fetch_news exit=${NEWS_FETCH} TOTAL FETCH FAILURE (all requested tickers failed to fetch — blind NSE outage/block) — NOT promoting the blind tmp dump; KEEPING last good ${NEWS_DUMP}; freshness gate will age it into stale-input"
else
  rm -f "${NEWS_DUMP_TMP}" 2>/dev/null
  log "[stage 1d] fetch_news exit=${NEWS_FETCH} (dump-write error/other) — KEEPING last good ${NEWS_DUMP}; cycle continues degrade-safe"
fi

# ---------------------------------------------------------------------------
# (1e) GLOBAL SLEEVE NAV (PW-15) — AMFI fetch → cache → sanctioned global-tab publish.
#      Degrade-safe: global failure NEVER aborts the stock cycle. Live tab writes follow
#      PUBLISH_SHEET=1 (same gate as stage 4 / the live plist — no separate founder flag).
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/fetch_global_nav.py" >> "${LOG}" 2>&1
GLOBAL_FETCH=$?
log "[stage 1e] fetch_global_nav exit=${GLOBAL_FETCH} (-> ${STATE_DIR}/global_tab_nav.json)"

"${PY}" "${SCRIPTS}/publish_global_nav.py" >> "${LOG}" 2>&1
GLOBAL_PUBLISH=$?
log "[stage 1e] publish_global_nav exit=${GLOBAL_PUBLISH} (publish_sheet=${PUBLISH_SHEET:-0})"

# ---------------------------------------------------------------------------
# (2) DETECT — process the news dump into the event index (no live touch). We pass the freshly
#     fetched ${NEWS_DUMP} (stage 1d) as 70's PRIMARY POSITIONAL dump — 70 then tags its rows
#     with the dump's own _meta.source ('nseindia', via the USE_DUMP_META_SOURCE resolve) instead
#     of the legacy DEFAULT_DUMP (news_dump_mvp.json). Degrade-safe: if stage 1d kept a last-good
#     dump it re-ingests idempotently (0 new rows).
#     EXIT-CODE NOTE: 70's contract is that a PLAIN run (no --ownership-dump) with a MISSING primary
#     dump AND 0 rows ingested returns 2 (a hard "missing primary dump" error), NOT 0 — so a
#     first-ever run with no last-good dump logs DETECT=2. That non-zero is LOGGED only; the rollup
#     keys final status on 72 + the freshness gate, not on DETECT, so a missing dump surfaces as
#     stale-input (via the freshness gate), which is the correct signal. When the optional
#     shareholding step produced an --ownership-dump, a missing primary instead DEGRADES to 0 (the
#     run ingests whatever dumps are present). Either way the cycle continues.
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/70_detect_material_events.py" "${NEWS_DUMP}" ${OWNERSHIP_FLAG} >> "${LOG}" 2>&1
DETECT=$?
log "[stage 2] 70 detect exit=${DETECT} (primary=${NEWS_DUMP})${OWNERSHIP_FLAG:+ (+ownership dump)}"

# ---------------------------------------------------------------------------
# (2b) EARLY FRESHNESS GATE (must-fix 3) — evaluate news-input freshness BEFORE the write stages.
#      WHY: stages 3 (71 --apply), 3c (82 re-rank of the LOCKED dashboard) and 6b (autocommit)
#      all run BEFORE the full verify (stage 5). 71 has ZERO freshness awareness, so a stale/blind
#      input could apply an L1 + fire the guarded re-rank (WRITING the sheet) before the gate ever
#      ran. This lightweight check runs check_dump_freshness on the primary dump (no swept table /
#      schema / recall / IV / brain) and writes the DEGRADED flag iff the input is stale/blind
#      (clears it iff fresh). The write stages below are then gated on [ ! -f DEGRADED ].
#
#      ORDER MATTERS: the stage-1 clear already ran (fresh cycle resets any past flag); THIS check
#      re-writes the flag only if THIS cycle's input is stale. Stage 5's full 72 runs afterward for
#      status and is idempotent with this (it re-derives the same freshness verdict).
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/72_verify_refresh.py" --freshness-only >> "${LOG}" 2>&1
FRESH_ONLY=$?
if [ "${FRESH_ONLY}" -eq 0 ]; then
  log "[stage 2b] early freshness gate: FRESH (input trustworthy) — write stages may run if armed"
else
  log "[stage 2b] early freshness gate: STALE/BLIND (DEGRADED written) — SKIPPING apply / re-rank / autocommit this cycle"
fi

# ---------------------------------------------------------------------------
# (3) ORCHESTRATE — route events. apply gated by REFRESH_APPLY (default OFF = dry-run) AND by the
#     early freshness gate: on a STALE/BLIND input (DEGRADED present) we drop --apply so 71 makes
#     NO dossier write this cycle (it still runs dry-run to route/queue for the record). This is
#     the must-fix-3 write-path gate — no L1 edit on untrustworthy input. 71 NEVER gets
#     --apply-sheet from here.
# ---------------------------------------------------------------------------
APPLY_FLAG=""
if [ "${REFRESH_APPLY:-0}" != "0" ] && [ -n "${REFRESH_APPLY:-}" ]; then
  if [ ! -f "${DEGRADED_FLAG}" ]; then
    APPLY_FLAG="--apply"
  else
    log "[stage 3] REFRESH_APPLY set BUT DEGRADED flag present (stale/blind input) — running 71 in DRY-RUN (no --apply); no L1 write on untrustworthy input"
  fi
fi
# Capture the refresh_log line count BEFORE orchestrate so we can detect rows written by
# THIS run only (the log is append-only). This is the robust "≥1 L1 applied" signal below.
REFRESH_LOG_FILE="${STATE_DIR}/refresh_log.jsonl"
LOG_LINES_PRE=0
if [ -f "${REFRESH_LOG_FILE}" ]; then
  LOG_LINES_PRE=$(wc -l < "${REFRESH_LOG_FILE}" 2>/dev/null | tr -d ' ')
fi
"${PY}" "${SCRIPTS}/71_refresh_orchestrator.py" ${APPLY_FLAG} >> "${LOG}" 2>&1
ORCH=$?
log "[stage 3] 71 orchestrate (${APPLY_FLAG:-dry-run}) exit=${ORCH}"

# ---------------------------------------------------------------------------
# (3b) REINDEX + RECALL GATE (PW-7 canary hardening) — only when REFRESH_APPLY is on AND 71
#      actually applied ≥1 L1 head edit THIS run. An L1 head edit mutates a dossier's
#      one-line-thesis / head-window, which is embedded in the brain; we must rebuild the LanceDB
#      index and re-prove retrieval quality before publishing.
#
#      BEFORE PW-7 the rebuild was IN-PLACE and a recall drop only set SKIP_PUBLISH — the DEGRADED
#      index STAYED LIVE, serving the :8077 daemon a worse brain until the next healthy cycle. PW-7
#      makes the rebuild ATOMIC + REVERTIBLE and grades recall on a 3-band alarm:
#
#        BACKUP: cp -R the live LanceDB dir to a gitignored snapshot (vault/.lancedb.snapshot-<ts>)
#                BEFORE the rebuild. Restore = replace the dir with the snapshot -> byte-identical
#                last-good index (the restore test hashes before/after to prove it).
#
#        ALARM BAND (graded on the committed gold-set, recall_at_k):
#          recall >= 0.95  -> HEALTHY. publish proceeds. (unchanged publish floor)
#          0.93 <= r < 0.95-> WITHHOLD publish (SKIP_PUBLISH) — as before; new index kept, no revert.
#          0.90 <= r < 0.93-> WARN. log + write brain-reverted-band WARN marker; keep the new index
#                             (a warn is a heads-up, not a rollback); SKIP_PUBLISH. NO revert.
#          r < 0.90        -> HARD-FAIL. RESTORE the backup (last-good index goes back LIVE), log
#                             BRAIN-REVERTED, write the brain-reverted marker (heartbeat probe input);
#                             SKIP_PUBLISH. The degraded rebuild NEVER serves the daemon.
#          r == ERR (artifact unreadable) -> treated as HARD-FAIL (fail-closed): restore + revert.
#
#      Thresholds are deliberately BELOW the 0.95 publish floor: a 0.93–0.95 dip withholds publish
#      but is common enough (rank churn on a legit head edit) that reverting on it would thrash the
#      index; a <0.90 collapse is a genuinely broken rebuild that must not be served.
#
#      "≥1 L1 applied" SIGNAL (most reliable): 71 appends one JSON row per action to
#      refresh_log.jsonl. A REAL applied L1 row has status exactly "applied-L1" (the
#      dry-run variant is "applied-L1(dry-run)"). We inspect ONLY the rows 71 appended
#      this run (tail past LOG_LINES_PRE) and grep for that exact status. Belt-and-braces:
#      we also require REFRESH_APPLY to be on (so the reindex can only ever matter then).
#
#      NOTE ON THE RECALL ARTIFACT: 26_build_lancedb_index.py rebuilds the index but does
#      NOT itself emit data/manifests/recall-lancedb-after.json. That artifact (the same one
#      72_verify_refresh.py gates on) is produced by the obsidian-brain-eval `score` CLI
#      against the committed gold-set. So this stage runs BOTH: 26 (rebuild) then the eval
#      (regenerate the recall manifest), then reads recall_at_k from it.
# ---------------------------------------------------------------------------
REINDEX_DONE=0
SKIP_PUBLISH=0
APPLIED_L1_THIS_RUN=0
if [ -f "${REFRESH_LOG_FILE}" ]; then
  # New rows appended this run = everything past the pre-run line count.
  APPLIED_L1_THIS_RUN=$(tail -n "+$((LOG_LINES_PRE + 1))" "${REFRESH_LOG_FILE}" 2>/dev/null \
    | grep -c '"status": "applied-L1"' 2>/dev/null || true)
  APPLIED_L1_THIS_RUN=${APPLIED_L1_THIS_RUN:-0}
fi

if [ "${REFRESH_APPLY:-0}" != "0" ] && [ -n "${REFRESH_APPLY:-}" ] && [ "${APPLIED_L1_THIS_RUN}" -ge 1 ]; then
  log "[stage 3b] ${APPLIED_L1_THIS_RUN} L1 head edit(s) applied this run — reindexing brain"
  VAULT="${REPO_ROOT}/vault"
  LANCEDB="${VAULT}/.lancedb"
  SIDECAR="${LANCEDB}/.content_hashes.json"
  GOLD="${REPO_ROOT}/data/manifests/vault-gold.jsonl"
  RECALL_ARTIFACT="${REPO_ROOT}/data/manifests/recall-lancedb-after.json"

  # PW-7 (1): BACK UP the live index BEFORE the rebuild, so a degraded rebuild can be rolled back
  # to the byte-identical last-good index. The snapshot path is gitignored (vault/.lancedb.snapshot-*).
  # cp -R preserves the directory contents exactly; restore = swap the dir back.
  BACKUP="${VAULT}/.lancedb.snapshot-$(date '+%Y%m%d%H%M%S')"
  BACKED_UP=0
  if [ -d "${LANCEDB}" ]; then
    if cp -R "${LANCEDB}" "${BACKUP}" 2>>"${LOG}"; then
      BACKED_UP=1
      log "[stage 3b] backed up live index -> ${BACKUP} (pre-rebuild last-good)"
    else
      log "[stage 3b] WARNING: index backup FAILED — a bad rebuild cannot be reverted this cycle"
    fi
  fi

  "${PY}" "${SCRIPTS}/26_build_lancedb_index.py" --vault "${VAULT}" --db "${LANCEDB}" --sidecar "${SIDECAR}" >> "${LOG}" 2>&1
  REIDX=$?
  log "[stage 3b] 26 reindex exit=${REIDX}"

  # Regenerate the recall manifest via the obsidian-brain-eval score CLI (same artifact 72
  # gates on). Use the venv-absolute console script — under launchd PATH is minimal, so a
  # bare `obsidian-brain-eval` would not resolve.
  BRAIN_EVAL="${REPO_ROOT}/.venv/bin/obsidian-brain-eval"
  "${BRAIN_EVAL}" score --vault "${VAULT}" --gold "${GOLD}" --backend lancedb --db "${LANCEDB}" --k 10 --json-out "${RECALL_ARTIFACT}" >> "${LOG}" 2>&1
  EVAL=$?
  log "[stage 3b] obsidian-brain-eval score exit=${EVAL}"

  # Read recall_at_k.
  RECALL=$("${PY}" - "${RECALL_ARTIFACT}" <<'PYEOF'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
    print(f"{float(d.get('recall_at_k')):.4f}")
except Exception:
    print("ERR")
PYEOF
)
  REINDEX_DONE=1
  log "[stage 3b] Recall@10=${RECALL} (publish floor 0.95, warn 0.93, hard-fail/revert 0.90)"

  # Classify recall into the alarm band (see block header). BAND ∈ {healthy, withhold, warn, revert}.
  BAND=$("${PY}" -c "
import sys
r = '${RECALL}'
try:
    v = float(r)
except Exception:
    print('revert'); sys.exit()   # ERR -> fail-closed (revert)
if v >= 0.95: print('healthy')
elif v >= 0.93: print('withhold')
elif v >= 0.90: print('warn')
else: print('revert')
" 2>/dev/null || echo revert)

  case "${BAND}" in
    healthy)
      log "[stage 3b] Recall@10=${RECALL} >= 0.95 — brain healthy, proceeding to publish."
      ;;
    withhold)
      SKIP_PUBLISH=1
      log "[stage 3b] Recall@10=${RECALL} in [0.93,0.95) — below publish floor. WITHHOLD publish; new index kept, NO revert."
      ;;
    warn)
      SKIP_PUBLISH=1
      log "[stage 3b] Recall@10=${RECALL} in [0.90,0.93) — WARN. new index kept (no revert); withholding publish."
      printf 'brain-reverted WARN %s\nrecall_at_10=%s band=warn (>=0.90,<0.93) — new index kept, publish withheld, NO revert\n' \
        "$(date '+%Y-%m-%dT%H:%M:%S%z')" "${RECALL}" > "${BRAIN_REVERTED_MARKER}" 2>/dev/null || true
      ;;
    revert|*)
      SKIP_PUBLISH=1
      if [ "${BACKED_UP}" = "1" ]; then
        # Restore the byte-identical last-good index: remove the degraded rebuild, move the snapshot
        # back into place. rm -rf + mv (not cp) so the restored dir IS the backup, exactly.
        rm -rf "${LANCEDB}" 2>>"${LOG}"
        if mv "${BACKUP}" "${LANCEDB}" 2>>"${LOG}"; then
          BACKED_UP=0   # snapshot consumed by the restore
          log "[stage 3b] Recall@10=${RECALL} < 0.90 — HARD-FAIL. BRAIN-REVERTED: restored last-good index (byte-identical). Degraded rebuild NOT served."
        else
          log "[stage 3b] Recall@10=${RECALL} < 0.90 — HARD-FAIL but RESTORE FAILED (mv). Degraded index may still be live — MANUAL restore needed."
        fi
      else
        log "[stage 3b] Recall@10=${RECALL} < 0.90 — HARD-FAIL but NO backup to restore. Degraded index is live — publish withheld, MANUAL rebuild needed."
      fi
      printf 'brain-reverted %s\nrecall_at_10=%s band=revert (<0.90) — restored last-good index (backup_present=%s)\n' \
        "$(date '+%Y-%m-%dT%H:%M:%S%z')" "${RECALL}" "$([ "${BACKED_UP}" = "0" ] && echo yes || echo no)" \
        > "${BRAIN_REVERTED_MARKER}" 2>/dev/null || true
      ;;
  esac

  # Housekeeping: on a healthy/withhold/warn outcome the pre-rebuild snapshot is no longer the live
  # index — drop it (the revert branch already consumed it via mv). Keeps snapshots from piling up.
  [ "${BACKED_UP}" = "1" ] && rm -rf "${BACKUP}" 2>/dev/null || true
else
  log "[stage 3b] reindex skipped (apply=${REFRESH_APPLY:-0}, applied-L1-this-run=${APPLIED_L1_THIS_RUN})"
fi

# ---------------------------------------------------------------------------
# (3c) GUARDED WHOLE-SET RE-RANK — invoke 82_rerank_guard ONCE per cycle. This is the ONLY
#      place the loop drives the Stage-6 re-rank of the LOCKED dashboard, and it is the right
#      altitude: a whole-set re-rank runs once per cycle (NOT once per IV event — calling it
#      inside 71's per-ticker loop would re-rank N times). 82 self-gates on RERANK_AUTO (default
#      OFF → dry-run + assertions then STOP; =1 + clean → publish; =1 + abort → no write); we
#      check the SAME gate here too (belt-and-braces) so an OFF loop never even invokes 82, keeping
#      the cron a true no-op + 0 cost when OFF.
#
#      ALL of these must hold to invoke 82 (else skip + log):
#        RERANK_AUTO=1               — the supervised toggle (DEFAULT OFF; never set in the plist).
#        APPLIED_L1_THIS_RUN >= 1    — an IV/L1 re-grade actually changed a dossier this cycle
#                                      (no point re-ranking on a no-op cycle; same signal 3b/6b use).
#        SKIP_PUBLISH != 1           — brain healthy post-reindex (a degraded brain must NEVER
#                                      trigger a publish/re-rank).
#        ! -f DEGRADED               — news input FRESH (must-fix 3). A stale/blind input must NEVER
#                                      drive a re-rank of the LOCKED dashboard. (82 ALSO refuses on
#                                      a present DEGRADED flag as belt-and-braces; we gate here too
#                                      so the guard is never even invoked on stale input.) With
#                                      APPLY gated too (stage 3), APPLIED_L1_THIS_RUN is already 0 on
#                                      a stale cycle, but this explicit gate makes the invariant
#                                      obvious and independent of that coupling.
#
#      DEGRADE-SAFE: 82 returns non-zero on ABORT (e.g. a carried-cell mismatch vs the dossier
#      oracle). The cycle LOGS the exit code and CONTINUES — it never crashes, never aborts the
#      script (set -uo pipefail, NOT -e), never leaves a half-written sheet (82 does its own
#      3-tab backup + dry-run-diff + pre/post carried-cell oracle + programmatic auto-revert).
#      The rollup (stages 5/6) still runs regardless of 82's exit.
# ---------------------------------------------------------------------------
if [ "${RERANK_AUTO:-0}" != "0" ] && [ -n "${RERANK_AUTO:-}" ] && [ "${APPLIED_L1_THIS_RUN}" -ge 1 ] && [ "${SKIP_PUBLISH}" != "1" ] && [ ! -f "${DEGRADED_FLAG}" ] && [ ! -f "${RERANK_CORRUPT_MARKER}" ]; then
  log "[stage 3c] RERANK_AUTO=1 + ${APPLIED_L1_THIS_RUN} L1 applied + brain healthy + input fresh — invoking 82_rerank_guard --tag headwindow"
  RERANK_AUTO="${RERANK_AUTO}" "${PY}" "${SCRIPTS}/82_rerank_guard.py" --tag headwindow >> "${LOG}" 2>&1
  RERANK=$?
  log "[stage 3c] 82 rerank-guard exit=${RERANK} (0=published/dry-run-ok, non-zero=aborted-or-reverted; cycle continues degrade-safe)"
else
  log "[stage 3c] re-rank skipped (RERANK_AUTO=${RERANK_AUTO:-0}, applied-L1-this-run=${APPLIED_L1_THIS_RUN}, skip_publish=${SKIP_PUBLISH}, degraded=$([ -f "${DEGRADED_FLAG}" ] && echo yes || echo no), rerank_corrupt=$([ -f "${RERANK_CORRUPT_MARKER}" ] && echo yes || echo no))"
fi

# ---------------------------------------------------------------------------
# (4) PUBLISH — Refresh Log tab. dry-run unless PUBLISH_SHEET is set (gid-guarded).
#     SKIPPED if stage 3b found a degraded brain (Recall < 0.95) after an L1 apply.
# ---------------------------------------------------------------------------
if [ "${SKIP_PUBLISH}" = "1" ]; then
  PUBLISH=0
  log "[stage 4] 75 publish SKIPPED (brain degraded post-reindex; not publishing this cycle)"
else
"${PY}" "${SCRIPTS}/75_publish_refresh_log.py" >> "${LOG}" 2>&1
PUBLISH=$?
log "[stage 4] 75 publish ($([ -n "${PUBLISH_SHEET:-}" ] && [ "${PUBLISH_SHEET:-0}" != "0" ] && echo live || echo dry-run)) exit=${PUBLISH}"
fi

# ---------------------------------------------------------------------------
# (5) VERIFY — independent checker; boolean stop condition via exit code (0=done/1=incomplete).
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/72_verify_refresh.py" >> "${LOG}" 2>&1
VERIFY=$?
log "[stage 5] 72 verify exit=${VERIFY}  (0=done / 1=incomplete)"

# ---------------------------------------------------------------------------
# (6) TOKEN GUARD post — account this cycle's consults into today's accumulator.
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/74_token_guard.py" --phase post --ceiling "${CEILING}" >> "${LOG}" 2>&1
GUARD_POST=$?
log "[stage 6] 74 token-guard post exit=${GUARD_POST}"

# ---------------------------------------------------------------------------
# (6b) AUTO-COMMIT — ZERO-TOUCH GitHub sync of the L1 head-window edits.
#      Fires ONLY when this run actually applied >=1 L1 head edit (same signal
#      stage 3b used) AND the post-reindex brain stayed healthy (SKIP_PUBLISH=0)
#      AND the news input was FRESH ([ ! -f DEGRADED ], must-fix 3) — we never
#      commit/push dossier edits produced from a stale/blind input. (On a stale
#      cycle APPLIED_L1_THIS_RUN is already 0 because stage 3's --apply was gated,
#      so 76 would not fire anyway; the explicit DEGRADED gate makes the
#      write-path invariant self-evident.) 76 stages ONLY dossiers, runs the
#      graded-field safety assert, branches/commits/pushes, opens a PR, and
#      enables GitHub-native auto-merge (merges when brain-gate CI is green).
#      Fire-and-forget: never blocks the loop; its exit code is logged, not gated.
# ---------------------------------------------------------------------------
if [ "${APPLIED_L1_THIS_RUN}" -ge 1 ] && [ "${SKIP_PUBLISH}" != "1" ] && [ ! -f "${DEGRADED_FLAG}" ]; then
  bash "${SCRIPTS}/76_autocommit_refresh.sh" >> "${LOG}" 2>&1
  AUTOCOMMIT=$?
  log "[stage 6b] 76 autocommit exit=${AUTOCOMMIT} (0=noop/ok, 1=safety-abort, 2=auth, 3=git/PR)"
else
  log "[stage 6b] autocommit skipped (applied-L1-this-run=${APPLIED_L1_THIS_RUN}, skip_publish=${SKIP_PUBLISH}, degraded=$([ -f "${DEGRADED_FLAG}" ] && echo yes || echo no))"
fi

# ---------------------------------------------------------------------------
# (6c) VALUE-DIGEST — refresh the inverted-loudness DIGEST.md (Phase-1 value loop).
#      Runs the 84 -> 85 -> 87 sequence: multi-period vitals + erosion_flag, then the
#      dislocation/value-trap/erosion classifier, then the digest + opportunity-cost ledger.
#
#      This runs UNCONDITIONALLY every cycle (unlike the L1-gated stages above) because the
#      digest is a price-AWARE surface: a dislocation can appear purely because the price
#      crossed buy_below, with NO L1/event and NO grade change this run — so it must recompute
#      even on an otherwise-quiet cycle. It piggybacks the fresh event_index (stage 2 detect)
#      for the governance-RED section.
#
#      CHEAP + SAFE by construction (see build_value_digest.sh / 84 / 85 / 87 invariants):
#        * READ-ONLY on the LOCKED Action Dashboard — 84/85/87 write ONLY their own state files
#          + DIGEST.md + value_digest.jsonl. NO sheets/drive MCP, NO 71/80/82 write path, NO
#          dossier edits. IV stays earning-power-only (this plane never feeds 80_estimate_iv).
#        * price-only fetches (yfinance) + arithmetic — ZERO brain consults, so it never eats
#          the token budget and needs no token-guard gating.
#      DEGRADE-SAFE: wrapped so ANY failure is logged and the cycle CONTINUES to the rollup —
#      a digest-build failure must never break the refresh cycle or its status. Fire-and-forget:
#      the exit code is logged, never gated. (Kept AFTER the token-guard post accounting so the
#      digest's price fetches are outside the consult budget, and its own exit can't perturb it.)
# ---------------------------------------------------------------------------
bash "${SCRIPTS}/build_value_digest.sh" >> "${LOG}" 2>&1
VALUE_DIGEST=$?
log "[stage 6c] build_value_digest exit=${VALUE_DIGEST} (0=digest written, 1=self-check flag OR builder crash, 2=no-signals; cycle continues degrade-safe). Whether DIGEST.md was ACTUALLY written is stated by the wrapper's own '[stage 3]/[done]' lines just above — read those, not this exit code."

# ---------------------------------------------------------------------------
# (6d) DASHBOARD DRIFT AUDIT (PW-6) — run 81_audit_dashboard_consistency's FAST path (citations
#      SKIPPED) READ-ONLY over the LIVE board and write its report JSON. 81 INDEPENDENTLY re-derives
#      what every col-N cell / verdict-word / rank-position / freshness SHOULD be from the current
#      dossiers + event index and reports every drift. It WRITES NOTHING to the dashboard or any
#      dossier — the ONLY artifact it produces is the report JSON under data/state.
#
#      PLACEMENT — deliberately the TERMINAL stage, AFTER 6c and AFTER every sheet-write path
#      (stage 4 publish 75, stage 3c re-rank 82) and the token accounting: a read-only observability
#      probe must NEVER be able to delay or perturb a sheet write. Running it last guarantees the
#      audit reflects the FINAL post-write board state and can only ever add read-only latency to an
#      already-finished cycle.
#
#      DEGRADE-SAFE + STATUS-NEUTRAL (both load-bearing):
#        * 81 crashing / raising / being unable to read the live grid NEVER aborts the cycle
#          (set -uo pipefail, NOT -e) and NEVER flips last_status. Its exit code is LOGGED, not gated.
#        * 81 exit semantics: 0 = clean (no gating drift); 1 = GATING drift found (its classes 1/2/5
#          — cell≠dossier render / verdict-word mismatch / rank inversion); 2 = OPERATIONAL failure
#          (could not read the live grid — NOT a drift verdict). We write the DASHBOARD_DRIFT_MARKER
#          ONLY on exit 1 (real drift). Exit 2 (or any other non-1 non-0) is logged but writes NO
#          marker — an unreadable grid is a read failure, not board drift, and must not raise a false
#          drift alert. The marker is what the heartbeat's dashboard-drift probe fires on.
#        * The report's REPORT-ONLY classes 8/9/10 (placeholder leak / verdict-token contradiction /
#          published-row grade-completeness) are SURFACED in the JSON but do NOT gate 81's exit and
#          so never set the marker — their publish-blocking escalation is DEFERRED to PW-25 (the
#          founder decision on col-D semantics). They are visible for review, not alerting, for now.
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/81_audit_dashboard_consistency.py" --json-out "${DASHBOARD_CONSISTENCY_REPORT}" >> "${LOG}" 2>&1
AUDIT81=$?
if [ "${AUDIT81}" -eq 1 ]; then
  # GATING drift (81 classes 1/2/5) — record the marker for the heartbeat dashboard-drift probe.
  printf 'dashboard-drift %s\nreason: 81 audit found gating drift (classes 1/2/5) — see %s\nwritten_by: 73_refresh_cycle.sh stage 6d\n' \
    "$(date '+%Y-%m-%dT%H:%M:%S%z')" "${DASHBOARD_CONSISTENCY_REPORT}" > "${DASHBOARD_DRIFT_MARKER}" 2>/dev/null || true
  log "[stage 6d] 81 drift-audit exit=1 — GATING drift found; wrote drift marker ${DASHBOARD_DRIFT_MARKER} (last_status UNAFFECTED; report ${DASHBOARD_CONSISTENCY_REPORT})"
elif [ "${AUDIT81}" -eq 0 ]; then
  log "[stage 6d] 81 drift-audit exit=0 — board CLEAN (no gating drift); no marker (report ${DASHBOARD_CONSISTENCY_REPORT})"
else
  log "[stage 6d] 81 drift-audit exit=${AUDIT81} — could NOT audit (e.g. unreadable live grid) or non-drift error; NO drift marker written (a read failure is not board drift); cycle continues degrade-safe"
fi

# ---------------------------------------------------------------------------
# (7) ROLLUP — final status keyed on 72's stop condition AND input freshness.
#
#   72's freshness gate (stage 5) writes ${DEGRADED_FLAG} iff the primary news dump was
#   stale/missing/malformed THIS cycle. We read that flag here to distinguish a STALE-INPUT run
#   (the loop ran but had no fresh news to reason over — a make-it-real safety signal) from a
#   genuine verify failure. Both are non-`done`, but they mean different things and a later
#   watchdog / the user must be able to tell them apart:
#
#     done         VERIFY==0 AND no DEGRADED flag AND no sheet-write failure — clean, fresh,
#                                                     stop condition satisfied, sanctioned writes OK.
#     stale-input  DEGRADED flag present            — input not fresh; 72 failed CLOSED. NOT a
#                                                     verify bug. (Takes precedence: a stale input
#                                                     makes any "pass" untrustworthy, and VERIFY is
#                                                     forced non-zero in this case anyway. Note a
#                                                     stale cycle already gated the write stages OFF,
#                                                     so publish/re-rank ran dry-run/skip = exit 0.)
#     degraded     a SANCTIONED sheet-write stage failed (stage 4 publish ${PUBLISH}!=0, or the
#                                                     stage 3c re-rank ${RERANK}!=0). The cycle is
#                                                     degrade-safe (never aborted) but must NOT lie
#                                                     `done` when a sanctioned write to the sheet
#                                                     failed. Checked AFTER stale-input, BEFORE done.
#     incomplete   VERIFY!=0 AND none of the above  — a real stop-condition failure (pending L2,
#                                                     schema, recall, board, etc.).
#
#   last_success (the heartbeat a later watchdog reads) is written ONLY on a fully-clean cycle:
#   VERIFY==0 AND no DEGRADED flag AND no sheet-write failure. Nowhere else — a stale-input,
#   degraded, or incomplete cycle must NOT advance the heartbeat, so a wedged/blind/write-broken
#   loop is detectable by a staleness check on the file.
# ---------------------------------------------------------------------------
# SANCTIONED sheet-write failure signal: stage 4 publish (75) OR stage 3c re-rank (82) exited
# non-zero. ${RERANK} is only set when stage 3c actually ran (default to 0 when it was skipped,
# under set -u). A dead-OAuth publish exits 2 (75 REFUSED); a reverted/aborted re-rank exits
# non-zero from 82. Either means a sanctioned write to the sheet did NOT succeed this cycle.
SHEET_WRITE_FAILED=0
SHEET_WRITE_FAIL_REASON=""
if [ "${PUBLISH}" -ne 0 ]; then
  SHEET_WRITE_FAILED=1
  SHEET_WRITE_FAIL_REASON="stage 4 publish (75) exit=${PUBLISH}"
fi
if [ "${RERANK:-0}" -ne 0 ]; then
  SHEET_WRITE_FAILED=1
  SHEET_WRITE_FAIL_REASON="${SHEET_WRITE_FAIL_REASON:+${SHEET_WRITE_FAIL_REASON}; }stage 3c re-rank (82) exit=${RERANK}"
fi

if [ -f "${DEGRADED_FLAG}" ]; then
  set_status "stale-input"
  log "[stage 7] DEGRADED flag present ($(head -n1 "${DEGRADED_FLAG}" 2>/dev/null)) — status=stale-input (input not fresh; NOT a verify failure)"
elif [ "${SHEET_WRITE_FAILED}" -eq 1 ]; then
  set_status "degraded"
  # Persist the reason for the heartbeat watchdog (reason + ts; mirrors the DEGRADED flag body).
  printf 'sheet-write-failed %s\nreason: %s\nwritten_by: 73_refresh_cycle.sh rollup\n' \
    "$(date '+%Y-%m-%dT%H:%M:%S%z')" "${SHEET_WRITE_FAIL_REASON}" > "${SHEET_WRITE_FAIL_FILE}" 2>/dev/null || true
  log "[stage 7] SANCTIONED sheet-write FAILED (${SHEET_WRITE_FAIL_REASON}) — status=degraded (cycle NOT aborted; status must not lie 'done')"
elif [ "${VERIFY}" -eq 0 ]; then
  set_status "done"
else
  set_status "incomplete"
fi

# Heartbeat: ONLY on a fully-clean cycle (VERIFY==0 AND no DEGRADED flag AND no sheet-write fail).
if [ "${VERIFY}" -eq 0 ] && [ ! -f "${DEGRADED_FLAG}" ] && [ "${SHEET_WRITE_FAILED}" -eq 0 ]; then
  date '+%Y-%m-%dT%H:%M:%S%z' > "${LAST_SUCCESS_FILE}"
  log "[stage 7] heartbeat written → ${LAST_SUCCESS_FILE} ($(cat "${LAST_SUCCESS_FILE}"))"
else
  log "[stage 7] heartbeat NOT written (verify=${VERIFY}, degraded=$([ -f "${DEGRADED_FLAG}" ] && echo yes || echo no), sheet_write_failed=${SHEET_WRITE_FAILED}) — last_success left unchanged"
fi

FINAL=$(cat "${STATUS_FILE}")
log "[done] last_status=${FINAL}  (detect=${DETECT} orch=${ORCH} publish=${PUBLISH} rerank=${RERANK:-n/a} verify=${VERIFY} guard_post=${GUARD_POST} value_digest=${VALUE_DIGEST} audit81=${AUDIT81:-n/a} drift=$([ -f "${DASHBOARD_DRIFT_MARKER}" ] && echo yes || echo no) sheet_write_failed=${SHEET_WRITE_FAILED})"
exit 0
