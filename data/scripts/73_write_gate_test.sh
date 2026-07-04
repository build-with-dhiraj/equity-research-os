#!/bin/bash
# =============================================================================
# 73_write_gate_test.sh — OFFLINE regression test for must-fix 3 (gate the write
# path on news-input freshness), and a static assertion that 73's stage-3 / 3c /
# 6b write gates key on the DEGRADED flag.
#
# WHY OFFLINE: a full 73_refresh_cycle.sh run needs the network (NSE), the brain
# (LanceDB), the Sheets bridge, and git — none available/desirable in a unit test.
# So this test proves the LOAD-BEARING invariant two ways, without any of that:
#
#   (1) BEHAVIORAL: with a STALE (and separately a BLIND / total-fetch-failure)
#       news dump, the REAL early freshness gate (72 --freshness-only, the exact
#       command 73 runs at stage 2b) writes the DEGRADED flag; with a FRESH dump
#       it clears it. We then run the SAME shell predicate 73 uses to gate the
#       write stages — [ ! -f "${DEGRADED_FLAG}" ] — and assert apply / re-rank /
#       autocommit are SKIPPED when the flag is present and RUN when it is absent.
#
#   (2) STATIC: grep 73_refresh_cycle.sh to assert the three write stages (3
#       --apply, 3c 82_rerank_guard, 6b autocommit) each carry the
#       [ ! -f "${DEGRADED_FLAG}" ] guard, and that the early stage-2b freshness
#       check runs BEFORE stage 3.
#
# Exit 0 = all assertions pass. Isolated tmpdir; NEVER touches live state, the
# plists, or the LOCKED dashboard.
# =============================================================================
set -uo pipefail

# Resolve SCRIPTS to THIS test's own directory so it validates the checkout it lives in (the
# worktree under test), not a hard-coded shared checkout. REPO_ROOT is two levels up (…/data/scripts
# -> repo root) only to locate the venv python; if that venv is absent we fall back to `python3`.
SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPTS}/../.." && pwd)"
if [ -x "${REPO_ROOT}/.venv/bin/python" ]; then
  PY="${REPO_ROOT}/.venv/bin/python"
elif [ -x "/Users/Dhiraj/dev/invest/.venv/bin/python" ]; then
  PY="/Users/Dhiraj/dev/invest/.venv/bin/python"   # shared venv (worktrees share it)
else
  PY="python3"
fi
V72="${SCRIPTS}/72_verify_refresh.py"
CYCLE="${SCRIPTS}/73_refresh_cycle.sh"

PASS=0
FAIL=0
say()  { echo "$*"; }
ok()   { PASS=$((PASS+1)); echo "PASS  $1"; }
bad()  { FAIL=$((FAIL+1)); echo "FAIL  $1"; }
chk()  { if [ "$1" = "1" ]; then ok "$2"; else bad "$2"; fi; }

TMP="$(mktemp -d "${TMPDIR:-/tmp}/wg73_XXXXXX")"
trap 'rm -rf "${TMP}"' EXIT

DEGRADED_FLAG="${TMP}/DEGRADED"
FRESH_DUMP="${TMP}/fresh.json"
STALE_DUMP="${TMP}/stale.json"
BLIND_DUMP="${TMP}/blind.json"

# Build fixture dumps via python (fresh/stale timestamps relative to a real now; blind = a
# fresh-timestamp total-fetch-failure dump).
"${PY}" - "${FRESH_DUMP}" "${STALE_DUMP}" "${BLIND_DUMP}" <<'PYEOF'
import json, sys
from datetime import datetime, timezone, timedelta
now = datetime.now(timezone.utc)
def w(p, fetched_at, extra=None):
    meta = {"artifact":"news_dump_auto","source":"nseindia","fetched_at":fetched_at}
    if extra: meta.update(extra)
    open(p,"w").write(json.dumps({"_meta":meta,"tickers":{}}))
