#!/usr/bin/env bash
# Makes .env with new secrets for one server. Run once: ./prepare.sh app.example.com
set -euo pipefail
cd "$(dirname "$0")"
app="${1:?Usage: ./prepare.sh app.example.com}"
[ -e .env ] && { echo ".env exists. Its secrets open the data, so it is left alone." >&2; exit 1; }
secret() { openssl rand -hex "${1:-32}"; }
umask 077
cat > .env <<EOF
# Keep a copy of this file somewhere safe and apart from the backups: they are useless without it.
APP_HOST=$app
FILES_HOST=files.$app
SSO_HOST=sso.$app

# Fill in: the token of the Cloudflare Tunnel that leads here. See "The way in" in README.md
CF_TUNNEL_TOKEN=

# Fill in: where email goes out, such as smtps://user:password@smtp.example.com:465
SMTP_URL=
MAIL_FROM="Stratum <no-reply@$app>"
SUPPORT_EMAIL=support@$app
# Fill in: who gets an email when something goes wrong
ALERT_EMAIL=
# Best: an address that hears every 5 minutes that alarms still work, and writes to you when it
# hears nothing. Services such as healthchecks.io give you one
HEARTBEAT_URL=

# Fill in: where backups go. Any storage that speaks S3, with a bucket of its own for this, and
# best with another company than this server. The address is without https://
BACKUP_ENDPOINT=
BACKUP_REGION=auto
BACKUP_BUCKET=
BACKUP_KEY_ID=
BACKUP_KEY_SECRET=

BACKUP_SECRET=$(secret)
DB_SUPERUSER=$(secret)
DB_OWNER=$(secret)
DB_APP=$(secret)
DB_RELAY=$(secret)
DB_OPERATOR=$(secret)
DB_OPENFGA=$(secret)
DB_POLIS=$(secret)
SECRET_KEY=$(secret)
REALTIME_SECRET=$(secret)
VALKEY_SECRET=$(secret)
OPENFGA_SECRET=$(secret)
STORAGE_KEY_ID=GK$(secret 12)
STORAGE_KEY_SECRET=$(secret)
GARAGE_RPC_SECRET=$(secret)
SAML_KEY=$(secret)
POLIS_ENCRYPTION_KEY=$(secret 16)
POLIS_VERIFIER=$(secret)
POLIS_SESSIONS=$(secret)
EOF
mkdir -p keys && chmod 755 keys
[ -e extra.env ] || cat > extra.env <<'EOF'
# More settings of Core, such as Google, Microsoft, Stripe and phones: services/core/.env.example
# lists them. After a change: docker compose up -d --wait

# The operator console takes passkeys that a password manager or phone keeps. It is reachable only
# from this server. To take only hardware keys: say false, put the root certificates of their makers
# into keys/roots.pem and take the # away
CORE_CONSOLE_TAKES_SYNCED_KEYS=true
# CORE_CONSOLE_KEY_ROOTS=/keys/roots.pem
EOF
echo "Made .env and extra.env. Fill in what it asks for, then: docker compose up -d --build"
