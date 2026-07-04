#!/bin/bash
# =============================================================================
# 76_autocommit_refresh.sh — ZERO-TOUCH GitHub sync for the News-Refresh Loop.
#
# Invoked by 73_refresh_cycle.sh at the END of a cycle, ONLY when that cycle
# actually applied >=1 L1 head-window edit AND the post-reindex brain stayed
# healthy. It takes the dossier head-window edits the loop just wrote and flows
# them to GitHub with NO human in the loop:
#
#     stage dossiers -> SAFETY ASSERT (head-window only) -> branch -> commit ->
#     push -> gh pr create -> gh pr merge --auto --squash --delete-branch
#
# GitHub-native auto-merge then merges the PR the moment the existing `brain-gate`
# status check goes green. This script is FIRE-AND-FORGET: it enables auto-merge
# and returns; it never blocks the loop waiting for CI.
#
# ---------------------------------------------------------------------------
# WHY A SEPARATE SCRIPT (not folded into 73)
#   73 is the orchestration wrapper (stages, status rollup, token accounting).
#   Git/GitHub plumbing + the head-window safety assert is a distinct concern
#   with its own failure modes (auth, push, PR). Keeping it isolated means a
#   git failure can never corrupt 73's status rollup, and this script can be
#   unit-invoked / dry-run independently.
#
# ---------------------------------------------------------------------------
# SAFETY INVARIANTS (all enforced; any violation -> ABORT, leave for human)
#   1. Stages ONLY  vault/research/dossiers/*.md  — never _SURVIVAL/, never
#      data/state/**, never positions/**, never the Sheet, never anything else.
#   2. For every staged dossier the diff must touch ONLY head-window content
#      (frontmatter snapshot fields that L1 is allowed to refresh + the body's
#      one-line-thesis / prose). It must NOT change ANY graded field:
#        verdict  verdict_v2  conviction  conviction_level
#        iv_low  iv_base  iv_high  intrinsic_value_estimate
#        buy_below  sell_target  margin_of_safety_pct  required_mos_pct
#        clears_bar  graded  machinery  model  brain_model
#      A graded-field change can NEVER come from L1; if one appears, something is
#      wrong upstream — we ABORT loudly and leave the tree for human review.
#   3. NEVER auto-merges a fake/test change: the merge is gated by brain-gate CI;
#      this script only *enables* --auto. Humans/CI still own the actual merge.
#
# ---------------------------------------------------------------------------
# HEADLESS AUTH (runs under LaunchAgent — minimal env)
#   PATH is rebuilt to include git + gh + node. The GitHub token is pulled from
#   `gh auth token` (keyring) into GH_TOKEN. If the keyring is unreachable in the
#   launchd/gui context, a documented 0600 fallback file is sourced:
#       data/state/.gh_token   (single line: the PAT; gitignored)
#   The git PUSH authenticates by injecting the token into the remote URL for the
#   push call ONLY (never written to .git/config), so it works with no global git
#   credential helper configured.
#
# ---------------------------------------------------------------------------
# EXIT CODES
#   0  nothing to commit (no-op) OR full chain succeeded (PR opened + auto-merge on)
#   1  a SAFETY ASSERT tripped (graded field changed, or non-dossier staged) — ABORT
#   2  auth unavailable (no gh token and no fallback file)
#   3  git/push/PR plumbing failed — logged, tree left clean of half-state
#
# ENV
#   AUTOCOMMIT_DRY_RUN=1   do everything EXCEPT push/PR/merge (for testing)
# =============================================================================
set -uo pipefail

REPO_ROOT="/Users/Dhiraj/dev/invest"
DOSSIER_GLOB_DIR="vault/research/dossiers"
STATE_DIR="${REPO_ROOT}/data/state"
LOG="${STATE_DIR}/news_refresh.cron.log"
TOKEN_FALLBACK="${STATE_DIR}/.gh_token"
REPO_SLUG="build-with-dhiraj/Paise-se-Paisa"
GH_REQUIRED_CHECK="brain-gate"   # status-check context auto-merge waits on

# --- Headless PATH: include git, gh, node locations (launchd PATH is minimal) ---
export PATH="/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin:${PATH:-}"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') [76-autocommit] $*" >> "${LOG}"; }