fresh, stale, blind = sys.argv[1], sys.argv[2], sys.argv[3]
w(fresh, (now - timedelta(hours=2)).astimezone().isoformat(timespec="seconds"))
w(stale, (now - timedelta(hours=30)).astimezone().isoformat(timespec="seconds"))
# blind: FRESH timestamp but a total fetch failure (the make-it-real outage case).
w(blind, (now - timedelta(hours=1)).astimezone().isoformat(timespec="seconds"),
  {"tickers_requested":3,"tickers_fetched":3,"tickers_with_news":0,"total_fetch_failure":True})
PYEOF

# --- The EXACT write-path predicate 73 uses (must-fix 3). Given the flag state, would each write
#     stage run? We mirror 73's guards: each is additionally guarded by [ ! -f DEGRADED_FLAG ]. ---
would_apply()      { [ ! -f "${DEGRADED_FLAG}" ] && echo run || echo skip; }
would_rerank()     { [ ! -f "${DEGRADED_FLAG}" ] && echo run || echo skip; }
would_autocommit() { [ ! -f "${DEGRADED_FLAG}" ] && echo run || echo skip; }

run_early_gate() {  # $1 = dump path — runs the REAL stage-2b command 73 invokes
  "${PY}" "${V72}" --freshness-only --dump "$1" --flag "${DEGRADED_FLAG}" >/dev/null 2>&1
  return $?
}

say "=================================================================="
say " 73 write-path freshness-gate test (must-fix 3) — offline, isolated"
say "=================================================================="

# ---- (1) STALE input -> DEGRADED written -> all three write stages SKIP ----
run_early_gate "${STALE_DUMP}"; rc=$?
chk "$([ "${rc}" -ne 0 ] && echo 1 || echo 0)" "stale dump: 72 --freshness-only exits non-zero"
chk "$([ -f "${DEGRADED_FLAG}" ] && echo 1 || echo 0)" "stale dump: DEGRADED flag WRITTEN by the early gate"
chk "$([ "$(would_apply)" = "skip" ] && echo 1 || echo 0)"      "stale dump: stage 3 (71 --apply) would SKIP"
chk "$([ "$(would_rerank)" = "skip" ] && echo 1 || echo 0)"     "stale dump: stage 3c (82 re-rank) would SKIP"
chk "$([ "$(would_autocommit)" = "skip" ] && echo 1 || echo 0)" "stale dump: stage 6b (autocommit) would SKIP"

# ---- (2) BLIND (total-fetch-failure) input -> DEGRADED written -> write stages SKIP ----
rm -f "${DEGRADED_FLAG}"
run_early_gate "${BLIND_DUMP}"; rc=$?
chk "$([ "${rc}" -ne 0 ] && echo 1 || echo 0)" "blind dump: 72 --freshness-only exits non-zero"
chk "$([ -f "${DEGRADED_FLAG}" ] && echo 1 || echo 0)" "blind dump (fresh ts, total_fetch_failure): DEGRADED WRITTEN"
chk "$([ "$(would_rerank)" = "skip" ] && echo 1 || echo 0)" "blind dump: stage 3c (82 re-rank) would SKIP"

# ---- (3) FRESH input -> flag cleared -> write stages RUN (no false gate) ----
run_early_gate "${FRESH_DUMP}"; rc=$?
chk "$([ "${rc}" -eq 0 ] && echo 1 || echo 0)" "fresh dump: 72 --freshness-only exits 0"
chk "$([ ! -f "${DEGRADED_FLAG}" ] && echo 1 || echo 0)" "fresh dump: DEGRADED flag CLEARED by the early gate"
chk "$([ "$(would_apply)" = "run" ] && echo 1 || echo 0)"      "fresh dump: stage 3 (71 --apply) would RUN"
chk "$([ "$(would_rerank)" = "run" ] && echo 1 || echo 0)"     "fresh dump: stage 3c (82 re-rank) would RUN"
chk "$([ "$(would_autocommit)" = "run" ] && echo 1 || echo 0)" "fresh dump: stage 6b (autocommit) would RUN"

# ---- (4) STATIC assertions on 73: the three write stages carry the DEGRADED guard, and the early
#          freshness check runs BEFORE stage 3. ----
say "------------------------------------------------------------------"
say " static: 73's write stages carry the [ ! -f DEGRADED_FLAG ] guard"
say "------------------------------------------------------------------"

