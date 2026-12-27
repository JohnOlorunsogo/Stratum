#!/usr/bin/env bash
# Breaks every rule on purpose, and makes sure that each says what to do
set -euo pipefail
cd "$(dirname "$0")"
docker run --rm -v "$PWD:/w:ro" -w /w --entrypoint promtool prom/prometheus:v3.17.0 \
  test rules rules.test.yml
for name in $(sed -n 's/^ *- alert: //p' rules.yml); do
  grep -q "^## $name$" ../RUNBOOK.md || { echo "RUNBOOK.md says nothing about $name" >&2; exit 1; }
  grep -q "alertname: $name *}\?$" rules.test.yml || { echo "$name is never tried" >&2; exit 1; }
done
echo "Every alarm goes off when it should, and the runbook knows it"
