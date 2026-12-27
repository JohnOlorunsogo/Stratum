#!/bin/bash
# Used by the restore scripts beside this folder.
#   database [MOMENT]   into an empty server: all of it, as it was then or as late as possible
#   files               all that the database here knows, also what was deleted from the storage since
#   files -             only those named on the lines that come in
set -euo pipefail
. /usr/local/bin/places.sh
case ${1:-} in
  database)
    [ -e "$PGDATA/PG_VERSION" ] && { echo "There is a database already. Left alone." >&2; exit 1; }
    install -d -m 700 "$PGDATA"
    if [ -n "${2:-}" ]; then
      pgbackrest restore --type=time --target="$2" --target-action=promote
    else
      pgbackrest restore
    fi
    ;;
  files)
    # Never simply everything: what people deleted before that moment must stay deleted
    if [ "${2:-}" = - ]; then
      cat > /tmp/wanted
    else
      psql -XAtq -v ON_ERROR_STOP=1 -d core > /tmp/wanted <<'SQL'
SELECT org_id || '/' || id FROM file.version
UNION ALL
SELECT org_id || '/' || id || '/' || n FROM file.version, generate_series(0, jsonb_array_length(pages) - 1) n
UNION ALL
SELECT org_id || '/exports/' || id FROM platform.whole_export;
SQL
    fi
    [ -s /tmp/wanted ] || exit 0
    for from in now $(rclone lsf --dirs-only safe:gone 2> /dev/null | tr -d / | sed 's#^#gone/#'); do
      rclone copy "safe:$from" live:files --ignore-existing --files-from-raw /tmp/wanted --no-traverse \
        --stats 0
    done
    ;;
  *) sed -n '2,6p' "$0" >&2; exit 2 ;;
esac
