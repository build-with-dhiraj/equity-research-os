#!/bin/bash
# =============================================================================
# build_value_digest.sh — the value-digest sequence, DEGRADE-SAFE, standalone.
#
# Runs the Phase-1 value-loop pipeline end to end and (re)writes the digest:
#
#     84_fetch_fundamentals_timeseries.py   (multi-period vitals + erosion_flag)
#  -> 85_compute_dislocation.py             (join price+grade+vitals+events -> signals)
#  -> 87_build_digest.py                    (inverted-loudness DIGEST.md + ledger)
#
# This is the manual / on-demand mirror of the NEW stage 6c that 73_refresh_cycle.sh
# runs on the scheduled loop. It exists so the user can refresh DIGEST.md any time with
# ONE command without invoking the whole news-refresh cycle:
#
#     bash data/scripts/build_value_digest.sh
#     bash data/scripts/build_value_digest.sh --no-network   # offline (dossier-FM prices)
#
# (Equivalent to `87_build_digest.py --all`, which also chains 84 -> 85 -> 87. This
#  wrapper adds per-stage logging + degrade-safe isolation + an offline flag pass-through.)
#
# ---------------------------------------------------------------------------
# HARD INVARIANTS (identical to the scripts it drives)
#   * READ-ONLY on the LOCKED Action Dashboard. 84/85/87 write ONLY their own state
#     files (fundamentals_timeseries.json, dislocation_signals.json) + DIGEST.md +
#     value_digest.jsonl. NO sheets/drive MCP, NO 71/80/82 write path, NO dossier edits.
#   * IV stays earning-power-only + price-independent. This pipeline is price-AWARE (85
#     fetches live price) but lives in a SEPARATE plane — it never feeds 80_estimate_iv.
#   * CHEAP: price-only fetches (yfinance) + arithmetic. ZERO brain consults. Safe to run
#     as often as you like; it never spends the 200k/day token budget.
#   * DEGRADE-SAFE: each stage is isolated. A non-zero exit from 84 or 85 is LOGGED and the
#     pipeline CONTINUES — 87 rebuilds the digest from whatever state exists (and refuses to
#     write an EMPTY digest if 85 has never produced signals). One stage failing never
#     leaves a half-written digest and never crashes the caller.
#
# EXIT CODES
#   0  digest rebuilt (87 succeeded; self-check may still flag — see the digest footer)
#   1  87 reported a maker!=checker self-check failure (digest written but flagged)
#   2  87 could not build at all (no signals state; run 85 first)
#   (84/85 non-zero exits are logged but do NOT by themselves fail this runner — the digest
#    is rebuilt from the last good state; the pipeline degrades loudly, never silently.)
# =============================================================================
set -uo pipefail   # NOT -e: we want every stage to run and be logged, then key on 87.

REPO_ROOT="/Users/Dhiraj/dev/invest"
PY="${REPO_ROOT}/.venv/bin/python"
SCRIPTS="${REPO_ROOT}/data/scripts"
STATE_DIR="${REPO_ROOT}/data/state"
LOG="${STATE_DIR}/value_digest.cron.log"

mkdir -p "${STATE_DIR}"

# tiny log-rotate: truncate if > 1MB (mirrors 73's bounded cron log).
if [ -f "${LOG}" ]; then
  SIZE=$(wc -c < "${LOG}" 2>/dev/null | tr -d ' ')
  if [ -n "${SIZE}" ] && [ "${SIZE}" -gt 1048576 ]; then
    : > "${LOG}"
    echo "$(date '+%Y-%m-%d %H:%M:%S') [rotate] value-digest log exceeded 1MB — truncated" >> "${LOG}"
  fi
fi

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a "${LOG}"; }

# offline pass-through: `--no-network` / `--prices-from-fm` -> 85 uses dossier-FM prices.
NET_FLAG=""
for arg in "$@"; do
  case "$arg" in
    --no-network|--prices-from-fm) NET_FLAG="--no-network" ;;
  esac
done

log "=================================================================="
log "[start] build_value_digest  net_mode=${NET_FLAG:-yfinance}"

# ---------------------------------------------------------------------------
# (1) 84 — refresh the fundamentals time-series (vitals + trends + erosion_flag).
#     Degrade-safe: a failure is logged; 85 falls back to the last good timeseries.
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/84_fetch_fundamentals_timeseries.py" >> "${LOG}" 2>&1
FETCH=$?
if [ "${FETCH}" -eq 0 ]; then
  log "[stage 1] 84 fundamentals-timeseries OK"
else
  log "[stage 1] 84 exit=${FETCH} (fetch failed) — KEEPING last good timeseries; pipeline continues"
fi

# ---------------------------------------------------------------------------
# (2) 85 — recompute dislocation/value-trap/erosion signals into dislocation_signals.json.
#     Degrade-safe: a failure is logged; 87 rebuilds from the last good signals file.
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/85_compute_dislocation.py" ${NET_FLAG} >> "${LOG}" 2>&1
DISLOC=$?
if [ "${DISLOC}" -eq 0 ]; then
  log "[stage 2] 85 dislocation-signals OK"
else
  log "[stage 2] 85 exit=${DISLOC} (compute failed) — KEEPING last good signals; pipeline continues"
fi

# ---------------------------------------------------------------------------
# (3) 87 — assemble the inverted-loudness DIGEST.md + append the value_digest.jsonl ledger.
#     This is the stage the runner KEYS ON: its exit code is the runner's exit code.
#     87 refuses to write an empty digest (exit 2) if 85 has never produced signals.
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/87_build_digest.py" >> "${LOG}" 2>&1
DIGEST=$?
log "[stage 3] 87 build-digest exit=${DIGEST} (0=ok, 1=self-check-flagged, 2=no-signals-state)"

log "[done] value-digest rebuilt (84=${FETCH} 85=${DISLOC} 87=${DIGEST}); DIGEST.md at ${REPO_ROOT}/DIGEST.md"
exit "${DIGEST}"