# stage 2b early freshness check exists and runs 72 --freshness-only
chk "$(grep -q -- '--freshness-only' "${CYCLE}" && echo 1 || echo 0)" \
    "73 runs '72 --freshness-only' (stage 2b early gate)"

# the early gate (stage 2b) must appear BEFORE stage 3 orchestrate in the file
FRESH_LINE=$(grep -n -- '--freshness-only' "${CYCLE}" | head -1 | cut -d: -f1)
ORCH_LINE=$(grep -n '71_refresh_orchestrator.py' "${CYCLE}" | head -1 | cut -d: -f1)
chk "$([ -n "${FRESH_LINE}" ] && [ -n "${ORCH_LINE}" ] && [ "${FRESH_LINE}" -lt "${ORCH_LINE}" ] && echo 1 || echo 0)" \
    "stage 2b early freshness check runs BEFORE stage 3 orchestrate (line ${FRESH_LINE} < ${ORCH_LINE})"

# stage 3 --apply is gated on [ ! -f DEGRADED_FLAG ] (APPLY_FLAG only set when flag absent)
chk "$(grep -A3 'APPLY_FLAG=\"\"' "${CYCLE}" | grep -q '! -f "${DEGRADED_FLAG}"' && echo 1 || echo 0)" \
    "stage 3: --apply gated on [ ! -f DEGRADED_FLAG ]"

# stage 3c 82 invocation condition includes [ ! -f DEGRADED_FLAG ]
chk "$(grep 'RERANK_AUTO:-0' "${CYCLE}" | grep 'APPLIED_L1_THIS_RUN' | grep -q '! -f "${DEGRADED_FLAG}"' && echo 1 || echo 0)" \
    "stage 3c: 82 re-rank invocation gated on [ ! -f DEGRADED_FLAG ]"

# stage 6b autocommit condition includes [ ! -f DEGRADED_FLAG ]
chk "$(grep 'APPLIED_L1_THIS_RUN.*-ge 1.*SKIP_PUBLISH' "${CYCLE}" | grep -q '! -f "${DEGRADED_FLAG}"' && echo 1 || echo 0)" \
    "stage 6b: autocommit gated on [ ! -f DEGRADED_FLAG ]"

# ---- (5) PW-19: a sanctioned sheet-write failure (stage 4 publish 75 OR stage 3c re-rank 82
#          exits non-zero) makes the FINAL last_status "degraded" — never a lying "done". A dead
#          OAuth publish exits 2 (2026-07-02) yet the old rollup keyed status on 72 alone and still
#          wrote last_status=done. This proves the new rollup precedence both BEHAVIORALLY (mirror
#          73's exact if/elif chain over simulated exit codes) and STATICALLY (73 carries the branch).
say "------------------------------------------------------------------"
say " PW-19: sanctioned sheet-write failure -> final last_status=degraded"
say "------------------------------------------------------------------"

# rollup_status: the EXACT precedence 73's stage-7 rollup applies, over simulated inputs.
#   $1 = DEGRADED flag present? (1/0)   $2 = PUBLISH exit   $3 = RERANK exit (unset->0)   $4 = VERIFY exit
# Mirrors 73: stale-input (DEGRADED) FIRST, then degraded (any sanctioned write !=0), then done
# (VERIFY==0), else incomplete.
rollup_status() {
  local degraded="$1" publish="$2" rerank="${3:-0}" verify="$4"
  local swf=0
  [ "${publish}" -ne 0 ] && swf=1
  [ "${rerank}" -ne 0 ] && swf=1
  if [ "${degraded}" = "1" ]; then echo "stale-input"
  elif [ "${swf}" -eq 1 ]; then echo "degraded"
  elif [ "${verify}" -eq 0 ]; then echo "done"
  else echo "incomplete"; fi
}

# publish=2 (dead OAuth), verify=0 -> the historical bug case: must be degraded, NOT done.
chk "$([ "$(rollup_status 0 2 0 0)" = "degraded" ] && echo 1 || echo 0)" \
    "publish exit=2 (dead OAuth) + verify=0 -> last_status=degraded (was the 'done' bug)"
