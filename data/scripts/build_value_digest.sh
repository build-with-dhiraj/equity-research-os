#!/bin/bash
# =============================================================================
# build_value_digest.sh — the value-digest sequence, DEGRADE-SAFE, standalone.
#
# Runs the Phase-1 value-loop pipeline end to end and (re)writes the digest:
#
#     84_fetch_fundamentals_timeseries.py   (multi-period vitals + erosion_flag)
#  -> 85_compute_dislocation.py             (join price+grade+vitals+events -> signals)
#  -> 87_build_digest.py                    (inverted-loudness DIGEST.md + ledger)
#  -> send_digest_email.mjs                 (PW-11: BEST-EFFORT email of DIGEST.md, only if
#                                            DIGEST_EMAIL=1; never fails the build)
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
#   1  87 did not complete cleanly: EITHER a maker!=checker self-check failure (digest written but
#      flagged) OR an uncaught exception (digest NOT written — python also exits 1 for a crash).
#      The runner tells the two apart by whether DIGEST.md's mtime actually moved, and says so.
#   2  87 could not build at all (no signals state; run 85 first)
#   (84/85 non-zero exits are logged but do NOT by themselves fail this runner — the digest
#    is rebuilt from the last good state; the pipeline degrades loudly, never silently.)
#   (The PW-11 email stage is BEST-EFFORT: DIGEST_EMAIL=1 gates it, default OFF; a scope-missing or
#    send failure is logged but NEVER changes this runner's exit code — the digest file always lands.)
# =============================================================================
set -uo pipefail   # NOT -e: we want every stage to run and be logged, then key on 87.

REPO_ROOT="/Users/Dhiraj/dev/invest"
PY="${PY:-${REPO_ROOT}/.venv/bin/python}"   # overridable so the NOT-WRITTEN path can be exercised
SCRIPTS="${REPO_ROOT}/data/scripts"
STATE_DIR="${REPO_ROOT}/data/state"
LOG="${STATE_DIR}/value_digest.cron.log"
DIGEST_MD="${REPO_ROOT}/DIGEST.md"
# Node for the best-effort email sender. Resolve robustly (LaunchAgents have a bare PATH):
# env NODE_BIN wins; else the common Homebrew path; else whatever `command -v node` finds.
NODE_BIN="${NODE_BIN:-/opt/homebrew/bin/node}"
if [ ! -x "${NODE_BIN}" ]; then NODE_BIN="$(command -v node 2>/dev/null || echo node)"; fi
EMAIL_SENDER="${REPO_ROOT}/tools/sheets-bridge/send_digest_email.mjs"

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
# (0) Unified fundamentals pull — one yfinance hit per ticker (PW-23).
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/fetch_fundamentals.py" --pull --universe conv3-held >> "${LOG}" 2>&1
PULL=$?
if [ "${PULL}" -eq 0 ]; then
  log "[stage 0] fetch_fundamentals pull OK (cache + fundamentals_dynamic.json)"
else
  log "[stage 0] fetch_fundamentals pull exit=${PULL} — 84 may re-fetch per ticker"
fi

# ---------------------------------------------------------------------------
# (1) 84 — refresh the fundamentals time-series (vitals + trends + erosion_flag).
#     Degrade-safe: a failure is logged; 85 falls back to the last good timeseries.
# ---------------------------------------------------------------------------
"${PY}" "${SCRIPTS}/84_fetch_fundamentals_timeseries.py" --use-cache >> "${LOG}" 2>&1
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
#     The exit code alone LIES: python exits 1 both for a self-check flag (digest written) and for
#     an uncaught exception (digest NOT written). So we key "was it written?" on DIGEST.md's mtime —
#     the only ground truth — and on failure we ECHO the builder's real output instead of burying it.
# ponytail: `stat -f` is BSD/macOS; this repo is macOS-only (paths are hardcoded to /Users/Dhiraj).
mtime_of() { [ -f "$1" ] && stat -f %m "$1" 2>/dev/null || echo 0; }
DIGEST_MTIME_BEFORE=$(mtime_of "${DIGEST_MD}")

BUILD_OUT="$(mktemp -t value_digest_87)"
"${PY}" "${SCRIPTS}/87_build_digest.py" > "${BUILD_OUT}" 2>&1
DIGEST=$?
cat "${BUILD_OUT}" >> "${LOG}"

