#!/bin/bash
# Launcher for the warm Munger/Buffett vault brain server (LaunchAgent target).
#
# Sources project secrets from .env (NEVER hardcoded in the plist), then execs
# the warm server. launchd owns the process lifecycle (RunAtLoad + KeepAlive).
#
# Logs (stdout+stderr) are ALSO redirected by the plist; this script keeps the
# exec in the foreground so launchd can supervise/restart it.
set -euo pipefail

REPO_ROOT="/Users/Dhiraj/dev/invest"
PYTHON="${REPO_ROOT}/.venv/bin/python"
SERVER="${REPO_ROOT}/data/scripts/33_brain_server.py"
PORT="${BRAIN_SERVER_PORT:-8077}"
HOST="${BRAIN_SERVER_HOST:-127.0.0.1}"

# Load env (Azure creds etc.) without leaking into the plist.
if [ -f "${REPO_ROOT}/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.env"
  set +a
fi

echo "[brain_server_launch] $(date '+%Y-%m-%dT%H:%M:%S') starting on ${HOST}:${PORT}" >&2
exec "${PYTHON}" "${SERVER}" serve --host "${HOST}" --port "${PORT}"
