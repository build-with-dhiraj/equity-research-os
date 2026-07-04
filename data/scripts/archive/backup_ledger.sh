#!/bin/bash
# =============================================================================
# backup_ledger.sh — nightly OFF-MACHINE backup of the decision-audit set (PW-21).
#
# WHAT IT BACKS UP (the minimum set that answers "why did you advise X on date D"
# after a total machine loss — see data/ledger/RESTORE.md for the drill):
#   1. data/ledger/                     — the append-only decision ledger (+docs)
#   2. data/state/event_index.sqlite    — event provenance (trigger_event_id joins
#                                         back to this; snapshotted via sqlite3
#                                         .backup for a consistent copy)
#   3. vault/.lancedb/__manifest/       — the LanceDB index VERSION manifest ONLY.
#      Deliberately NOT the full index: vault/.lancedb/ is rebuildable from the
#      vault sources (26_build_lancedb_index.py), so shipping GBs of re-derivable
#      vectors off-machine is waste; the small manifest is what corpus_hash
#      fingerprints, so a restored ledger row can still be verified against the
#      index version that produced it.
#
# DESTINATION — read from .secrets/backup-target.env (NOT committed; template at
# .secrets/backup-target.env.EXAMPLE):
#   BACKUP_DEST   required. rsync form: /abs/path | user@host:/path
#                 rclone form: remote:bucket/prefix   (set BACKUP_TOOL=rclone)
#   BACKUP_TOOL   optional: rsync (default) | rclone
#   plus any creds the tool needs (exported lines; see the template).
#
# IF THE ENV FILE IS MISSING -> exit 0 with a LOUD skip line. This is the
# authored-but-unarmed posture: the script + LaunchAgent template ship now; the
# founder creates the env file (and loads the plist) to arm it. A missing target
# must never fail the night's automation chain.
#
# EXIT CODES
#   0  success, or documented skip (no env file)
#   1  configured but a sync step FAILED (loud; investigate)
#   2  bad usage / env file present but BACKUP_DEST missing
#
# USAGE
#   backup_ledger.sh                 # real run (no-op skip until env exists)
#   backup_ledger.sh --env <file>    # override env-file path (used by --test)
#   backup_ledger.sh --test          # offline self-test: scratch dirs only,
#                                    # local rsync dest, NO network, NO real bucket
# =============================================================================
set -uo pipefail

# Self-locating repo root (same derivation as the Python siblings' SCRIPT_DIR.parent.parent):
# works identically from the main repo AND a git worktree. The LaunchAgent template invokes
# the main-repo copy by absolute path, so a real nightly run resolves /Users/Dhiraj/dev/invest.
_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${LEDGER_BACKUP_REPO_ROOT:-$(cd "${_SCRIPT_DIR}/../.." && pwd)}"
ENV_FILE="${REPO_ROOT}/.secrets/backup-target.env"
LEDGER_DIR="${REPO_ROOT}/data/ledger"
EVENT_INDEX="${REPO_ROOT}/data/state/event_index.sqlite"
LANCEDB_MANIFEST="${REPO_ROOT}/vault/.lancedb/__manifest"
LOG_PREFIX="[ledger-backup]"

# launchd runs with a minimal PATH; include the usual tool locations.
export PATH="/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin:${PATH:-}"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') ${LOG_PREFIX} $*"; }

# ---------------------------------------------------------------------------
# arg parse (tiny): --env <file> override; --test runs the offline self-test.
# ---------------------------------------------------------------------------
RUN_TEST=0
while [ $# -gt 0 ]; do
  case "$1" in
    --env)  ENV_FILE="${2:?--env needs a path}"; shift 2 ;;
    --test) RUN_TEST=1; shift ;;
    *) echo "usage: backup_ledger.sh [--env <file>] [--test]" >&2; exit 2 ;;
  esac
done