if [ "$(mtime_of "${DIGEST_MD}")" != "${DIGEST_MTIME_BEFORE}" ] && [ -s "${DIGEST_MD}" ]; then
  DIGEST_WRITTEN=1
else
  DIGEST_WRITTEN=0
fi

if [ "${DIGEST_WRITTEN}" -eq 1 ]; then
  if [ "${DIGEST}" -eq 0 ]; then
    log "[stage 3] 87 build-digest exit=0 — DIGEST.md WRITTEN (self-check clean)"
  else
    log "[stage 3] 87 build-digest exit=${DIGEST} — DIGEST.md WRITTEN but SELF-CHECK FLAGGED (see digest footer)"
  fi
else
  log "[stage 3] 87 build-digest exit=${DIGEST} — ⛔ DIGEST.md NOT WRITTEN. It is STALE (last written $(date -r "${DIGEST_MTIME_BEFORE}" '+%Y-%m-%d %H:%M:%S' 2>/dev/null || echo never)). Builder's last output:"
  sed 's/^/  | /' < "${BUILD_OUT}" | tail -n 20 >&2
fi
rm -f "${BUILD_OUT}"

# ---------------------------------------------------------------------------
# (4) EMAIL DELIVERY (PW-11) — BEST-EFFORT, behind env DIGEST_EMAIL=1 (default OFF in code).
#     The value-digest's delivery surface (founder decision) is a plain-text email of DIGEST.md to
#     dhiraj.defi@gmail.com. This runs ONLY when DIGEST_EMAIL=1 (the founder/EM flips it in the
#     LaunchAgent plist AFTER running the one-time Gmail consent: `cd tools/sheets-bridge && node
#     auth.js`). Email is BEST-EFFORT: a scope-missing (exit 3) or send failure (exit 4) is LOGGED
#     but NEVER changes the runner's exit code — the DIGEST.md file has already landed. The digest
#     stays READ-ONLY / ZERO-consult; this only DELIVERS it.
#     Only attempt a send if 87 actually produced/updated a digest (exit 0 or 1 = written+flagged).
# ---------------------------------------------------------------------------
if [ "${DIGEST_EMAIL:-0}" = "1" ]; then
  # Gate on "did 87 actually write?", NOT on its exit code — otherwise a crashed build mails
  # yesterday's stale digest and reports success.
  if [ "${DIGEST_WRITTEN}" -eq 1 ]; then
    MAIL_OUT="$(mktemp -t value_digest_mail)"
    "${NODE_BIN}" "${EMAIL_SENDER}" "${DIGEST_MD}" > "${MAIL_OUT}" 2>&1
    MAIL=$?
    cat "${MAIL_OUT}" >> "${LOG}"
    case "${MAIL}" in
      0) log "[stage 4] email sent to ${DIGEST_EMAIL_TO:-dhiraj.defi@gmail.com} (DIGEST_EMAIL=1)" ;;
      3) log "[stage 4] email SKIPPED — GMAIL SCOPE MISSING. Run: cd tools/sheets-bridge && node auth.js (best-effort; the digest itself was written)" ;;
      *) log "[stage 4] email FAILED exit=${MAIL} (best-effort; the digest itself WAS written). Sender said:"
         sed 's/^/  | /' < "${MAIL_OUT}" | tail -n 10 >&2 ;;
    esac
    rm -f "${MAIL_OUT}"
  else
    log "[stage 4] email skipped — 87 wrote NO digest this run; refusing to mail a stale DIGEST.md"
  fi
else
  log "[stage 4] email OFF (set DIGEST_EMAIL=1 in the plist to deliver; requires one-time Gmail consent)"
fi

if [ "${DIGEST_WRITTEN}" -eq 1 ]; then
  log "[done] DIGEST.md REBUILT (84=${FETCH} 85=${DISLOC} 87=${DIGEST}) at ${DIGEST_MD}"
else
  log "[done] ⛔ DIGEST.md NOT REBUILT — it is STALE (84=${FETCH} 85=${DISLOC} 87=${DIGEST}). See the builder output above / ${LOG}"
fi
# The runner's exit code stays keyed on 87 ONLY (email is best-effort and never fails the build).
exit "${DIGEST}"
