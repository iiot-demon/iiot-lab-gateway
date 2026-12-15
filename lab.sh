#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
usage() {
  cat <<'HELP'
Pi-local gateway lifecycle (run from the Raspberry Pi checkout):
  ./lab.sh app verify|up|down|logs
  ./lab.sh base verify|up|down
  ./lab.sh ovs verify|up|down
  ./lab.sh base down --confirm-network-down
  ./lab.sh ovs down --confirm-network-down
Aliases: preflight -> base verify; deploy -> app up; verify/logs/down -> app equivalents.
Network mutations require a local console or SSH through the Wi-Fi uplink.
Set GATEWAY_ASK_BECOME_PASS=1 for interactive Ansible sudo.
HELP
}
layer="${1:-}"; action="${2:-}"; confirmation="${3:-}"
case "$layer" in
  help|-h|--help|"") usage; exit 0 ;;
  preflight) layer=base; action=verify ;;
  deploy) layer=app; action=up ;;
  verify|logs|down) action="$layer"; layer=app ;;
  router-check) exec bash "$ROOT/scripts/configure-ot-router.sh" --check ;;
esac
case "$layer:$action" in
  app:up|app:down|app:verify|app:logs|base:up|base:down|base:verify|ovs:up|ovs:down|ovs:verify) ;;
  *) usage >&2; exit 2 ;;
esac
if [[ "$layer" == app ]]; then
  [[ -z "$confirmation" ]] || { usage >&2; exit 2; }
elif [[ "$action" == down ]]; then
  [[ "$confirmation" == --confirm-network-down ]] || { echo '[FAIL] Network teardown requires --confirm-network-down' >&2; exit 2; }
elif [[ -n "$confirmation" ]]; then
  usage >&2; exit 2
fi
[[ "$#" -le 3 ]] || { usage >&2; exit 2; }
# Never reconnect OT from an SSH session carried over it. The remote client
# preserves SSH_CONNECTION; do not invoke this wrapper through sudo.
if [[ "$layer" == base && "$action" != verify ]]; then
  if [[ -n "${SSH_CONNECTION:-}" ]]; then
    read -r peer peer_port local_ip local_port <<< "$SSH_CONNECTION"
    route="$(ip route get "$peer" from "$local_ip")"
    [[ " $route " == *" dev wlan0 "* ]] || {
      echo "[FAIL] Network mutation requires SSH via wlan0, or local console. Route: $route" >&2; exit 2;
    }
  elif [[ -n "${SSH_TTY:-}${SSH_CLIENT:-}" || -n "${SUDO_USER:-}" ]]; then
    echo '[FAIL] Cannot verify management transport; run as login user, not sudo.' >&2; exit 2
  fi
fi
if [[ "$layer:$action" == app:logs ]]; then
  exec bash "$ROOT/scripts/app-lifecycle.sh" logs
fi
command -v ansible-playbook >/dev/null || { echo '[FAIL] Install ansible-core on the Pi first.' >&2; exit 2; }
args=()
if [[ "${GATEWAY_ASK_BECOME_PASS:-0}" == 1 ]]; then args+=(-K); fi
export ANSIBLE_CONFIG="$ROOT/ansible/ansible.cfg"
exec ansible-playbook -i "$ROOT/ansible/inventory.local.ini" \
  "$ROOT/ansible/playbooks/local-lifecycle.yml" \
  -e "lifecycle_layer=$layer lifecycle_action=$action lifecycle_confirmation=$confirmation" "${args[@]}"
