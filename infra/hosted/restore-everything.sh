#!/usr/bin/env bash
# On a new server, or after its data was lost: puts back the database and the files.
#   ./restore-everything.sh                              as late as possible, up to a minute before
#   ./restore-everything.sh "2027-01-31 14:00:00+00"     as it was then
# Needs the .env of the old server. It opens the copies; without it they are only noise.
set -euo pipefail
cd "$(dirname "$0")"
[ -e .env ] || { echo "Put the .env of the old server here first" >&2; exit 1; }
docker compose build -q postgres
# Before anything is stopped
if ! docker compose run --rm -T --no-deps backup bash -c '[ ! -e "$PGDATA/PG_VERSION" ]' < /dev/null; then
  cat >&2 <<'TEXT'
There is a database on this server already. Nothing was changed.
If it is damaged, or you want another moment, put it aside first. This keeps it, under a new name:
  docker compose down
  docker run --rm -v stratum-hosted_postgres:/from -v stratum-hosted_postgres-before:/to stratum-postgres cp -a /from/. /to/
  docker volume rm stratum-hosted_postgres
TEXT
  exit 1
fi
if [ "${OLD_SERVER_IS_OFF:-}" != yes ]; then
  echo "If the old server still runs, both would write over the same copies and send the same emails."
  read -r -p "Is it switched off, or is this the same server? Type yes: " answer
  [ "$answer" = yes ] || exit 1
fi
sql() { docker compose exec -T postgres psql -U postgres -XAtqc "$1" < /dev/null; }
docker compose stop web core realtime background ai operator postgres backup 2> /dev/null || true
docker compose run --rm -T --no-deps backup bring-back.sh database "${1:-}" < /dev/null
docker compose up -d --wait postgres garage
# It answers long before it has caught up with the last changes
until [ "$(sql 'SELECT pg_is_in_recovery()')" = f ]; do sleep 2; done
docker compose run --rm -T --no-deps backup bring-back.sh files < /dev/null
# Builds whatever this server does not have yet
docker compose up -d --wait
echo "Back. Sign in and look before you tell people."
echo "Now it makes a full copy of what is here. Until that is done, a second loss would be harder:"
until docker compose exec -T backup copy-away.sh has-full < /dev/null; do sleep 5; done
echo "Done."