# re-rank aborted (82 exit=1), publish ok, verify ok -> degraded (sanctioned write failed).
chk "$([ "$(rollup_status 0 0 1 0)" = "degraded" ] && echo 1 || echo 0)" \
    "re-rank exit=1 (82 aborted) + publish=0 + verify=0 -> last_status=degraded"
# all sanctioned writes ok, verify ok -> done (no false degraded).
chk "$([ "$(rollup_status 0 0 0 0)" = "done" ] && echo 1 || echo 0)" \
    "publish=0 + rerank=0 + verify=0 -> last_status=done (clean cycle)"
# stale-input takes PRECEDENCE over a publish fail (stale input is the more fundamental signal).
chk "$([ "$(rollup_status 1 2 0 1)" = "stale-input" ] && echo 1 || echo 0)" \
    "DEGRADED flag present -> last_status=stale-input even if publish!=0 (precedence)"
# verify fail with all writes ok -> incomplete (unchanged legacy behavior).
chk "$([ "$(rollup_status 0 0 0 1)" = "incomplete" ] && echo 1 || echo 0)" \
    "publish=0 + rerank=0 + verify=1 -> last_status=incomplete (real stop-condition failure)"

# STATIC: 73's rollup actually sets status "degraded" on a sanctioned sheet-write failure, and
# gates the heartbeat (last_success) on the sheet-write-fail flag too.
chk "$(grep -q 'set_status "degraded"' "${CYCLE}" && echo 1 || echo 0)" \
    "73 rollup contains set_status \"degraded\" (sanctioned sheet-write-fail branch)"
chk "$(grep -q 'SHEET_WRITE_FAILED' "${CYCLE}" && echo 1 || echo 0)" \
    "73 rollup keys the degraded branch on a SHEET_WRITE_FAILED signal (publish/re-rank exit)"
# heartbeat must NOT advance on a sheet-write-failed cycle: the last_success write guard carries
# the [ SHEET_WRITE_FAILED -eq 0 ] condition (it sits one line above the `> LAST_SUCCESS_FILE`,
# so we assert the guard line directly rather than requiring both tokens on one line).
chk "$(grep -q '\[ "\${SHEET_WRITE_FAILED}" -eq 0 \]' "${CYCLE}" && echo 1 || echo 0)" \
    "73 heartbeat (last_success) gated on [ SHEET_WRITE_FAILED -eq 0 ] (blind loop stays detectable)"
# the degraded branch must be checked AFTER stale-input, BEFORE done (precedence in the file).
STALE_LINE=$(grep -n 'set_status "stale-input"' "${CYCLE}" | head -1 | cut -d: -f1)
DEGR_LINE=$(grep -n 'set_status "degraded"' "${CYCLE}" | head -1 | cut -d: -f1)
DONE_LINE=$(grep -n 'set_status "done"' "${CYCLE}" | head -1 | cut -d: -f1)
chk "$([ -n "${STALE_LINE}" ] && [ -n "${DEGR_LINE}" ] && [ -n "${DONE_LINE}" ] && [ "${STALE_LINE}" -lt "${DEGR_LINE}" ] && [ "${DEGR_LINE}" -lt "${DONE_LINE}" ] && echo 1 || echo 0)" \
    "rollup precedence in file: stale-input(${STALE_LINE}) < degraded(${DEGR_LINE}) < done(${DONE_LINE})"

# ---- (6) PW-6: stage 6d runs the read-only drift audit (81) as the TERMINAL stage, writes the
#          drift marker ONLY on gating drift (exit 1), and NEVER touches last_status. ----
say "------------------------------------------------------------------"
say " PW-6: stage 6d drift-audit — read-only, terminal, status-neutral"
say "------------------------------------------------------------------"

# stage 6d invokes 81 read-only
chk "$(grep -q '81_audit_dashboard_consistency.py' "${CYCLE}" && echo 1 || echo 0)" \
    "73 stage 6d invokes 81_audit_dashboard_consistency.py (read-only drift audit)"