# ---------------------------------------------------------------------------
# The actual backup run (also exercised by --test against a local tmp dest).
# ---------------------------------------------------------------------------
run_backup() {
  # (a) no target configured -> LOUD skip, exit 0 (authored-but-unarmed posture).
  if [ ! -f "${ENV_FILE}" ]; then
    log "BACKUP SKIPPED — no target configured (founder: create .secrets/backup-target.env per the template .secrets/backup-target.env.EXAMPLE)"
    return 0
  fi

  # (b) load the env file (BACKUP_DEST + optional BACKUP_TOOL + creds exports).
  # shellcheck disable=SC1090
  . "${ENV_FILE}"
  if [ -z "${BACKUP_DEST:-}" ]; then
    log "FATAL: ${ENV_FILE} exists but BACKUP_DEST is not set — fix the env file (see .EXAMPLE)."
    return 2
  fi
  TOOL="${BACKUP_TOOL:-rsync}"
  case "${TOOL}" in rsync|rclone) : ;; *)
    log "FATAL: BACKUP_TOOL='${TOOL}' unsupported (rsync|rclone)."; return 2 ;;
  esac
  if ! command -v "${TOOL}" >/dev/null 2>&1; then
    log "FATAL: BACKUP_TOOL='${TOOL}' not found on PATH."
    return 1
  fi
  log "target=${BACKUP_DEST} tool=${TOOL}"

  # (c) stage a consistent snapshot dir: ledger + sqlite .backup + lancedb manifest.
  STAGE="$(mktemp -d "${TMPDIR:-/tmp}/ledger_backup_stage.XXXXXX")" || return 1
  trap 'rm -rf "${STAGE}"' RETURN

  # 1. the ledger dir (small, plain files) — the core payload; REQUIRED.
  if [ ! -d "${LEDGER_DIR}" ]; then
    log "FATAL: ${LEDGER_DIR} missing — nothing to back up (repo half-cloned?)."
    return 1
  fi
  mkdir -p "${STAGE}/ledger"
  cp -p "${LEDGER_DIR}"/* "${STAGE}/ledger/" 2>/dev/null || true

  # 2. event_index.sqlite via sqlite3 .backup (consistent even if a reader is open).
  #    Optional input: a fresh machine may not have it yet — warn + continue.
  if [ -f "${EVENT_INDEX}" ]; then
    if command -v sqlite3 >/dev/null 2>&1; then
      if ! sqlite3 "${EVENT_INDEX}" ".backup '${STAGE}/event_index.sqlite'" 2>/dev/null; then
        log "WARN: sqlite3 .backup failed; falling back to plain copy."
        cp -p "${EVENT_INDEX}" "${STAGE}/event_index.sqlite" || true
      fi
    else
      cp -p "${EVENT_INDEX}" "${STAGE}/event_index.sqlite" || true
    fi
  else
    log "WARN: ${EVENT_INDEX} not present — skipping (event provenance joins degrade until it exists)."
  fi

  # 3. the LanceDB __manifest dir ONLY (version fingerprint; full index is rebuildable).
  if [ -d "${LANCEDB_MANIFEST}" ]; then
    mkdir -p "${STAGE}/lancedb-manifest"
    (cd "${LANCEDB_MANIFEST}" && tar -cf - .) | (cd "${STAGE}/lancedb-manifest" && tar -xf -) \
      || log "WARN: lancedb __manifest copy failed — continuing (ledger+events still shipped)."
  else
    log "WARN: ${LANCEDB_MANIFEST} not present — skipping (corpus_hash verification unavailable from this backup)."
  fi

  # (d) ship the staged snapshot. One dated dir per night + a rolling 'latest'.
  STAMP="$(date '+%Y-%m-%d')"
  rc=0
  case "${TOOL}" in
    rsync)
      # rsync to <dest>/<date>/ then update <dest>/latest/ (works for local + ssh dests).
      rsync -a --delete "${STAGE}/" "${BACKUP_DEST%/}/${STAMP}/" || rc=$?
      if [ $rc -eq 0 ]; then
        rsync -a --delete "${STAGE}/" "${BACKUP_DEST%/}/latest/" || rc=$?
      fi
      ;;
    rclone)
      rclone copy "${STAGE}" "${BACKUP_DEST%/}/${STAMP}" ${RCLONE_FLAGS:-} || rc=$?
      if [ $rc -eq 0 ]; then
        rclone sync "${STAGE}" "${BACKUP_DEST%/}/latest" ${RCLONE_FLAGS:-} || rc=$?
      fi
      ;;
  esac
  if [ $rc -ne 0 ]; then
    log "FATAL: ${TOOL} sync to ${BACKUP_DEST} FAILED (rc=${rc}). Ledger is NOT off-machine tonight."
    return 1
  fi
  log "OK — shipped ledger + event-index snapshot + lancedb manifest to ${BACKUP_DEST%/}/${STAMP}/ (+ latest/)."
  return 0
}

# ---------------------------------------------------------------------------
# --test: offline self-test. Scratch env files + LOCAL rsync destination only.
# Never touches a real bucket (no creds exist yet — founder sub-step), never
# writes outside mktemp dirs.
# ---------------------------------------------------------------------------
run_selftest() {
  echo "======================================================================"
  echo "backup_ledger.sh --test  (offline; local tmp dest; no network, no bucket)"
  echo "======================================================================"
  local ok=1
  local t
  t="$(mktemp -d "${TMPDIR:-/tmp}/ledger_backup_test.XXXXXX")"

  # ---- (1) NO env file -> exit 0 + the loud skip line ----
  local out rc
  out="$("${BASH_SOURCE[0]}" --env "${t}/does-not-exist.env")"; rc=$?
  if [ $rc -eq 0 ] && echo "${out}" | grep -q "BACKUP SKIPPED — no target configured"; then
    echo "[PASS] (1) missing env file -> exit 0 + loud skip message"
  else
    echo "[FAIL] (1) missing env file: rc=${rc} out=${out}"; ok=0
  fi

  # ---- (2) fake env + LOCAL tmp dest -> files actually land ----
  local dest="${t}/dest"
  mkdir -p "${dest}"
  cat > "${t}/fake.env" <<EOF
BACKUP_DEST=${dest}
BACKUP_TOOL=rsync
EOF
  out="$("${BASH_SOURCE[0]}" --env "${t}/fake.env")"; rc=$?
  local stamp; stamp="$(date '+%Y-%m-%d')"
  if [ $rc -eq 0 ] \
     && [ -f "${dest}/${stamp}/ledger/decision_ledger.jsonl" ] \
     && [ -f "${dest}/${stamp}/ledger/README.md" ] \
     && [ -f "${dest}/${stamp}/ledger/RESTORE.md" ] \
     && [ -f "${dest}/latest/ledger/decision_ledger.jsonl" ]; then
    echo "[PASS] (2) fake env + local dest -> ledger files landed in ${stamp}/ and latest/"
  else
    echo "[FAIL] (2) rc=${rc}; dest tree:"; find "${dest}" -maxdepth 3 -print | sed 's/^/    /'; ok=0
  fi
  # event_index snapshot: REQUIRED to have landed IF the source exists (else warned+skipped).
  if [ -f "${REPO_ROOT}/data/state/event_index.sqlite" ]; then
    if [ -f "${dest}/${stamp}/event_index.sqlite" ]; then
      echo "[PASS] (2b) event_index.sqlite snapshot landed (source present)"
    else
      echo "[FAIL] (2b) source event_index exists but snapshot missing"; ok=0
    fi
  else
    if echo "${out}" | grep -q "event_index.sqlite not present"; then
      echo "[PASS] (2b) event_index absent -> warned + skipped (degrade-safe)"
    else
      echo "[FAIL] (2b) event_index absent but no warn line"; ok=0
    fi
  fi

  # ---- (3) env file present but BACKUP_DEST missing -> exit 2, loud ----
  cat > "${t}/bad.env" <<EOF
# BACKUP_DEST intentionally missing
BACKUP_TOOL=rsync
EOF
  out="$("${BASH_SOURCE[0]}" --env "${t}/bad.env")"; rc=$?
  if [ $rc -eq 2 ] && echo "${out}" | grep -q "BACKUP_DEST is not set"; then
    echo "[PASS] (3) env without BACKUP_DEST -> exit 2 + loud fatal"
  else
    echo "[FAIL] (3) rc=${rc} out=${out}"; ok=0
  fi

  # ---- (4) idempotent re-run: second run to the same dest still exits 0 ----
  out="$("${BASH_SOURCE[0]}" --env "${t}/fake.env")"; rc=$?
  if [ $rc -eq 0 ]; then
    echo "[PASS] (4) re-run to same dest -> exit 0 (idempotent nightly)"
  else
    echo "[FAIL] (4) re-run rc=${rc}"; ok=0
  fi

  rm -rf "${t}"
  echo "----------------------------------------------------------------------"
  if [ $ok -eq 1 ]; then echo "backup_ledger self-test: ALL PASS"; return 0
  else echo "backup_ledger self-test: FAILURES ABOVE"; return 1; fi
}

if [ "${RUN_TEST}" = "1" ]; then
  run_selftest
  exit $?
fi

run_backup
exit $?
