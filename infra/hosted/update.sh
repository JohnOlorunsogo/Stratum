#!/usr/bin/env bash
# Brings this server to the version that is checked out here: git pull && ./update.sh
# Also back to an older one: git checkout THAT && ./update.sh
# People go on working. If something fails before the last step, the old version is still there.
set -euo pipefail
cd "$(dirname "$0")"
docker compose build
docker compose up -d --no-recreate --wait postgres openfga valkey garage
docker compose run --rm -T migrate < /dev/null
old=$(docker compose ps -q core)
if [ -n "$old" ]; then
  # New copies beside the old ones, then the old ones go, each after its last answer
  now=$(printf '%s\n' "$old" | wc -l)
  docker compose up -d --no-deps --no-recreate --scale core=$((now + 2)) --wait core
  for one in $old; do
    docker stop -t 30 "$one" > /dev/null
    docker rm "$one" > /dev/null
  done
fi
docker compose up -d --wait
# It reads whom to watch, and when to call, only as it starts
docker compose restart prometheus
# What this version replaced, or each one leaves gigabytes behind. Going back builds it again
docker image prune -f --filter label=com.docker.compose.project=stratum-hosted > /dev/null || true
docker builder prune -f --filter until=168h > /dev/null || true
echo "This server runs $(git describe --always --dirty 2> /dev/null || echo 'the new version')"
