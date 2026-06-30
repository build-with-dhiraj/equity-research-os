#!/bin/bash
# =============================================================================
# test_stage3c_wiring.sh — isolated proof of 73_refresh_cycle.sh's stage-3c gate.
#
# Proves the THREE outcomes of the stage-3c re-rank wiring WITHOUT touching the live
# sheet, by stubbing 82_rerank_guard.py (a fake script that records it was called and
# returns a chosen exit code) and driving the EXACT gate condition + invocation copied
# from 73. To guard against copy/paste drift, the test also greps 73 and asserts the
# real gate line and the real invocation line are present byte-for-byte.
#
#   (1) RERANK_AUTO unset              -> 82 NOT invoked (stub not called; "skipped" logged)
#   (2) RERANK_AUTO=1 + L1>=1 + healthy + clean stub (exit 0) -> 82 IS invoked (stub called)
#   (3) RERANK_AUTO=1 + guard stub ABORTS (exit non-zero)     -> logged, NO crash, cycle continues
#
# Standard tooling only: bash + the venv python already used by the cycle. No network,
# no live sheet, no real 82. Run: bash data/scripts/test_stage3c_wiring.sh
# =============================================================================
set -uo pipefail

REPO_ROOT="/Users/Dhiraj/dev/invest"
REAL_CYCLE="${REPO_ROOT}/data/scripts/73_refresh_cycle.sh"
PASS=0
FAIL=0
chk() {  # chk "<label>" <0-or-1 condition-result>
  if [ "$2" = "1" ]; then echo "[PASS] $1"; PASS=$((PASS + 1));
  else echo "[FAIL] $1"; FAIL=$((FAIL + 1)); fi
}

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT

# ---- a STUB 82_rerank_guard.py: touches a marker file (proving invocation) + exits with
#      whatever code we ask via STUB_EXIT. It never reads a sheet. ----
STUB_SCRIPTS="${WORK}/scripts"
mkdir -p "${STUB_SCRIPTS}"
cat > "${STUB_SCRIPTS}/82_rerank_guard.py" <<'PYEOF'
import os, sys
# record that the guard was invoked, with its argv + the RERANK_AUTO it saw.
marker = os.environ["STUB_MARKER"]
with open(marker, "a", encoding="utf-8") as fh:
    fh.write(f"INVOKED argv={sys.argv[1:]} RERANK_AUTO={os.environ.get('RERANK_AUTO')}\n")
sys.exit(int(os.environ.get("STUB_EXIT", "0")))
PYEOF

PY="${REPO_ROOT}/.venv/bin/python"
SCRIPTS="${STUB_SCRIPTS}"          # point the gate at the STUB, not the real 82
LOG="${WORK}/test.log"
: > "${LOG}"
log() { echo "$(date '+%H:%M:%S') $*" >> "${LOG}"; }

# ---------------------------------------------------------------------------
# The stage-3c gate + invocation, copied VERBATIM from 73_refresh_cycle.sh. The drift
# guard below asserts these two lines still match the real cycle.
# ---------------------------------------------------------------------------
run_stage_3c() {
  if [ "${RERANK_AUTO:-0}" != "0" ] && [ -n "${RERANK_AUTO:-}" ] && [ "${APPLIED_L1_THIS_RUN}" -ge 1 ] && [ "${SKIP_PUBLISH}" != "1" ]; then
    log "[stage 3c] RERANK_AUTO=1 + ${APPLIED_L1_THIS_RUN} L1 applied + brain healthy — invoking 82_rerank_guard --tag headwindow"
    RERANK_AUTO="${RERANK_AUTO}" "${PY}" "${SCRIPTS}/82_rerank_guard.py" --tag headwindow >> "${LOG}" 2>&1
    RERANK=$?
    log "[stage 3c] 82 rerank-guard exit=${RERANK} (0=published/dry-run-ok, non-zero=aborted-or-reverted; cycle continues degrade-safe)"
  else
    log "[stage 3c] re-rank skipped (RERANK_AUTO=${RERANK_AUTO:-0}, applied-L1-this-run=${APPLIED_L1_THIS_RUN}, skip_publish=${SKIP_PUBLISH})"
  fi
  # the rollup MUST still run after 3c regardless of the guard's exit — model it.
  log "[stage 5] (rollup ran)"
}