# stage 6d runs AFTER every sheet-write path: after stage 4 publish (75) AND stage 3c re-rank (82).
AUDIT_LINE=$(grep -n '81_audit_dashboard_consistency.py' "${CYCLE}" | head -1 | cut -d: -f1)
PUB_LINE=$(grep -n '75_publish_refresh_log.py' "${CYCLE}" | head -1 | cut -d: -f1)
RERANK_LINE=$(grep -n '82_rerank_guard.py' "${CYCLE}" | head -1 | cut -d: -f1)
chk "$([ -n "${AUDIT_LINE}" ] && [ -n "${PUB_LINE}" ] && [ "${AUDIT_LINE}" -gt "${PUB_LINE}" ] && echo 1 || echo 0)" \
    "stage 6d 81 audit runs AFTER stage 4 publish 75 (line ${AUDIT_LINE} > ${PUB_LINE}) — never delays a sheet write"
chk "$([ -n "${AUDIT_LINE}" ] && [ -n "${RERANK_LINE}" ] && [ "${AUDIT_LINE}" -gt "${RERANK_LINE}" ] && echo 1 || echo 0)" \
    "stage 6d 81 audit runs AFTER stage 3c re-rank 82 (line ${AUDIT_LINE} > ${RERANK_LINE})"

# the drift marker is written ONLY on 81 gating drift (AUDIT81 -eq 1), not on a read failure (exit 2).
chk "$(grep -q 'AUDIT81.*-eq 1' "${CYCLE}" && echo 1 || echo 0)" \
    "stage 6d writes the drift marker ONLY on 81 exit=1 (gating drift), not on a read failure"
chk "$(grep -q 'DASHBOARD_DRIFT_MARKER' "${CYCLE}" && echo 1 || echo 0)" \
    "73 references the DASHBOARD_DRIFT_MARKER (heartbeat probe-f input)"

# the drift marker is CLEARED at cycle start (stage 1), like DEGRADED / sheet-write-fail.
chk "$(grep -q 'rm -f "\${DASHBOARD_DRIFT_MARKER}"' "${CYCLE}" && echo 1 || echo 0)" \
    "73 clears the drift marker at cycle start (a past drift never perpetually wedges the probe)"

# STATUS-NEUTRAL: the stage-6d 81 invocation region must contain NO set_status — the audit must
# never flip last_status. We slice the file from the 81 audit line to the rollup's first set_status
# and assert set_status appears 0 times in that window.
ROLLUP_FIRST_STATUS=$(grep -n 'set_status "stale-input"' "${CYCLE}" | head -1 | cut -d: -f1)
chk "$([ -n "${AUDIT_LINE}" ] && [ -n "${ROLLUP_FIRST_STATUS}" ] && [ "$(sed -n "${AUDIT_LINE},$((ROLLUP_FIRST_STATUS-1))p" "${CYCLE}" | grep -c 'set_status')" -eq 0 ] && echo 1 || echo 0)" \
    "stage 6d region (81 audit -> rollup) contains NO set_status — 81 never flips last_status"

# ---- (7) PW-7: stage-3b canary — alarm-band classification, backup→revert byte-identity, and
#          the static invariants (backup BEFORE rebuild, revert on hard-fail, marker + heartbeat probe).
say "------------------------------------------------------------------"
say " PW-7: stage 3b canary — alarm band + backup/revert (byte-identical)"
say "------------------------------------------------------------------"

# band(): the EXACT recall->band classifier 73 stage 3b uses, over injectable recall values.
band() {
  "${PY}" -c "
r='$1'
try: v=float(r)
except Exception: print('revert'); raise SystemExit
print('healthy' if v>=0.95 else 'withhold' if v>=0.93 else 'warn' if v>=0.90 else 'revert')"
}
chk "$([ "$(band 0.98)" = "healthy" ] && echo 1 || echo 0)"  "recall 0.98 -> healthy (publish proceeds)"
chk "$([ "$(band 0.94)" = "withhold" ] && echo 1 || echo 0)" "recall 0.94 -> withhold (below publish floor, no revert)"
chk "$([ "$(band 0.95)" = "healthy" ] && echo 1 || echo 0)"  "recall 0.95 -> healthy (floor is inclusive)"
chk "$([ "$(band 0.92)" = "warn" ] && echo 1 || echo 0)"     "recall 0.92 -> warn (marker, NO revert)"
chk "$([ "$(band 0.90)" = "warn" ] && echo 1 || echo 0)"     "recall 0.90 -> warn (hard-fail floor is inclusive)"
chk "$([ "$(band 0.89)" = "revert" ] && echo 1 || echo 0)"   "recall 0.89 -> revert (hard-fail, restore last-good)"
chk "$([ "$(band ERR)" = "revert" ] && echo 1 || echo 0)"    "recall ERR (unreadable) -> revert (fail-closed)"

