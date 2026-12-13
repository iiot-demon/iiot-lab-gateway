# Android sensor hotspot — optional USB Wi-Fi interface

**Do not turn `wlan0` into an AP while SSH management and upstream are using it.** A second supported Wi-Fi interface is required (`wlan1` in examples).

1. Connect compatible USB Wi-Fi adapter and ensure `ip link show wlan1` works.
2. Install/verify `network-manager` and `dnsmasq-base`; the latter is needed for IPv4 shared mode.
3. `./scripts/configure-hotspot.sh --check` (non-mutating).
4. Set `HOTSPOT_PASSWORD` as a private environment variable; do not commit it.
5. `sudo --preserve-env=HOTSPOT_PASSWORD ./scripts/configure-hotspot.sh --apply`.
6. Change `UDP_BIND_IP=192.168.20.1` in `config/gateway.env` and restart Compose using `./lab.sh deploy`.
7. Join Android to SSID `IIOT-LAB`, set destination `192.168.20.1:5005`, and verify UDP packets with `sudo tcpdump -ni wlan1 udp port 5005`.

The hotspot is *not automatically* a real IEEE 802.1Q VLAN. NetworkManager shared mode creates an independent routed IPv4 subnet and provides DHCP/DNS/NAT. The Android UDP payload is unauthenticated by design in Scenario 1.

NetworkManager may automatically select AP cipher, channel and radio mode based on driver support. Some Wi-Fi adapters do not support AP mode; check `iw list` and driver capabilities before purchasing hardware.
