# IIoT Lab Gateway

Raspberry Pi edge/security gateway for the `iiot-demon` industrial IoT laboratory.

## Scenario 1 — intentionally insecure, isolated lab

- **Ansible management:** the Debian VM (`192.168.10.3`) connects to `yhwach@192.168.10.1` on Pi `eth0` over the OT Ethernet link. This intentionally shares OT and management in Scenario 1.
- **Upstream/recovery:** Pi `wlan0` stays on the existing home Wi-Fi (currently `192.168.0.62`); it provides upstream internet and a *fallback* SSH access path, not the primary Ansible transport. **Never reconfigure this connection automatically.** DHCP can change its IP.
- **OT:** `eth0`, `192.168.10.1/24`. Ethernet to the Arch host (`192.168.10.2`) and VirtualBox-bridged Debian VM (`192.168.10.3`).
- **NAT / DHCP for OT:** NetworkManager IPv4 `shared` on `eth0`, providing OT client DHCP/DNS/NAT via the current default route over `wlan0`. Set Debian's default route through Pi *only if you intentionally want Pi-controlled OT egress*.
- **Android:** UDP accelerometer receiver. Initially the phone can reach `wlan0:5005` from the same home Wi-Fi. A **separate Wi-Fi AP interface** (e.g. USB `wlan1`) can create an isolated `192.168.20.0/24` hotspot later. The same radio `wlan0` is never repurposed for AP while it is SSH management/uplink.
- **Edge apps:** Mosquitto MQTT broker, Modbus-to-MQTT collector, UDP-to-MQTT phone receiver. Runs as Docker Compose.
- **Security baseline:** anonymous/plaintext MQTT, unauthenticated UDP, unauthenticated Modbus. No IDS, Wazuh enrollment, or automated remediation in this initial version; these belong to later hardening phases.

**Safety:** Keep OT traffic in a physically controlled lab, never expose these services to the public internet. Existing Ethernet packet loss (~90%) must be resolved before treating any successful Modbus probe as reliable.

## Quick start — Ansible from Debian VM (primary workflow)

Prerequisite: fix the current Ethernet packet-loss issue; configure the Debian bridged NIC at `192.168.10.3/24` and Pi `eth0` at `192.168.10.1/24` before connecting. The direct SSH connection does **not** require NAT.

```bash
# On Debian VM, not Pi:
ssh yhwach@192.168.10.1
git clone https://github.com/iiot-demon/iiot-lab-gateway.git
cd iiot-lab-gateway
cp ansible/inventory.example.ini ansible/inventory.ini

ansible -i ansible/inventory.ini gateway -m ping
ansible-playbook -i ansible/inventory.ini ansible/playbooks/preflight.yml
ansible-playbook -i ansible/inventory.ini ansible/playbooks/bootstrap.yml -K
ansible-playbook -i ansible/inventory.ini ansible/playbooks/deploy.yml -K
ansible-playbook -i ansible/inventory.ini ansible/playbooks/verify.yml -K
```

This deploys the gateway files to `/opt/iiot-lab-gateway` on the Pi. Edit the remote private `config/gateway.env` before deployment if the Pi's current IPs differ; the playbook creates it from the example only when absent. Alternatively, run `lab.sh` directly *on the Pi* for local development (not the same deployment path).

See [docs/debian-controller.md](docs/debian-controller.md) for all prerequisites and connectivity checks.

**Router/NAT changes are separate and optional.** Ansible deployment over `192.168.10.1` works without NAT. Only after Ethernet is reliable and you have a separate Wi-Fi recovery path, you may apply the router playbook from Debian with explicit approval:

```bash
ansible-playbook -i ansible/inventory.ini ansible/playbooks/router.yml -K -e gateway_allow_router_changes=true
```

That may briefly disconnect SSH over `eth0`. It never repurposes `wlan0`. See [docs/networking.md](docs/networking.md).

Optional additional Wi-Fi hotspot requires a second interface; see [docs/hotspot.md](docs/hotspot.md).

The Ansible controller is Debian on the OT segment. The playbooks do not automatically reconfigure the Pi's Wi-Fi uplink. This shared OT/management design is a deliberate insecure-baseline limitation.

## Design ownership

- [iiot-lab-devices](https://github.com/iiot-demon/iiot-lab-devices): sensors, plant, controller implementation and Android app.
- [iiot-lab-infra](https://github.com/iiot-demon/iiot-lab-infra): Debian VM simulation deployment and exposed Modbus ports.
- **This repository:** Raspberry Pi networking, MQTT, collectors, access controls / IDS in later scenario.
- Future `iiot-lab-cloud`: Node-RED and Wazuh Cloud monitoring.

Run `./lab.sh verify` to test local MQTT/receiver state. It cannot certify process control, Ethernet quality, or end-to-end communications until a live Pi is tested.
