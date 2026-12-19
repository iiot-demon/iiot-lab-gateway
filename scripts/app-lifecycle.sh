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
    "${C[@]}" up -d --no-build --pull missing --wait --wait-timeout 120
    echo '[CHANGED] Application stack converged (Compose up requested)'
    bash "$0" verify --local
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
    if [[ "${2:-}" != --local ]]; then
      if "${C[@]}" exec -T modbus-collector python modbus_collector.py --probe; then
        echo '[PASS] All routed Modbus endpoints responded'
      else
        echo '[FAIL] Routed Modbus probe failed; check Pi route and Debian simulation'; failed=1
      fi
    else
      echo '[INFO] Startup checks local services; run app verify for remote Modbus probes.'
    fi
    echo '[INFO] Phone and cloud telemetry are not verified here.'
    exit "$failed"
    ;;
  down)
    "${C[@]}" --profile cloud down
    echo '[CHANGED] Compose down requested; named volumes retained'
    ;;
  logs) exec "${C[@]}" --profile cloud logs -f --tail=80 ;;
  *) exit 2 ;;
esac