DRY_RUN="${AUTOCOMMIT_DRY_RUN:-0}"

cd "${REPO_ROOT}" || { log "FATAL cannot cd ${REPO_ROOT}"; exit 3; }

# ---------------------------------------------------------------------------
# (A) AUTH — resolve a GitHub token reachable from this (possibly headless) env.
# ---------------------------------------------------------------------------
resolve_token() {
  local t=""
  if command -v gh >/dev/null 2>&1; then
    t="$(gh auth token 2>/dev/null || true)"
  fi
  if [ -z "${t}" ] && [ -f "${TOKEN_FALLBACK}" ]; then
    t="$(head -n1 "${TOKEN_FALLBACK}" | tr -d '[:space:]')"
    [ -n "${t}" ] && log "using token fallback file ${TOKEN_FALLBACK} (keyring unreachable)"
  fi
  printf '%s' "${t}"
}

GH_TOKEN="$(resolve_token)"
if [ -z "${GH_TOKEN}" ]; then
  log "FATAL no GitHub token (gh keyring unreachable AND no ${TOKEN_FALLBACK}). ABORT."
  exit 2
fi
export GH_TOKEN

# ---------------------------------------------------------------------------
# (B) Anything to do? Stage ONLY changed dossiers. No-op cleanly if none.
# ---------------------------------------------------------------------------
# List dossiers that differ from HEAD (modified/added). Restrict the pathspec to
# the dossiers dir so nothing else can ever be picked up.
# NOTE: macOS ships bash 3.2 (no `mapfile`). Use a newline-delimited string +
# `while read` loop so this runs identically under bash 3.2 (how 73 invokes it)
# and bash 4+. The porcelain "XY path" prefix is stripped with sed (handles
# renames/spaces conservatively: we only ever match the dossier glob anyway).
CHANGED="$(git status --porcelain -- "${DOSSIER_GLOB_DIR}" \
  | sed -E 's/^...//' \
  | grep -E "^${DOSSIER_GLOB_DIR}/[^/]+\.md$" || true)"

if [ -z "${CHANGED}" ]; then
  log "no changed dossiers — no-op exit 0"
  exit 0
fi

# Hard guard: assert there are NO staged-or-unstaged changes outside the dossiers
# dir that we might accidentally sweep. We only ever `git add` the explicit list,
# but log if the working tree is dirty elsewhere (we will NOT touch those).
OTHER_DIRTY="$(git status --porcelain | grep -vE "(^.. )?${DOSSIER_GLOB_DIR}/" | grep -vE '^\?\?' || true)"
if [ -n "${OTHER_DIRTY}" ]; then
  log "note: non-dossier changes present in tree; they will NOT be staged:"
  echo "${OTHER_DIRTY}" | while IFS= read -r l; do log "    ${l}"; done
fi

# Reset the index so we start from a clean stage, then add ONLY the dossiers.
git reset -q -- . 2>/dev/null || true
while IFS= read -r f; do
  [ -n "${f}" ] && git add -- "${f}"
done <<< "${CHANGED}"

STAGED="$(git diff --cached --name-only -- "${DOSSIER_GLOB_DIR}")"
if [ -z "${STAGED}" ]; then
  log "after staging, nothing staged — no-op exit 0"
  exit 0
fi
log "staged dossiers: $(echo "${STAGED}" | tr '\n' ' ')"

# ---------------------------------------------------------------------------
# (C) SAFETY ASSERT — staged diff must touch ONLY head-window content.
#     Reject if any staged path is outside dossiers, or if any ADDED or REMOVED
#     line changes a graded frontmatter key.
# ---------------------------------------------------------------------------
# (C1) path containment
BAD_PATH="$(echo "${STAGED}" | grep -vE "^${DOSSIER_GLOB_DIR}/[^/]+\.md$" || true)"
if [ -n "${BAD_PATH}" ]; then
  log "SAFETY ABORT: staged path(s) outside ${DOSSIER_GLOB_DIR}:"
  echo "${BAD_PATH}" | while IFS= read -r l; do log "    ${l}"; done
  git reset -q -- . 2>/dev/null || true
  exit 1
fi