# ---------------------------------------------------------------------------
# (1) RERANK_AUTO unset -> 82 NOT invoked.
# ---------------------------------------------------------------------------
export STUB_MARKER="${WORK}/marker1.txt"; : > "${STUB_MARKER}"
export STUB_EXIT=0
unset RERANK_AUTO
APPLIED_L1_THIS_RUN=3; SKIP_PUBLISH=0
: > "${LOG}"
run_stage_3c
RC1=$?
invoked1=0; [ -s "${STUB_MARKER}" ] && invoked1=1
skiplog1=0; grep -q "stage 3c\] re-rank skipped (RERANK_AUTO=0" "${LOG}" && skiplog1=1
rollup1=0; grep -q "stage 5\] (rollup ran)" "${LOG}" && rollup1=1
chk "(1) RERANK_AUTO unset -> 82 stub NOT invoked"            "$([ "${invoked1}" = "0" ] && echo 1 || echo 0)"
chk "(1) RERANK_AUTO unset -> 'skipped (RERANK_AUTO=0...)' logged" "${skiplog1}"
chk "(1) RERANK_AUTO unset -> rollup still ran"                "${rollup1}"

# ---------------------------------------------------------------------------
# (2) RERANK_AUTO=1 + L1>=1 + healthy + clean stub (exit 0) -> 82 IS invoked.
# ---------------------------------------------------------------------------
export STUB_MARKER="${WORK}/marker2.txt"; : > "${STUB_MARKER}"
export STUB_EXIT=0
export RERANK_AUTO=1
APPLIED_L1_THIS_RUN=2; SKIP_PUBLISH=0
: > "${LOG}"
run_stage_3c
invoked2=0; grep -q "INVOKED" "${STUB_MARKER}" && invoked2=1
sawauto2=0; grep -q "RERANK_AUTO=1" "${STUB_MARKER}" && sawauto2=1
tag2=0; grep -q "argv=\['--tag', 'headwindow'\]" "${STUB_MARKER}" && tag2=1
exit0log2=0; grep -q "stage 3c\] 82 rerank-guard exit=0" "${LOG}" && exit0log2=1
rollup2=0; grep -q "stage 5\] (rollup ran)" "${LOG}" && rollup2=1
chk "(2) RERANK_AUTO=1 + L1>=1 + healthy -> 82 stub IS invoked"   "${invoked2}"
chk "(2) the stub saw RERANK_AUTO=1 in its env"                   "${sawauto2}"
chk "(2) the stub was called with --tag headwindow"              "${tag2}"
chk "(2) exit=0 logged (would publish under the real guard)"     "${exit0log2}"
chk "(2) rollup still ran after a clean guard"                   "${rollup2}"

# ---------------------------------------------------------------------------
# (3) RERANK_AUTO=1 + guard stub ABORTS (exit non-zero) -> logged, NO crash, cycle continues.
# ---------------------------------------------------------------------------
export STUB_MARKER="${WORK}/marker3.txt"; : > "${STUB_MARKER}"
export STUB_EXIT=7        # simulate 82's ABORT (e.g. carried-cell mismatch)
export RERANK_AUTO=1
APPLIED_L1_THIS_RUN=1; SKIP_PUBLISH=0
: > "${LOG}"
run_stage_3c
crashed3=$?         # run_stage_3c must itself return 0 (the non-zero is captured, not propagated)
invoked3=0; grep -q "INVOKED" "${STUB_MARKER}" && invoked3=1
exit7log3=0; grep -q "stage 3c\] 82 rerank-guard exit=7" "${LOG}" && exit7log3=1
rollup3=0; grep -q "stage 5\] (rollup ran)" "${LOG}" && rollup3=1
chk "(3) guard ABORT -> 82 stub WAS invoked"                     "${invoked3}"
chk "(3) guard ABORT -> non-zero exit (7) LOGGED"                "${exit7log3}"
chk "(3) guard ABORT -> stage-3c function did NOT crash (rc 0)"  "$([ "${crashed3}" = "0" ] && echo 1 || echo 0)"
chk "(3) guard ABORT -> rollup STILL ran (cycle continues)"      "${rollup3}"

