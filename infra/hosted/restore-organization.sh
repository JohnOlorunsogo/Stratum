#!/usr/bin/env bash
# Puts the work of one organization back to a moment in the last 35 days. Nobody else notices,
# apart from emails and notices that come a few minutes late.
#   ./restore-organization.sh 0198c0de-… "2027-01-31 14:00:00+00"
# The id is in the operator console. Its people cannot use it meanwhile, and its owners get an email.
# Who may see what stays as it is now. What was shared with clients then is shared with them again.
set -euo pipefail
cd "$(dirname "$0")"
org=${1:?Which organization? Its id is in the operator console}
export MOMENT=${2:?Which moment? Such as 2027-01-31 14:00:00+00}
aside() { docker compose --profile aside "$@"; }
finish() {
  # The copy holds the data of every firm, so it goes whatever else fails
  aside rm -sfv aside > /dev/null || true
  docker volume rm -f stratum-hosted_aside > /dev/null || true
  docker compose start background ai > /dev/null
}
trap finish EXIT
aside up -d --wait aside
# Its roles and tables may be from before the last update
aside exec -T aside psql -h /tmp -XqU postgres -v ON_ERROR_STOP=1 < ../compose/postgres/02-roles.sql
aside run --rm -T migrate-aside < /dev/null
docker compose stop background ai
files=$(aside run --rm -T restore-one "$org" "$MOMENT" < /dev/null)
# Those that were deleted since come back from the copies
printf '%s\n' "$files" | docker compose run --rm -T --no-deps backup bring-back.sh files -
echo "Done."