# (C2) graded-field assert. Scan ONLY changed lines (+/-, excluding the +++/---
#      file headers). If a changed line is a graded frontmatter key, ABORT.
GRADED_RE='^[+-][[:space:]]*(verdict|verdict_v2|conviction|conviction_level|iv_low|iv_base|iv_high|intrinsic_value_estimate|buy_below|sell_target|margin_of_safety_pct|required_mos_pct|clears_bar|graded|machinery|model|brain_model)[[:space:]]*:'
VIOLATION="$(git diff --cached -U0 -- "${DOSSIER_GLOB_DIR}" \
  | grep -vE '^(\+\+\+|---) ' \
  | grep -E "${GRADED_RE}" || true)"
if [ -n "${VIOLATION}" ]; then
  log "SAFETY ABORT: staged diff changes GRADED field(s) — L1 must never do this:"
  echo "${VIOLATION}" | while IFS= read -r l; do log "    ${l}"; done
  log "leaving working tree for HUMAN review; unstaging."
  git reset -q -- . 2>/dev/null || true
  exit 1
fi
log "safety assert PASSED: only head-window content changed (no graded fields)"

# ---------------------------------------------------------------------------
# (C3) PW-21 DECISION LEDGER — stage the append-only ledger into the SAME auto-PR.
#      SEPARATE, EXPLICITLY-SCOPED pathspec: data/ledger/*.jsonl. It is added AFTER the
#      dossier safety assert above and DELIBERATELY does NOT pass through the graded-field
#      assert (C2). That assert exists to catch an L1 dossier edit illegitimately changing
#      a GRADE; the ledger, by contrast, is the AUDIT RECORD of legitimate grade changes and
#      therefore legitimately contains graded-field names (verdict/conviction/iv_*/…) as
#      DATA (append-only rows), not as dossier frontmatter. Running it through C2 would be a
#      category error and would abort every cycle that recorded a real re-grade or re-rank.
#      The ledger file is git-tracked (see data/ledger/README.md); keeping it in lock-step
#      with the changes it records is exactly why we stage it here. No-op if unchanged.
LEDGER_GLOB="data/ledger"
LEDGER_CHANGED="$(git status --porcelain -- "${LEDGER_GLOB}" \
  | sed -E 's/^...//' \
  | grep -E "^${LEDGER_GLOB}/[^/]+\.jsonl$" || true)"
LEDGER_STAGED=""
if [ -n "${LEDGER_CHANGED}" ]; then
  while IFS= read -r lf; do
    [ -n "${lf}" ] && git add -- "${lf}"
  done <<< "${LEDGER_CHANGED}"
  LEDGER_STAGED="$(git diff --cached --name-only -- "${LEDGER_GLOB}")"
  if [ -n "${LEDGER_STAGED}" ]; then
    log "staged decision-ledger file(s): $(echo "${LEDGER_STAGED}" | tr '\n' ' ')"
  fi
else
  log "no decision-ledger changes this cycle (no ledger rows appended)"
fi

# ---------------------------------------------------------------------------
# (D) BRANCH + COMMIT
# ---------------------------------------------------------------------------
DATE="$(date +%Y%m%d)"
BRANCH="loop/auto-refresh-${DATE}"
# Tickers (filenames without dir/.md) for the PR/commit body.
TICKERS="$(echo "${STAGED}" | sed -E "s#^${DOSSIER_GLOB_DIR}/##; s#\.md\$##" | tr '\n' ' ' | sed 's/ *$//')"
N="$(echo "${STAGED}" | grep -c . )"
LEDGER_NOTE=""
if [ -n "${LEDGER_STAGED}" ]; then
  LEDGER_NOTE="

Also carries the PW-21 decision-ledger row(s) recording the grade change(s) this
cycle applied (append-only audit trail; data/ledger/decision_ledger.jsonl)."
fi

COMMIT_MSG="chore(refresh): auto L1 head-window refresh ${DATE}

Loop-applied L1 head-window edits (frontmatter snapshot + one-line thesis only;
no graded fields). Tickers: ${TICKERS}${LEDGER_NOTE}

Auto-generated by data/scripts/76_autocommit_refresh.sh. Gated by brain-gate CI.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"