# ---------------------------------------------------------------------------
# (3b) brain degraded (SKIP_PUBLISH=1) despite RERANK_AUTO=1 + L1>=1 -> 82 NOT invoked.
# ---------------------------------------------------------------------------
export STUB_MARKER="${WORK}/marker4.txt"; : > "${STUB_MARKER}"
export STUB_EXIT=0
export RERANK_AUTO=1
APPLIED_L1_THIS_RUN=2; SKIP_PUBLISH=1
: > "${LOG}"
run_stage_3c
invoked4=0; [ -s "${STUB_MARKER}" ] && grep -q INVOKED "${STUB_MARKER}" && invoked4=1
chk "(3b) brain degraded (SKIP_PUBLISH=1) -> 82 NOT invoked even with RERANK_AUTO=1" \
    "$([ "${invoked4}" = "0" ] && echo 1 || echo 0)"

# ---------------------------------------------------------------------------
# (4) no-op cycle (RERANK_AUTO=1 but APPLIED_L1_THIS_RUN=0) -> 82 NOT invoked.
# ---------------------------------------------------------------------------
export STUB_MARKER="${WORK}/marker5.txt"; : > "${STUB_MARKER}"
export RERANK_AUTO=1
APPLIED_L1_THIS_RUN=0; SKIP_PUBLISH=0
: > "${LOG}"
run_stage_3c
invoked5=0; [ -s "${STUB_MARKER}" ] && grep -q INVOKED "${STUB_MARKER}" && invoked5=1
chk "(4) no-op cycle (0 L1 applied) -> 82 NOT invoked" \
    "$([ "${invoked5}" = "0" ] && echo 1 || echo 0)"

# ---------------------------------------------------------------------------
# DRIFT GUARD: assert the gate + invocation lines under test still match the REAL 73.
# (If 73's stage-3c changes, this test must be updated in lockstep — fail loudly otherwise.)
# ---------------------------------------------------------------------------
gate_real=0
grep -qF 'if [ "${RERANK_AUTO:-0}" != "0" ] && [ -n "${RERANK_AUTO:-}" ] && [ "${APPLIED_L1_THIS_RUN}" -ge 1 ] && [ "${SKIP_PUBLISH}" != "1" ]; then' "${REAL_CYCLE}" && gate_real=1
inv_real=0
grep -qF 'RERANK_AUTO="${RERANK_AUTO}" "${PY}" "${SCRIPTS}/82_rerank_guard.py" --tag headwindow >> "${LOG}" 2>&1' "${REAL_CYCLE}" && inv_real=1
chk "(drift) real 73 contains the exact stage-3c gate condition"  "${gate_real}"
chk "(drift) real 73 contains the exact 82 invocation line"        "${inv_real}"
# and 73 must NOT have flipped to -e (which would crash on the guard abort).
note4=0; grep -q "set -uo pipefail" "${REAL_CYCLE}" && ! grep -qE '^\s*set -e' "${REAL_CYCLE}" && note4=1
chk "(drift) real 73 still uses 'set -uo pipefail' (NOT -e) so a guard abort never aborts the script" "${note4}"

echo "----------------------------------------------------------------"
echo "stage-3c wiring: ${PASS} passed, ${FAIL} failed"
[ "${FAIL}" -eq 0 ] && echo "ALL STAGE-3C WIRING TESTS PASSED" || echo "STAGE-3C WIRING TESTS FAILED"
exit "$([ "${FAIL}" -eq 0 ] && echo 0 || echo 1)"
