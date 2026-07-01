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

say "=================================================================="
if [ "${FAIL}" -eq 0 ]; then
  say "ALL TESTS PASSED (${PASS} assertions)"
  say "=================================================================="
  exit 0
fi
say "${FAIL} FAILED, ${PASS} passed"
say "=================================================================="
exit 1
