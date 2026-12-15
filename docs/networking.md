# Scenario 1 network plan

## Current hardware and addresses

```text
Home Wi-Fi router (192.168.0.1) / Internet
            |
        Wi-Fi uplink
            |
Raspberry Pi wlan0: DHCP 192.168.0.62 (internet + fallback/recovery SSH)
Raspberry Pi eth0 : 192.168.10.1/24 (OT NAT/DHCP via NetworkManager shared)
            |
       Physical Ethernet
            |
Arch eno2: 192.168.10.2/24 (bridge underlay / optional host management)
    |
Debian VirtualBox bridged NIC: 192.168.10.3/24 (OT simulation AND Ansible controller)
    |
    +-- SSH / Ansible to yhwach@192.168.10.1 (Pi eth0)
    | Modbus host published ports
    +-- 15020 temperature
    +-- 15021 level
    +-- 15030 heater
    +-- 15031 valve
```

Android can initially connect via *existing* home Wi-Fi to UDP receiver at the Pi's Wi-Fi IP `192.168.0.62:5005`. Later, a second USB Wi-Fi radio (`wlan1`) can create an isolated IoT AP at `192.168.20.1/24`.

## Routing and NAT

Configure Pi `eth0` using `./lab.sh router-check` then `sudo ./scripts/configure-ot-router.sh --apply`, **only after the physical Ethernet connection is reliable**. `ipv4.method shared` makes NetworkManager supply DHCP/DNS and NAT to Pi's current default connection (`wlan0`). No manual static NAT table needed. A second NetworkManager-shared AP similarly handles its clients.

Debian manages the Pi directly over the shared `192.168.10.0/24` OT Ethernet subnet using SSH/Ansible. No NAT or default route is required for this. With manual Debian address `192.168.10.3/24`, set gateway to `192.168.10.1` **only if you want OT internet egress via the Pi**. DNS must also be set for public name resolution. For isolated OT control, omit default route entirely. Local Debian-to-Pi Modbus needs neither NAT nor a default gateway.

For secure scenario later: remove direct OT internet access or allowlist destinations, introduce VLANs/DMZ/management zones and centralized policy. Insecure baseline remains isolated from production networks.

### Practical limitations

1. **Ethernet instability:** recent Arch ↔ Pi ping showed 90–98% loss. Even with link LEDs and a correct ARP reply occasionally, do not claim reliable OT telemetry until the physical/IP problem is fixed.
2. **Management bypass:** Debian's existing VirtualBox NAT interface can bypass the Pi for updates/egress. Disable that adapter for final controlled experiments.
3. **Mixed management/OT:** Debian's Ansible SSH and Modbus use the same physical Ethernet segment to the Pi in Scenario 1; WLAN SSH is only a fallback. This is intentionally not fully separated.
4. **Home LAN exposure:** NAT allows OT-originated access to upstream home LAN destinations unless the gateway has explicit forwarding restrictions. Do not run attack tests against devices on the home network. Never port-forward insecure MQTT or Modbus through the home router.
5. **WAN IP is DHCP:** `192.168.0.62` may change; verify `ip -4 addr show wlan0` and update `UDP_BIND_IP` when needed.

### Checks

```bash
ip -br -4 addr
ip -4 route
nmcli connection show --active
ping -c 10 -I eth0 192.168.10.2
# from Arch:
ping -c 10 -I eno2 192.168.10.1
# from Pi after Debian static 192.168.10.3:
ping -c 10 192.168.10.3
nc -vz 192.168.10.3 15020
```

The Pi must be able to read Debian's published OT Modbus ports, but the Pi does not participate in the autonomous process control loop.