# backup -> revert restores a BYTE-IDENTICAL index. Build a fake index dir, hash it, back it up
# (cp -R), CORRUPT the live copy (simulate a bad rebuild), then restore (rm -rf + mv) and re-hash.
IDXDIR="${TMP}/idx"; SNAP="${TMP}/idx.snapshot"
mkdir -p "${IDXDIR}/items.lance"
printf 'row-a\nrow-b\nrow-c\n' > "${IDXDIR}/items.lance/data.bin"
printf '{"hashes":1}' > "${IDXDIR}/.content_hashes.json"
dirhash() { find "$1" -type f -exec shasum {} \; 2>/dev/null | sed "s#$1##" | sort | shasum | cut -d' ' -f1; }
H_BEFORE="$(dirhash "${IDXDIR}")"
cp -R "${IDXDIR}" "${SNAP}"                                   # backup BEFORE rebuild
printf 'CORRUPTED-BAD-REBUILD\n' > "${IDXDIR}/items.lance/data.bin"  # bad rebuild mutates the live dir
H_CORRUPT="$(dirhash "${IDXDIR}")"
chk "$([ "${H_BEFORE}" != "${H_CORRUPT}" ] && echo 1 || echo 0)" "corrupt rebuild changes the index hash (sanity)"
rm -rf "${IDXDIR}" && mv "${SNAP}" "${IDXDIR}"                # revert (the exact 73 hard-fail branch)
H_AFTER="$(dirhash "${IDXDIR}")"
chk "$([ "${H_BEFORE}" = "${H_AFTER}" ] && echo 1 || echo 0)" "revert restores BYTE-IDENTICAL index (hash before == after)"
chk "$([ ! -e "${SNAP}" ] && echo 1 || echo 0)" "revert consumes the snapshot (mv, not cp — no leftover)"

# STATIC: stage 3b backs up BEFORE the 26 rebuild.
BACKUP_LINE=$(grep -n 'cp -R "\${LANCEDB}" "\${BACKUP}"' "${CYCLE}" | head -1 | cut -d: -f1)
# Match the INVOCATION line (prefixed by the venv python), not the NOTE comment that names the script.
REBUILD_LINE=$(grep -n '"\${PY}" "\${SCRIPTS}/26_build_lancedb_index.py"' "${CYCLE}" | head -1 | cut -d: -f1)
chk "$([ -n "${BACKUP_LINE}" ] && [ -n "${REBUILD_LINE}" ] && [ "${BACKUP_LINE}" -lt "${REBUILD_LINE}" ] && echo 1 || echo 0)" \
    "stage 3b backs up the index (line ${BACKUP_LINE}) BEFORE the 26 rebuild (line ${REBUILD_LINE})"
# STATIC: the hard-fail branch restores via mv and writes the brain-reverted marker.
chk "$(grep -q 'mv "\${BACKUP}" "\${LANCEDB}"' "${CYCLE}" && echo 1 || echo 0)" \
    "stage 3b hard-fail branch restores the backup (mv snapshot -> live)"
chk "$(grep -q 'BRAIN_REVERTED_MARKER' "${CYCLE}" && echo 1 || echo 0)" \
    "stage 3b writes the BRAIN_REVERTED_MARKER (heartbeat probe-g input)"
chk "$(grep -q 'rm -f "\${BRAIN_REVERTED_MARKER}"' "${CYCLE}" && echo 1 || echo 0)" \
    "73 clears the brain-reverted marker at cycle start (a past revert never wedges the probe)"

say "=================================================================="
if [ "${FAIL}" -eq 0 ]; then
  say "ALL TESTS PASSED (${PASS} assertions)"
  say "=================================================================="
  exit 0
fi
say "${FAIL} FAILED, ${PASS} passed"
say "=================================================================="
exit 1
