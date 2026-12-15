#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENVFILE="$ROOT/config/gateway.env"
[[ -f "$ENVFILE" ]] || { echo "[FAIL] Copy config/gateway.env.example to $ENVFILE and edit it first." >&2; exit 2; }
C=(docker compose --env-file "$ENVFILE" -f "$ROOT/compose.yaml")
case "${1:-}" in
  up)
    mkdir -p "$ROOT/runtime/security"
    "${C[@]}" config --quiet
    "${C[@]}" up -d --build --wait --wait-timeout 120
    echo '[CHANGED] Application stack converged (Compose up requested)'
    bash "$0" verify
    ;;
  verify)
    "${C[@]}" config --quiet
    "${C[@]}" --profile cloud ps -a
    failed=0
    for service in broker modbus-collector wifi-accelerometer; do
      id="$("${C[@]}" ps -q "$service")"
      if [[ -n "$id" ]] && state="$(docker inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$id")" && [[ "$state" == 'running healthy' || "$state" == 'running none' ]]; then
        echo "[PASS] $service: $state"
      else
        echo "[FAIL] $service: ${state:-missing}"
        failed=1
      fi
      unset state
    done
    if "${C[@]}" exec -T broker mosquitto_pub -h 127.0.0.1 -t iiot/verification -m ok -q 1; then
      echo '[PASS] Broker accepted QoS 1 test message'
    else
      echo '[FAIL] MQTT broker test failed'; failed=1
    fi
    echo '[INFO] Service health does not prove end-to-end Modbus/phone telemetry.'
    exit "$failed"
    ;;
  down)
    "${C[@]}" --profile cloud down
    echo '[CHANGED] Compose down requested; named volumes retained'
    ;;
  logs) exec "${C[@]}" --profile cloud logs -f --tail=80 ;;
  *) exit 2 ;;
esac
