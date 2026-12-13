# IIoT Lab Gateway

Raspberry Pi edge/security gateway for the `iiot-demon` industrial IoT laboratory.

## Scenario 1 — intentionally insecure, isolated lab

- **Management/uplink:** `wlan0`, existing home Wi-Fi, initially `192.168.0.62` (SSH: `yhwach@192.168.0.62`). **Never reconfigure this connection automatically.** DHCP may change the IP.
- **OT:** `eth0`, `192.168.10.1/24`. Ethernet to the Arch host (`192.168.10.2`) and VirtualBox-bridged Debian VM (`192.168.10.3`).
- **NAT / DHCP for OT:** NetworkManager IPv4 `shared` on `eth0`, providing OT client DHCP/DNS/NAT via the current default route over `wlan0`. Set Debian's default route through Pi *only if you intentionally want Pi-controlled OT egress*.
- **Android:** UDP accelerometer receiver. Initially the phone can reach `wlan0:5005` from the same home Wi-Fi. A **separate Wi-Fi AP interface** (e.g. USB `wlan1`) can create an isolated `192.168.20.0/24` hotspot later. The same radio `wlan0` is never repurposed for AP while it is SSH management/uplink.
- **Edge apps:** Mosquitto MQTT broker, Modbus-to-MQTT collector, UDP-to-MQTT phone receiver. Runs as Docker Compose.
- **Security baseline:** anonymous/plaintext MQTT, unauthenticated UDP, unauthenticated Modbus. No IDS, Wazuh enrollment, or automated remediation in this initial version; these belong to later hardening phases.

**Safety:** Keep OT traffic in a physically controlled lab, never expose these services to the public internet. Existing Ethernet packet loss (~90%) must be resolved before treating any successful Modbus probe as reliable.

## Quick start (safe order)

```bash
git clone https://github.com/iiot-demon/iiot-lab-gateway.git
cd iiot-lab-gateway
cp config/gateway.env.example config/gateway.env
# edit: OT_HOST=192.168.10.3, MQTT_BIND_IP, UDP_BIND_IP as appropriate
./lab.sh preflight
./lab.sh deploy
./lab.sh verify
```

**Router configuration is separate and explicit** (only once your Ethernet is stable):

```bash
./lab.sh router-check
sudo ./scripts/configure-ot-router.sh --apply
```

This changes **only `eth0`**, not `wlan0`. It enables a NetworkManager shared connection; validate SSH over Wi-Fi before enabling. See [docs/networking.md](docs/networking.md).

Optional additional Wi-Fi hotspot requires a second interface; see [docs/hotspot.md](docs/hotspot.md).

Ansible scripts are provided under `ansible/`; they do not automatically reconfigure management Wi-Fi.

## Design ownership

- [iiot-lab-devices](https://github.com/iiot-demon/iiot-lab-devices): sensors, plant, controller implementation and Android app.
- [iiot-lab-infra](https://github.com/iiot-demon/iiot-lab-infra): Debian VM simulation deployment and exposed Modbus ports.
- **This repository:** Raspberry Pi networking, MQTT, collectors, access controls / IDS in later scenario.
- Future `iiot-lab-cloud`: Node-RED and Wazuh Cloud monitoring.

Run `./lab.sh verify` to test local MQTT/receiver state. It cannot certify PLC control, Ethernet quality, or end-to-end communications until a live Pi is tested.
