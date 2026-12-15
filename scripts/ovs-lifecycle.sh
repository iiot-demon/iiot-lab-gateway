#!/usr/bin/env bash
set -euo pipefail
BR=br-iiot
OWNER=iiot-lab-gateway
fail() { echo "[FAIL] $*" >&2; exit 1; }
present() { ovs-vsctl --timeout=5 br-exists "$BR"; }
owned() {
  local value
  value="$(ovs-vsctl --timeout=5 get Bridge "$BR" external_ids:iiot-owner)" || return 1
  [[ "$value" == "$OWNER" || "$value" == "\"$OWNER\"" ]]
}
empty() {
  local ports addresses
  ports="$(ovs-vsctl --timeout=5 list-ports "$BR")" || return 1
  addresses="$(ip -o addr show dev "$BR" scope global)" || return 1
  [[ -z "$ports" && -z "$addresses" ]]
}
if ! command -v ovs-vsctl >/dev/null; then
  if [[ "${1:-}" == down && "${2:-}" == --confirm-network-down ]]; then echo '[PASS] OVS not installed; no changes'; exit 0; fi
  fail 'Open vSwitch missing; run ovs up'
fi
systemctl is-active --quiet openvswitch-switch || fail 'Open vSwitch service inactive'
ovs-vsctl --timeout=5 show >/dev/null || fail 'OVS database unavailable'
case "${1:-}" in
  verify)
    present || fail "$BR missing"
    owned || fail "$BR not lab-owned"
    empty || fail "$BR has attached ports or global addresses; base mode expects an empty bridge"
    ovs-vsctl --timeout=5 show
    ip -br link show dev "$BR"
    echo "[PASS] Lab-owned empty OVS bridge $BR"
    ;;
  up)
    if present; then owned || fail 'Bridge name collision'; empty || fail 'Bridge has attached ports or global addresses'; echo '[PASS] Already exists'
    else
      if ip link show dev "$BR" >/dev/null 2>&1; then fail "Existing non-OVS interface $BR"; fi
      ovs-vsctl --timeout=5 add-br "$BR" -- set Bridge "$BR" external_ids:iiot-owner="$OWNER"; echo "[CHANGED] Created $BR"; fi
    bash "$0" verify
    ;;
  down)
    [[ "${2:-}" == --confirm-network-down ]] || fail 'Explicit confirmation required'
    if ! present; then echo '[PASS] Bridge absent'; exit 0; fi
    owned || fail 'Refusing to delete unowned bridge'
    empty || fail 'Refusing to delete bridge with attached ports or global addresses'
    ovs-vsctl --timeout=5 del-br "$BR"
    echo "[CHANGED] Deleted $BR; OVS daemon and other bridges retained"
    ;;
  *) exit 2 ;;
esac
