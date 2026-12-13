#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENVFILE="$ROOT/config/gateway.env"
COMPOSE=(docker compose --env-file "$ENVFILE" -f "$ROOT/compose.yaml")
usage() {
  cat <<'HELP'
IIoT Lab Gateway — Scenario 1
  ./lab.sh preflight        # inspect interfaces and Docker; changes nothing
  ./lab.sh router-check     # inspect candidate OT NAT configuration; changes nothing
  sudo ./scripts/configure-ot-router.sh --apply
                            # explicitly configure eth0 as shared/NAT, keep wlan0 unchanged
  ./lab.sh deploy           # start broker + collectors, does NOT change host network
  ./lab.sh verify           # check services and MQTT status
  ./lab.sh logs             # follow service logs
  ./lab.sh down             # stop containers, keep persistent broker data

Copy config/gateway.env.example to config/gateway.env and edit it first.
Hotspot is optional and requires a separate compatible Wi-Fi adapter (e.g. wlan1).
HELP
}
check_env() {
  [[ -f "$ENVFILE" ]] || { echo "Missing $ENVFILE; copy config/gateway.env.example and edit." >&2; exit 1; }
}
case "${1:-}" in
  preflight)
    echo "=== Network addresses ==="
    ip -brief -4 address
    echo "=== Default route ==="
    ip -4 route show default
    echo "=== NetworkManager ==="
    nmcli device status || true
    echo "=== Docker ==="
    docker compose version
    ;;
  router-check)
    bash "$ROOT/scripts/configure-ot-router.sh" --check ;;
  deploy)
    check_env
    mkdir -p "$ROOT/runtime/security"
    "${COMPOSE[@]}" config --quiet
    "${COMPOSE[@]}" up -d --build ;;
  verify)
    check_env
    "${COMPOSE[@]}" ps
    "${COMPOSE[@]}" exec -T broker mosquitto_pub -h 127.0.0.1 -t iiot/verification -m ok
    echo "MQTT broker accepted a local test publication."
    echo "Use a separate mosquitto_sub client for end-to-end topic checks." ;;
  logs)
    check_env
    "${COMPOSE[@]}" logs -f --tail=80 ;;
  down)
    check_env
    "${COMPOSE[@]}" down ;;
  help|-h|--help|"") usage ;;
  *) usage >&2; exit 2 ;;
esac