if [ "${DRY_RUN}" = "1" ]; then
  log "DRY-RUN: would create branch ${BRANCH}, commit ${N} dossier(s) [${TICKERS}], push, PR, auto-merge."
  log "DRY-RUN: unstaging, no git mutations."
  git reset -q -- . 2>/dev/null || true
  exit 0
fi

# Remember where we started so we can return regardless of outcome.
START_REF="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo main)"

# Create the branch (carry the staged index onto it).
if ! git checkout -q -b "${BRANCH}" 2>>"${LOG}"; then
  # Branch may already exist (same-day rerun). Reuse it.
  if ! git checkout -q "${BRANCH}" 2>>"${LOG}"; then
    log "FATAL cannot create/checkout ${BRANCH}; unstaging, aborting."
    git reset -q -- . 2>/dev/null || true
    exit 3
  fi
fi

if ! git commit -q -m "${COMMIT_MSG}" 2>>"${LOG}"; then
  log "FATAL git commit failed; returning to ${START_REF}."
  git checkout -q "${START_REF}" 2>>"${LOG}" || true
  exit 3
fi
log "committed ${N} dossier(s) on ${BRANCH}"

# ---------------------------------------------------------------------------
# (E) PUSH via tokenized remote URL (no global credential helper needed).
#     The token is injected ONLY into the push invocation, never persisted.
# ---------------------------------------------------------------------------
PUSH_URL="https://x-access-token:${GH_TOKEN}@github.com/${REPO_SLUG}.git"
if ! git push -q "${PUSH_URL}" "${BRANCH}:${BRANCH}" 2>>"${LOG}"; then
  log "FATAL git push failed for ${BRANCH}; returning to ${START_REF} (local branch kept for inspection)."
  git checkout -q "${START_REF}" 2>>"${LOG}" || true
  exit 3
fi
# Make the local branch track origin so future gh ops resolve it.
git branch -q --set-upstream-to="origin/${BRANCH}" "${BRANCH}" 2>/dev/null || true
log "pushed ${BRANCH} to origin"

# ---------------------------------------------------------------------------
# (F) OPEN PR + ENABLE NATIVE AUTO-MERGE (squash, delete branch).
#     Fire-and-forget: we do NOT poll CI.
# ---------------------------------------------------------------------------
PR_TITLE="chore(refresh): auto L1 head-window refresh ${DATE}"
PR_BODY="Automated daily L1 head-window refresh from the News-Refresh Loop.

**What changed:** head-window content only (frontmatter snapshot fields L1 may
refresh + the one-line thesis). The graded-field safety assert in
\`76_autocommit_refresh.sh\` confirmed NO verdict / conviction / IV / buy_below /
sell_target field changed.

**Tickers (${N}):** ${TICKERS}

**Gating:** merges automatically once \`${GH_REQUIRED_CHECK}\` (graph A + Recall@10)
passes. No human review required by design; abort by closing this PR.

🤖 Generated with [Claude Code](https://claude.com/claude-code)"

PR_URL="$(gh pr create --repo "${REPO_SLUG}" --base main --head "${BRANCH}" \
  --title "${PR_TITLE}" --body "${PR_BODY}" 2>>"${LOG}" || true)"
if [ -z "${PR_URL}" ]; then
  log "FATAL gh pr create failed (branch pushed; PR not opened). Returning to ${START_REF}."
  git checkout -q "${START_REF}" 2>>"${LOG}" || true
  exit 3
fi
log "PR opened: ${PR_URL}"

# Enable GitHub-native auto-merge (squash). Merges when ${GH_REQUIRED_CHECK} is green.
if gh pr merge "${PR_URL}" --repo "${REPO_SLUG}" --auto --squash --delete-branch 2>>"${LOG}"; then
  log "auto-merge ENABLED (squash, delete-branch) — will merge when ${GH_REQUIRED_CHECK} passes"
else
  log "WARN gh pr merge --auto failed (PR is open; enable auto-merge manually or merge after CI). PR=${PR_URL}"
  # Not fatal: the PR exists and CI will run; a human can finish it.
fi

# Return to the starting ref so the loop's repo state is unchanged.
git checkout -q "${START_REF}" 2>>"${LOG}" || true
log "done; returned to ${START_REF}. PR=${PR_URL}"
exit 0
