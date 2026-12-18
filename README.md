# IIoT Lab Gateway

Raspberry Pi edge/security gateway for the `iiot-demon` industrial IoT laboratory.

## Scenario 1 — VXLAN local Ansible workflow (recommended)

See [Pi VXLAN deployment](docs/pi-vxlan.md). Configure `raspberry-host`,
`ovs-host` and `gateway` in that order, then optionally [wifi-ap](wifi-ap/README.md). The physical Ethernet is transport
only (Pi 192.168.10.1, Debian 192.168.10.2). The OT overlay is 172.30.88.0/24.
The legacy routed workflow below remains for compatibility; do not mix it
with VXLAN.

## Legacy Scenario 1 — routed baseline

- **SSH orchestration:** the Debian VM (`192.168.10.3`) connects to `yhwach@192.168.10.1` on Pi `eth0` over the OT Ethernet link. This intentionally shares OT and management in Scenario 1.
- **Upstream/recovery:** Pi `wlan0` stays on the existing home Wi-Fi (currently `192.168.0.62`); it provides upstream internet and a *fallback* SSH access path, the required recovery transport for remote base mutations. **Never reconfigure this connection automatically.** DHCP can change its IP.
- **OT:** `eth0`, `192.168.10.1/24`. Ethernet to the Arch host (`192.168.10.2`) and VirtualBox-bridged Debian VM (`192.168.10.3`).
- **Optional legacy NAT / DHCP for OT:** NetworkManager IPv4 `shared` on `eth0`, providing OT client DHCP/DNS/NAT via the current default route over `wlan0`. Set Debian's default route through Pi *only if you intentionally want Pi-controlled OT egress*.
- **Android:** UDP accelerometer receiver. Initially the phone can reach `wlan0:5005` from the same home Wi-Fi. A **separate Wi-Fi AP interface** (e.g. USB `wlan1`) can create an isolated `192.168.20.0/24` hotspot later. The same radio `wlan0` is never repurposed for AP while it is SSH management/uplink.
- **Edge apps:** Mosquitto MQTT broker, Modbus-to-MQTT collector, UDP-to-MQTT phone receiver. Runs as Docker Compose.
- **Security baseline:** anonymous/plaintext MQTT, unauthenticated UDP, unauthenticated Modbus. No IDS, Wazuh enrollment, or automated remediation in this initial version; these belong to later hardening phases.

**Safety:** Keep OT traffic in a physically controlled lab, never expose these services to the public internet. Existing Ethernet packet loss (~90%) must be resolved before treating any successful Modbus probe as reliable.

## Quick start — Pi-local (primary workflow)

Clone or update this repository **on the Raspberry Pi**. Debian invokes the
Pi-local lifecycle commands over SSH via the infra repository's gateway client.

```bash
sudo apt install ansible-core
cd ~/iiot-lab-gateway
cp -n config/gateway.env.example config/gateway.env
chmod 600 config/gateway.env
# edit config/gateway.env before starting
./lab.sh base verify
./lab.sh base up
./lab.sh ovs up
./lab.sh app up
./lab.sh app verify
```

See [Pi-local lifecycle](docs/pi-local.md) for shutdown, migration, management
transport and package prerequisites. Base mode uses a persistent static OT
profile, without NAT/DHCP. The legacy shared-router option remains separate.

The previous Debian-hosted Ansible push workflow is retained for compatibility
in [docs/debian-controller.md](docs/debian-controller.md), but do not use it
concurrently with the Pi checkout.

## Design ownership

- [iiot-lab-devices](https://github.com/iiot-demon/iiot-lab-devices): sensors, plant, controller implementation and Android app.
- [iiot-lab-infra](https://github.com/iiot-demon/iiot-lab-infra): Debian VM simulation deployment and exposed Modbus ports.
- **This repository:** Raspberry Pi networking, MQTT, collectors, access controls / IDS in later scenario.
- Future `iiot-lab-cloud`: Node-RED and Wazuh Cloud monitoring.

Run `./lab.sh verify` to test local MQTT/receiver state. It cannot certify process control, Ethernet quality, or end-to-end communications until a live Pi is tested.

## Routed OT telemetry

The Pi uses a persistent route to 172.30.88.0/24 via Debian (192.168.10.3).
The collector uses [config/devices.yaml](config/devices.yaml) for direct
read-only Modbus requests to each device on port 5020, no per-device host
port mappings. See [Pi-local lifecycle](docs/pi-local.md#routed-ot-upgrade).

## Debian cloud VXLAN simulation

See [local cloud VXLAN workflow](docs/cloud-vxlan.md) for the separate cloud network and coordinated Ansible deployment.
