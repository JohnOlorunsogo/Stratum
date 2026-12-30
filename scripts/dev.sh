#!/usr/bin/env bash
# Run every process of the platform together. Ctrl-C stops them all.
set -euo pipefail
cd "$(dirname "$0")/.."
export CORE_REQUESTS_A_MINUTE="${CORE_REQUESTS_A_MINUTE:-2400}"
# Unless .env names the real one, buying is played on this computer
if ! grep -qsE '^CORE_STRIPE_KEY=.' services/core/.env; then
  export CORE_STRIPE_KEY=sk_local CORE_STRIPE_WEBHOOK_SECRET=whsec_local CORE_STRIPE_URL=http://127.0.0.1:58090
  export CORE_STRIPE_PRICES='{"team_month":"price_team_month","team_year":"price_team_year","business_month":"price_business_month","business_year":"price_business_year"}'
  node scripts/stand-in-stripe.mjs 58090 &
fi
# A model to connect for AI: any key, the address http://127.0.0.1:58091/v1, and the model `good`
node scripts/stand-in-model.mjs 58091 &
trap 'trap - EXIT; kill 0' EXIT INT TERM
(cd services/core && exec uv run uvicorn --factory core.app:create_app --port 58000 --no-access-log --reload --reload-dir src) &
(cd services/core && exec uv run watchfiles --filter python 'python -m core.background' src) &
(cd services/core && exec uv run watchfiles --filter python 'python -m core.ai_worker' src) &
(cd services/realtime && exec node --watch --watch-preserve-output src/main.ts) &
(cd apps/web && exec pnpm exec vite) &
# The operator console, a program of its own. Here it takes a passkey of this computer too
(cd services/core && CORE_CONSOLE_TAKES_SYNCED_KEYS=true exec uv run uvicorn --factory core.console.app:create_app --port 58002 --no-access-log --reload --reload-dir src) &
(cd apps/operator && exec pnpm exec vite) &
wait
