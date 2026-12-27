#!/usr/bin/env bash
# The hosted set-up on your own computer, at https://stratum.localhost with a certificate that the
# browser warns about. Mail is at http://localhost:59025, alarms at http://localhost:59026.
#   ./try.sh up      ./try.sh down (deletes all of it)
set -euo pipefail
cd "$(dirname "$0")/.."
# It deletes all data at the end, and a real server lives in the same folder
if [ -e .env ] && ! grep -q '^APP_HOST=stratum.localhost$' .env; then
  echo "This folder belongs to a real server. Try it in another copy, on another computer" >&2
  exit 1
fi
case ${1:-} in
  up)
    if [ ! -e .env ]; then
      ./prepare.sh stratum.localhost > /dev/null
      sed -i.bak -e 's#^SMTP_URL=.*#SMTP_URL=smtps://mail:1025#' \
        -e 's#^ALERT_EMAIL=.*#ALERT_EMAIL=you@stratum.localhost#' \
        -e 's#^BACKUP_ENDPOINT=.*#BACKUP_ENDPOINT=elsewhere.test#' \
        -e 's#^BACKUP_REGION=.*#BACKUP_REGION=local#' \
        -e 's#^BACKUP_BUCKET=.*#BACKUP_BUCKET=copies#' \
        -e "s#^BACKUP_KEY_ID=.*#BACKUP_KEY_ID=GK$(openssl rand -hex 12)#" \
        -e "s#^BACKUP_KEY_SECRET=.*#BACKUP_KEY_SECRET=$(openssl rand -hex 32)#" .env
      rm .env.bak
      cat >> .env <<'EOF'
TLS=tls internal
BACKUP_VERIFY_TLS=n
COMPOSE_FILE=compose.yaml:try/compose.yaml
EOF
    fi
    docker compose build -q core
    docker compose up -d --build --wait
    ;;
  down) docker compose --profile aside down -v --remove-orphans && rm -rf .env extra.env keys ;;
  *) sed -n '2,5p' "$0" >&2; exit 2 ;;
esac
