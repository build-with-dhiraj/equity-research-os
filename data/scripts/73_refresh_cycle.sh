#!/bin/bash
# =============================================================================
# 73_refresh_cycle.sh — Phase-5 WRAPPER for the News & Results Refresh Loop.
#
# Drives one full cycle: kill-switch → token guard → detect → orchestrate →
# publish → verify → token accounting. It is the single entry point the
# LaunchAgent (com.invest.news-refresh) invokes once per day at 17:00.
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
#   0  cycle ran; stop condition evaluated (last_status = done|incomplete|paused)
#   3  token budget exhausted (pre-check tripped) — cycle aborted before any work
#   (any non-zero from a stage is logged but the rollup keys final status on 72)
# =============================================================================
set -uo pipefail   # NOT -e: we want every stage to run and be logged, then roll up.

REPO_ROOT="/Users/pw/invest"
PY="${REPO_ROOT}/.venv/bin/python"
SCRIPTS="${REPO_ROOT}/data/scripts"
STATE_DIR="${REPO_ROOT}/data/state"
LOG="${STATE_DIR}/news_refresh.cron.log"
STATUS_FILE="${STATE_DIR}/news_refresh.last_status"
STATE_MD="${REPO_ROOT}/STATE.md"
TRIPPED="${STATE_DIR}/token_budget.json.tripped"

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
sys.path.insert(0, "/Users/pw/invest/data/scripts")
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

# ---------------------------------------------------------------------------
# (2) DETECT — process the news dump into the event index (no live touch).
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/70_detect_material_events.py" >> "${LOG}" 2>&1
DETECT=$?
log "[stage 2] 70 detect exit=${DETECT}"

# ---------------------------------------------------------------------------
# (3) ORCHESTRATE — route events. apply gated by REFRESH_APPLY (default OFF = dry-run).
#     71 NEVER gets --apply-sheet from here.
# ---------------------------------------------------------------------------
APPLY_FLAG=""
if [ "${REFRESH_APPLY:-0}" != "0" ] && [ -n "${REFRESH_APPLY:-}" ]; then
  APPLY_FLAG="--apply"
fi
"${PY}" "${SCRIPTS}/71_refresh_orchestrator.py" ${APPLY_FLAG} >> "${LOG}" 2>&1
ORCH=$?
log "[stage 3] 71 orchestrate (${APPLY_FLAG:-dry-run}) exit=${ORCH}"

# ---------------------------------------------------------------------------
# (4) PUBLISH — Refresh Log tab. dry-run unless PUBLISH_SHEET is set (gid-guarded).
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/75_publish_refresh_log.py" >> "${LOG}" 2>&1
PUBLISH=$?
log "[stage 4] 75 publish ($([ -n "${PUBLISH_SHEET:-}" ] && [ "${PUBLISH_SHEET:-0}" != "0" ] && echo live || echo dry-run)) exit=${PUBLISH}"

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
# (7) ROLLUP — final status keyed on 72's stop condition.
# ---------------------------------------------------------------------------
if [ "${VERIFY}" -eq 0 ]; then
  set_status "done"
else
  set_status "incomplete"
fi
FINAL=$(cat "${STATUS_FILE}")
log "[done] last_status=${FINAL}  (detect=${DETECT} orch=${ORCH} publish=${PUBLISH} verify=${VERIFY} guard_post=${GUARD_POST})"
exit 0
