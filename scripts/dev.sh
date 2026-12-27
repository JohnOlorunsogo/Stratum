#!/usr/bin/env bash
# Run every process of the platform together. Ctrl-C stops them all.
set -euo pipefail
cd "$(dirname "$0")/.."
export CORE_REQUESTS_A_MINUTE="${CORE_REQUESTS_A_MINUTE:-2400}"
trap 'trap - EXIT; kill 0' EXIT INT TERM
(cd services/core && exec uv run uvicorn --factory core.app:create_app --port 58000 --no-access-log --reload --reload-dir src) &
(cd services/core && exec uv run watchfiles --filter python 'python -m core.background' src) &
(cd services/realtime && exec node --watch --watch-preserve-output src/main.ts) &
(cd apps/web && exec pnpm exec vite) &
wait
