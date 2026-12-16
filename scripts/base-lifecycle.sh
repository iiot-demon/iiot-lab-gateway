#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
OT=eth0
WAN=wlan0
CIDR=192.168.10.1/24
PROFILE=iiot-ot-base
OT_NET=172.30.88.0/24
OT_NEXT_HOP=192.168.10.3
fail() { echo "[FAIL] $*" >&2; exit 1; }
log() { printf '[%s] %s\n' "$@"; }
active() { nmcli -g GENERAL.CONNECTION device show "$OT"; }
exists() { nmcli -g connection.id connection show id "$PROFILE" >/dev/null 2>&1; }
owned() {
  [[ "$(nmcli -g connection.interface-name connection show id "$PROFILE")" == "$OT" ]] &&
  [[ "$(nmcli -g connection.type connection show id "$PROFILE")" == 802-3-ethernet ]]
}
has_address() {
  ip -4 -j addr show dev "$OT" | jq -e --arg c "$CIDR" 'any(.[].addr_info[]; (.local+"/"+(.prefixlen|tostring))==$c)' >/dev/null
}
route_ok() {
  ip -4 -j route show exact "$OT_NET" | jq -e --arg d "$OT" --arg g "$OT_NEXT_HOP" 'length==1 and .[0].dev==$d and .[0].gateway==$g' >/dev/null
}
route_saved() {
  local r
  r="$(nmcli -g ipv4.routes connection show id "$PROFILE")" || return 1
  [[ "$r" == *"$OT_NET"* && "$r" == *"$OT_NEXT_HOP"* ]]
}
wan_ok() {
  ip -4 -j addr show dev "$WAN" | jq -e 'any(.[].addr_info[]; .scope=="global")' >/dev/null &&
  ip -4 -j route show default | jq -e --arg w "$WAN" 'any(.[]; .dev==$w)' >/dev/null
}
verify() {
  local failed=0 p
  for p in iproute2 jq tcpdump ethtool nftables dnsmasq-base mosquitto-clients curl; do
    if [[ "$(dpkg-query -W -f='${db:Status-Status}' "$p" 2>/dev/null || true)" == installed ]]; then log PASS "Package $p"; else log FAIL "Missing package $p"; failed=1; fi
  done
  for p in ip jq nmcli docker; do command -v "$p" >/dev/null || { log FAIL "Missing command $p"; failed=1; }; done
  if (( failed )) && ! command -v jq >/dev/null; then return 1; fi
  if docker compose version && docker info --format '{{.ServerVersion}}'; then log PASS 'Docker and Compose available'; else log FAIL 'Docker or Compose unavailable'; failed=1; fi
  if nmcli general status; then log PASS 'NetworkManager available'; else log FAIL 'NetworkManager unavailable'; failed=1; fi
  if ip -br link show dev "$OT"; then
    if ip -j link show dev "$OT" | jq -e '.[0].flags | index("UP") != null' >/dev/null; then log PASS "$OT administratively up"; else log FAIL "$OT administratively down"; failed=1; fi
    if ip -j link show dev "$OT" | jq -e '.[0].flags | index("LOWER_UP") != null' >/dev/null; then log PASS "$OT carrier"; else log FAIL "$OT no carrier; check cable"; failed=1; fi
    if has_address; then log PASS "$OT has $CIDR"; else log FAIL "$OT expected $CIDR"; failed=1; fi
    if ip -4 -j route show default dev "$OT" | jq -e 'length==0' >/dev/null; then log PASS 'No OT default route'; else log FAIL 'Unexpected OT default route'; failed=1; fi
    if route_ok; then log PASS "Routed OT $OT_NET via $OT_NEXT_HOP"; else log FAIL "Missing or conflicting OT route $OT_NET via $OT_NEXT_HOP"; failed=1; fi
    if [[ "$(active || true)" == "$PROFILE" ]] && owned &&
       [[ "$(nmcli -g ipv4.method connection show id "$PROFILE")" == manual ]] &&
       [[ "$(nmcli -g ipv4.addresses connection show id "$PROFILE")" == "$CIDR" ]] &&
       [[ "$(nmcli -g ipv4.never-default connection show id "$PROFILE")" == yes ]] &&
       [[ "$(nmcli -g connection.autoconnect connection show id "$PROFILE")" == yes ]] && route_saved; then
      log PASS 'Managed static OT profile active and compliant'
    else log FAIL "Expected managed profile $PROFILE; active: $(active || true)"; failed=1; fi
  else log FAIL "Missing interface $OT"; failed=1; fi
  if wan_ok; then log PASS 'Wi-Fi uplink IPv4 and default route'; else log FAIL 'Wi-Fi uplink missing address or default route'; failed=1; fi
  ip -br -4 addr show || true
  ip -4 route show default || true
  return "$failed"
}
guard() {
  [[ "$EUID" == 0 ]] || fail 'Root required'
  wan_ok || fail 'Wi-Fi uplink is not ready'
  if [[ -n "${SSH_CONNECTION:-}" ]]; then
    read -r peer peer_port local_ip local_port <<< "$SSH_CONNECTION"
    local route
    route="$(ip route get "$peer" from "$local_ip")" || fail 'Cannot determine SSH path'
    [[ " $route " == *" dev $WAN "* ]] || fail "SSH path not via $WAN: $route"
  elif [[ -n "${SSH_CLIENT:-}" ]]; then fail 'Unknown SSH transport'; fi
}
case "${1:-}" in
  verify) verify ;;
  up)
    guard
    ip link show dev "$OT" >/dev/null || fail "Missing $OT"
    current="$(active)"
    [[ -z "$current" || "$current" == -- || "$current" == "$PROFILE" ]] || fail "Foreign active OT profile '$current'; migrate it manually from a console."
    if exists; then owned || fail 'Profile name collision: refusing to modify'; else
      nmcli connection add type ethernet ifname "$OT" con-name "$PROFILE" connection.autoconnect no
      log CHANGED "Created $PROFILE"
    fi
    if verify >/dev/null 2>&1; then log PASS 'Already compliant'; exit 0; fi
    # Never overwrite a route owned by another interface or next hop.
    if [[ -n "$(ip -4 route show exact "$OT_NET")" ]] && ! route_ok; then
      fail "Conflicting route for $OT_NET; inspect manually"
    fi
    running="$(docker ps -q --filter label=com.docker.compose.project=iiot-gateway-s1)"
    [[ -z "$running" ]] || fail 'Stop gateway applications before reactivating OT (app down)'
    nmcli connection modify id "$PROFILE" ipv4.method manual ipv4.addresses "$CIDR" ipv4.gateway "" ipv4.routes "$OT_NET $OT_NEXT_HOP" ipv4.never-default yes ipv6.method disabled connection.autoconnect yes
    nmcli --wait 30 connection up id "$PROFILE" ifname "$OT"
    log CHANGED "Activated $PROFILE"
    verify
    ;;
  down)
    [[ "${2:-}" == --confirm-network-down ]] || fail 'Explicit confirmation required'
    guard
    if ! exists; then log PASS 'Managed profile absent; no changes'; exit 0; fi
    owned || fail 'Profile name collision: refusing teardown'
    if [[ "$(active)" == "$PROFILE" ]]; then
      # Refuse to disrupt the Compose stack bound to the OT address.
      running="$(docker ps -q --filter label=com.docker.compose.project=iiot-gateway-s1)"
      [[ -z "$running" ]] || fail 'Stop gateway applications first (app down)'
      nmcli connection modify id "$PROFILE" connection.autoconnect no
      nmcli --wait 30 connection down id "$PROFILE"
      log CHANGED 'Managed OT connection deactivated'
    elif [[ "$(nmcli -g connection.autoconnect connection show id "$PROFILE")" != no ]]; then
      nmcli connection modify id "$PROFILE" connection.autoconnect no
      log CHANGED 'Disabled managed profile autoconnect'
    else log PASS 'Managed profile already inactive'; fi
    if [[ "$(active)" == "$PROFILE" ]]; then fail 'Managed connection remains active'; fi
    log INFO 'Other profiles, packages, wlan0 and default routes not removed.'
    ;;
  *) exit 2 ;;
esac
