#!/bin/bash
# A second database as it was at a moment, apart from the real one. It sends nothing away.
set -euo pipefail
moment=${1:?Which moment? Such as 2027-01-31 14:00:00+00}
data=/aside/data
rm -rf "$data"
install -d -m 700 "$data"
pgbackrest restore --pg1-path="$data" --archive-mode=off --type=time --target="$moment" \
  --target-action=promote
# It refuses to start with fewer connections than the real one has
exec postgres -D "$data" -c max_connections=200 -c archive_mode=off -c listen_addresses='*' -c unix_socket_directories=/tmp
