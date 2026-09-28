#!/usr/bin/env bash
set -euo pipefail

export PATH="/root/.local/bin:${PATH}"
export SKILL_PATH="${SKILL_PATH:-/opt/check-mate}"
export CLAUDE_SKILL_DIR="${CLAUDE_SKILL_DIR:-/opt/check-mate}"

if ! command -v opencode >/dev/null 2>&1; then
  echo "error: opencode CLI is not installed" >&2
  exit 1
fi

if [[ ! -f "${SKILL_PATH}/SKILL.md" ]]; then
  echo "error: check-mate skill missing at ${SKILL_PATH}" >&2
  exit 1
fi

cd /work

if [[ $# -eq 0 ]]; then
  exec opencode
fi
exec "$@"
