#!/usr/bin/env bash
# Optional hotspot on SEPARATE Wi-Fi hardware. Never touch the uplink WLAN.
set -euo pipefail
AP_IFACE="${AP_IFACE:-wlan1}"
UPLINK_IFACE="${UPLINK_IFACE:-wlan0}"
AP_SSID="${AP_SSID:-IIOT-LAB}"
AP_IP="${AP_IP:-192.168.20.1/24}"
PROFILE="iiot-android-ap"

[[ "${1:-}" == "--check" || "${1:-}" == "--apply" ]] || {
  echo "Usage: $0 --check | --apply (set HOTSPOT_PASSWORD in environment)" >&2; exit 2;
}
[[ "$AP_IFACE" != "$UPLINK_IFACE" ]] || { echo "Refusing to repurpose management/upstream Wi-Fi" >&2; exit 2; }
ip link show "$AP_IFACE" >/dev/null || { echo "Missing separate Wi-Fi interface $AP_IFACE" >&2; exit 1; }
echo "AP interface: $AP_IFACE; SSID: $AP_SSID; IP: $AP_IP"
echo "Management/upstream: $UPLINK_IFACE (preserved)"
if [[ "$1" == "--check" ]]; then
  echo "Inspect support: nmcli -f GENERAL,WIFI-PROPERTIES device show $AP_IFACE"
  exit 0
fi
[[ "$EUID" == 0 ]] || { echo "Run --apply as root" >&2; exit 1; }
HOTSPOT_PASSWORD="${HOTSPOT_PASSWORD:-}"
[[ "${#HOTSPOT_PASSWORD}" -ge 8 ]] || {
  echo "Set HOTSPOT_PASSWORD in environment (min 8 characters)" >&2; exit 2;
}
nmcli device wifi hotspot ifname "$AP_IFACE" con-name "$PROFILE"   ssid "$AP_SSID" password "$HOTSPOT_PASSWORD"
nmcli connection modify "$PROFILE" ipv4.method shared ipv4.addresses "$AP_IP" ipv4.never-default yes
nmcli connection up "$PROFILE"
echo "Hotspot active. Update config/gateway.env UDP_BIND_IP to the AP IP, then ./lab.sh deploy"
