#!/usr/bin/env bash
# Explicitly configure a Raspberry Pi's dedicated eth0 as a NetworkManager
# "shared" connection. NetworkManager provides DHCP/DNS/NAT toward wlan0.
# It never modifies or reconnects the existing WLAN uplink.
set -euo pipefail
OT_IFACE="${OT_IFACE:-eth0}"
UPLINK_IFACE="${UPLINK_IFACE:-wlan0}"
OT_CIDR="${OT_CIDR:-192.168.10.1/24}"
PROFILE="${OT_PROFILE:-iiot-ot-shared}"

usage() {
  echo "Usage: $0 --check | --apply"
  echo "OT=$OT_IFACE $OT_CIDR; upstream=$UPLINK_IFACE; management Wi-Fi preserved"
}
[[ "${1:-}" == "--check" || "${1:-}" == "--apply" ]] || { usage; exit 2; }
[[ "$OT_IFACE" != "$UPLINK_IFACE" ]] || { echo "Refusing: OT and uplink interface are identical" >&2; exit 2; }
ip link show "$OT_IFACE" >/dev/null
ip link show "$UPLINK_IFACE" >/dev/null
command -v nmcli >/dev/null || { echo "NetworkManager/nmcli is required" >&2; exit 1; }
ip -4 addr show dev "$UPLINK_IFACE" | grep -q 'inet ' || {
  echo "Refusing: uplink $UPLINK_IFACE has no IPv4 management address" >&2; exit 1;
}
ip -4 route show default | grep -Eq " dev $UPLINK_IFACE( |$)" || {
  echo "Refusing: default upstream route is not via $UPLINK_IFACE" >&2; exit 1;
}
echo "OT interface: $OT_IFACE; desired gateway: $OT_CIDR"
echo "Uplink: $UPLINK_IFACE (untouched)"
echo "Current OT address:"
ip -brief -4 addr show "$OT_IFACE"
ACTIVE="$(nmcli -g GENERAL.CONNECTION device show "$OT_IFACE" | head -n1 || true)"
echo "Current NetworkManager profile: ${ACTIVE:-none}"
if [[ "$1" == "--check" ]]; then
  echo "Read-only. Use sudo $0 --apply after stable Ethernet and SSH verification."
  exit 0
fi
[[ "$EUID" == 0 ]] || { echo "Run --apply as root." >&2; exit 1; }
if [[ -n "$ACTIVE" && "$ACTIVE" != "--" ]]; then
  PROFILE="$ACTIVE"
else
  if ! nmcli -g connection.id connection show "$PROFILE" >/dev/null 2>&1; then
    nmcli connection add type ethernet ifname "$OT_IFACE" con-name "$PROFILE"       connection.autoconnect yes
  fi
fi
# Modifies an EXISTING eth0 profile if active; does not touch wlan0.
nmcli connection modify "$PROFILE"   connection.interface-name "$OT_IFACE"   ipv4.method shared   ipv4.addresses "$OT_CIDR"   ipv4.never-default yes   ipv6.method disabled
nmcli connection up "$PROFILE"
echo "OT NAT/DHCP active via NetworkManager; verify: ip route; nmcli connection show --active"
echo "This does not prove Ethernet reliability or internet reachability from OT clients."
