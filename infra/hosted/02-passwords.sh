#!/bin/sh
# The roles are made with the passwords of local use. This gives them their own before anyone can
# connect: at this point the server listens to nothing but this script. RUNBOOK.md, "Somebody got
# in", runs it again to give them new ones.
set -eu
for pair in postgres:POSTGRES_PASSWORD core_owner:DB_OWNER core_app:DB_APP core_relay:DB_RELAY core_operator:DB_OPERATOR \
  openfga:DB_OPENFGA polis:DB_POLIS; do
  eval "secret=\${${pair#*:}:?}"
  printf "ALTER ROLE %s PASSWORD '%s';\n" "${pair%%:*}" "$secret"
done | psql -v ON_ERROR_STOP=1 -q -U postgres
psql -q -U postgres -c 'DROP DATABASE IF EXISTS core_test'
