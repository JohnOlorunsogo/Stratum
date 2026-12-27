#!/bin/sh
# Alarms go out by email, through the same server as the app's own email. Its address is one line
# in .env, which alertmanager wants in parts.
set -eu
url=${SMTP_URL:?} to=${ALERT_EMAIL:?} from=${MAIL_FROM:?}
plain() { printf '%b' "$(printf '%s' "$1" | sed 's/\\/\\\\/g; s/%\([0-9A-Fa-f][0-9A-Fa-f]\)/\\x\1/g')"; }
quoted() { printf '%s' "$1" | sed "s/'/''/g"; }
scheme=${url%%://*} rest=${url#*://}
rest=${rest%%/*}
user='' secret=''
case $rest in *@*)
  who=${rest%@*} rest=${rest##*@}
  user=$(plain "${who%%:*}") secret=$(plain "${who#*:}") ;;
esac
case $scheme in smtps) tls=true ;; *) tls=false ;; esac
case $rest in *:*) ;; *) if [ "$tls" = true ]; then rest=$rest:465; else rest=$rest:587; fi ;; esac
umask 077
cat > /tmp/alertmanager.yml <<EOF
global:
  smtp_smarthost: '$rest'
  smtp_from: '$(quoted "$from")'
  smtp_require_tls: ${ALERT_TLS:-true}
  smtp_auth_username: '$(quoted "$user")'
  smtp_auth_password: '$(quoted "$secret")'
route:
  receiver: people
  group_by: [alertname]
  group_wait: 10s
  group_interval: 2m
  repeat_interval: 4h
  routes:
    # Always on. Someone outside hears it every 5 minutes, and misses it when it stops
    - matchers: [alertname="StillAlive"]
      receiver: outside
      group_wait: 0s
      group_interval: 1m
      repeat_interval: 4m
receivers:
  - name: outside
  - name: people
    email_configs:
      - to: '$(quoted "$to")'
        send_resolved: true
        headers:
          Subject: '{{ if eq .Status "resolved" }}Over{{ else }}{{ .CommonLabels.level }}{{ end }}: {{ .CommonLabels.alertname }}'
        html: ''
        text: |-
          {{ range .Alerts }}{{ if eq .Status "resolved" }}Over: {{ end }}{{ .Annotations.what }}
          {{ end }}
          What to do is in infra/hosted/RUNBOOK.md, under {{ .CommonLabels.alertname }}.
EOF
if [ -n "${HEARTBEAT_URL:-}" ]; then
  printf "    webhook_configs: [{ url: '%s', send_resolved: false }]\n" "$(quoted "$HEARTBEAT_URL")" \
    > /tmp/outside
  sed -i '/^  - name: outside$/r /tmp/outside' /tmp/alertmanager.yml
fi
[ "$tls" = true ] && sed -i 's/^global:/global:\n  smtp_force_implicit_tls: true/' /tmp/alertmanager.yml
exec /bin/alertmanager --config.file=/tmp/alertmanager.yml --storage.path=/alertmanager \
  --cluster.listen-address= "$@"
