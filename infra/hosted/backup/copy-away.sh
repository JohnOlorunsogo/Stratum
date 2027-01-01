#!/bin/bash
# Runs beside the database for ever. The database itself sends away every minute what changed; this
# adds a full copy each day and the files every ten minutes, and writes down when each last worked.
set -uo pipefail
. /usr/local/bin/places.sh
DAYS=35
# The provider may count requests and refuse more in a day, so nothing here asks it without need
last=0 cleaned=

wrote() { # what, seconds since 1970
  printf 'stratum_backup_finished_seconds{what="%s"} %s\n' "$1" "$2" > "/measures/$1.new"
  mv "/measures/$1.new" "/measures/$1.prom"
}
# From the copies themselves, so a new server or a changed address cannot hide that there are none.
# After a restore the database goes on along another line. Copies from before do not lead there, so
# they do not count, and a new one is made at once
last_full() {
  local said
  said=$(pgbackrest info --output=json) || return
  psql -XAtq -d postgres -v ON_ERROR_STOP=1 -v said="$said" <<'SQL'
SELECT coalesce(max((b #>> '{timestamp,stop}')::bigint), 0)
FROM jsonb_path_query(:'said'::jsonb, '$[*].backup[*]') b
WHERE NOT coalesce((b ->> 'error')::boolean, false)
  AND left(b #>> '{archive,stop}', 8) = left(pg_walfile_name(pg_current_wal_lsn()), 8)
SQL
}

# Whether no files means that they are lost, and not that people deleted the last one
lost_files() {
  psql -XAtq -v ON_ERROR_STOP=1 -d core <<'SQL'
SELECT EXISTS (SELECT FROM file.version) OR NOT EXISTS (SELECT FROM identity.organization)
SQL
}

copy_files() {
  local here there
  here=$(rclone lsf -R --files-only --fast-list live:files | sed -n 1p) || return
  if [ -z "$here" ]; then
    there=$(rclone lsf -R --files-only --fast-list safe:now 2> /dev/null | sed -n 1p)
    if [ -n "$there" ] && [ "$(lost_files)" != f ]; then
      echo "The files are not here but there are copies. Is this server waiting to be restored?" >&2
      return 1
    fi
  fi
  # Without --fast-list it asks once for each folder, and each document with pages is one
  rclone sync live:files safe:now --backup-dir "safe:gone/$(date -u +%F)" --size-only \
    --fast-list --transfers 8 --stats-one-line --stats 0 || return
  wrote files "$(date +%s)"
  [ "$cleaned" = "$(date -u +%F)" ] && return
  local oldest day
  oldest=$(date -u -d "$DAYS days ago" +%F)
  for day in $(rclone lsf --dirs-only safe:gone 2> /dev/null | tr -d /); do
    if [[ $day < $oldest ]]; then rclone purge "safe:gone/$day" || return; fi
  done
  cleaned=$(date -u +%F)
}

# When too many changes wait to be sent, the oldest are dropped so that the disk does not fill:
# PGBACKREST_ARCHIVE_PUSH_QUEUE_MAX, of 64 files to the GiB. No copy leads past such a gap, so a new
# one is due at once
note_gap() {
  local waiting
  waiting=$(psql -XAtq -d postgres \
    -c "SELECT count(*) FROM pg_ls_archive_statusdir() WHERE name LIKE '%.ready'") || return
  ((waiting < ${PGBACKREST_ARCHIVE_PUSH_QUEUE_MAX%GiB} * 64 - 2)) || touch /measures/gap
}

is_due() { [ -e /measures/gap ] || (($(date +%s) - ${last:-0} > 24 * 3600 - 300)); }

copy_database() {
  note_gap
  if is_due; then
    last=$(last_full)
    if is_due && pgbackrest backup --type=full; then
      rm -f /measures/gap
      last=$(last_full)
    fi
  fi
  ((${last:-0} > 0)) && wrote database "$last"
}

# After each start the database does not send by itself what is under a minute old until its first
# checkpoint, five minutes later (seen with 18.7). So it is also asked to from here
send_changes() {
  while :; do
    psql -XAtq -d postgres > /dev/null <<'SQL'
SELECT pg_switch_wal() FROM pg_stat_archiver
WHERE coalesce(last_archived_time, '-infinity') < now() - interval '50 seconds'
  AND pg_walfile_name(pg_current_wal_lsn()) > coalesce(last_archived_wal, '') COLLATE "C"
  AND (pg_walfile_name_offset(pg_current_wal_insert_lsn())).file_offset > 1000
SQL
    sleep 10
  done
}

case ${1:-} in
  files) copy_files; exit ;;  # Now, without waiting
  has-full) full=$(last_full) && ((${full:-0} > 0)); exit ;;
esac

trap 'kill $(jobs -p) 2> /dev/null; exit 0' TERM INT
until pgbackrest stanza-create; do
  echo "The place for backups does not answer. Trying again in a minute" >&2
  note_gap
  sleep 60 & wait $!
done
send_changes &
while :; do
  copy_database
  copy_files
  sleep 600 & wait $!
done
