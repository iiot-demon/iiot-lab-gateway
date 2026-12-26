#!/usr/bin/env bash
# Pi-only PKI application lifecycle. Existing OVS layers must already be up.
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
[[ $EUID -eq 0 ]] || { echo "Run on the Pi with sudo and explicit IIOT_PKI_DIR" >&2; exit 1; }
unset COMPOSE_PROJECT_NAME COMPOSE_PROFILES COMPOSE_FILE COMPOSE_ENV_FILES
export COMPOSE_DISABLE_ENV_FILE=1
# Gateway runs its existing rootful local daemon, never a remote context.
unset DOCKER_CONTEXT
export DOCKER_HOST=unix:///var/run/docker.sock
compose=(docker compose --project-directory "$root" -f "$root/compose.secure.yaml")
preflight() {
  : "${IIOT_PKI_DIR:?Set the absolute private gateway certificate bundle path}"
  python3 "$root/secure/check-pki.py" gateway-broker gateway-health gateway-collector gateway-modbus gateway-forwarder-source gateway-forwarder-target
  systemctl is-active --quiet iiot-s2.service iiot-s2-links.service
  for ip in 172.30.88.1/24 172.30.99.1/24; do
    ip -4 -o addr show | grep -Fq " $ip " || { echo "Missing overlay address: $ip" >&2; return 1; }
  done
  [[ -z "$(docker ps -aq --filter label=com.docker.compose.project=iiot-gateway-s1)" ]] || { echo "Stop and remove the insecure gateway containers first (retain volumes)." >&2; return 1; }
  "${compose[@]}" config --quiet
}
case "${1:-}" in
  preflight) preflight ;;
  up) preflight; "${compose[@]}" up -d --build --wait --wait-timeout 120; "${compose[@]}" exec -T modbus-collector python modbus_collector.py --probe ;;
  verify) preflight; "${compose[@]}" ps; "${compose[@]}" exec -T modbus-collector python modbus_collector.py --probe ;;
  down) : "${IIOT_PKI_DIR:?Set bundle path}"; "${compose[@]}" down ;;
  *) echo "Usage: sudo env IIOT_PKI_DIR=/absolute/path bash secure/lifecycle.sh preflight|up|verify|down"; exit 2 ;;
esac
