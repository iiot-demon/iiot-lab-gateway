# IIoT Lab Gateway

Raspberry Pi edge/security gateway for the `iiot-demon` industrial IoT laboratory.

## Distributed startup

This checkout is the only repository required on the Pi. From its root run
`bash stack.sh prepare` to check the saved Wi-Fi uplink and start the existing
Docker and OVS services. When Wi-Fi is down select the saved management
profile by name. Do not select the phone AP. Preparation never changes eth0.

Use the parent project's `bash up.sh` (Scenario 1) or `bash up.sh secure`
(Scenario 2) on Debian for the full coordinated workflow. The latter checks
the Pi PKI bundle, stops the prior gateway apps and dedicated phone AP,
applies the local VLAN policy, then verifies encrypted traffic. It preserves
named volumes and does not change host hardening, Wazuh or IDS configuration.
Use the Wi-Fi SSH address or console if the Ethernet profile must change.

Secure preparation tests the complete nftables policy with `nft -c` before
stopping Scenario 1. It prefers native bridge filtering. If the kernel
rejects bridge metadata or bridge connection tracking, the Pi uses
`br_netfilter` and stateful inet rules for IP traffic switched inside the
DMZ. This requires the bridge IP hooks to be available (on a dedicated Pi,
load the module with `sudo modprobe br_netfilter` if missing). The link unit
enables both hooks on `br-iiot-s2` and verification checks both. The plays
do not write global bridge sysctls. Only the collector and forwarder may
open MQTT connections to the broker. The compatibility path filters IP
traffic, not arbitrary Ethernet frames. Keep the DMZ dedicated to the
three hardened containers with all Linux capabilities dropped.

To run the secure prerequisite checks without stopping applications:

    bash stack.sh prepare secure

For local network maintenance after stopping workloads:

    net=(-i raspberry-host/host.ini -i ovs-host/host.ini)
    ansible-playbook "${net[@]}" secure/network/pi-up.yaml -K
    ansible-playbook "${net[@]}" secure/network/pi-verify.yaml -K

## Scenario 1 — VXLAN local Ansible workflow (recommended)

Start the complete insecure gateway with one Ansible invocation:

```bash
cd ~/iiot-lab-gateway/insecure
ansible-playbook up.yaml -K
```

See [complete startup](insecure/README.md) for prerequisites and [Pi VXLAN deployment](docs/pi-vxlan.md) for individual layer operations. Configure `raspberry-host`,
`ovs-host` and `gateway` in that order, then optionally [wifi-ap](wifi-ap/README.md). The physical Ethernet is transport
only (Pi 192.168.10.1, Debian 192.168.10.2). The OT overlay is 172.30.88.0/24.
The legacy routed workflow below remains for compatibility; do not mix it
with VXLAN.

## Prebuilt gateway images

GitHub Actions validates the repository, then publishes the shared service
image for Linux ARM64 and AMD64 to GHCR on successful main builds.
The three Python services share this image; the Mosquitto broker uses its
upstream image. Deployment uses cached images if present, pulls missing
images, and never builds on the Pi.

Wait for the [Actions workflow](https://github.com/iiot-demon/iiot-lab-gateway/actions)
to publish successfully before the first deployment. If the GHCR package is
private, authenticate as the root Docker user on the Pi with a classic PAT
with `read:packages` and package access (`sudo docker login ghcr.io`).
Alternatively, the package owner may intentionally make the package public.

Refresh cached images without restarting services:

```bash
ansible-playbook -i gateway/host.ini gateway/playbooks/images.yaml -K
```

Then run the relevant gateway, Wi-Fi or cloud up playbook to apply the new
image. For reproducible deployments, select a CI-published commit tag via
`-e gateway_image=ghcr.io/iiot-demon/iiot-lab-gateway:sha-COMMIT_SHA`
on the images and up playbooks (use the same image reference for each layer).
Legacy Compose paths can set `GATEWAY_IMAGE` directly. Offline hosts can
receive a matching-architecture image via Docker save/load with the same tag;
the deployment reuses it without a registry connection when all required
images are already cached.

## Legacy Scenario 1 — routed baseline

- **SSH orchestration:** the Debian VM (`192.168.10.3`) connects to `yhwach@192.168.10.1` on Pi `eth0` over the OT Ethernet link. This intentionally shares OT and management in Scenario 1.
- **Upstream/recovery:** Pi `wlan0` stays on the existing home Wi-Fi (currently `192.168.0.62`); it provides upstream internet and a *fallback* SSH access path, the required recovery transport for remote base mutations. **Never reconfigure this connection automatically.** DHCP can change its IP.
- **OT:** `eth0`, `192.168.10.1/24`. Ethernet to the Arch host (`192.168.10.2`) and VirtualBox-bridged Debian VM (`192.168.10.3`).
- **Optional legacy NAT / DHCP for OT:** NetworkManager IPv4 `shared` on `eth0`, providing OT client DHCP/DNS/NAT via the current default route over `wlan0`. Set Debian's default route through Pi *only if you intentionally want Pi-controlled OT egress*.
- **Android:** UDP accelerometer receiver. Initially the phone can reach `wlan0:5005` from the same home Wi-Fi. A **separate Wi-Fi AP interface** (e.g. USB `wlan1`) can create an isolated `192.168.20.0/24` hotspot later. The same radio `wlan0` is never repurposed for AP while it is SSH management/uplink.
- **Edge apps:** Mosquitto MQTT broker, Modbus-to-MQTT collector, UDP-to-MQTT phone receiver. Runs as Docker Compose.
- **Security baseline:** anonymous/plaintext MQTT, unauthenticated UDP, unauthenticated Modbus. No IDS, Wazuh enrollment, or automated remediation in this initial version; these belong to later hardening phases.

**Safety:** Keep OT traffic in a physically controlled lab, never expose these services to the public internet. Existing Ethernet packet loss (~90%) must be resolved before treating any successful Modbus probe as reliable.

## Quick start — legacy Pi-local lifecycle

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

## Optional Wazuh endpoint monitoring preparation

Prepare monitoring on the Raspberry Pi itself (not in the parent project or a
container):

```bash
cd ~/iiot-lab-gateway/wazuh
ansible-playbook playbooks/up.yaml -K
ansible-playbook playbooks/verify.yaml -K
```

See [Wazuh preparation](wazuh/README.md) and [future Cloud enrollment](docs/wazuh.md).
The playbooks stage local agent monitoring configuration, SCA and audit rules only;
they do not install or enroll agents or change the insecure startup.

## Optional passive Suricata IDS

Start the [Pi-local Suricata layer](suricata/README.md) after the OVS overlays:

```bash
cd ~/iiot-lab-gateway
ansible-playbook -i suricata/host.ini suricata/playbooks/up.yaml -K
ansible-playbook -i suricata/host.ini suricata/playbooks/verify.yaml -K
```

This is independent of the insecure launcher and Wazuh Cloud. It mirrors only
traffic visible on the Pi and writes alert-only EVE JSON for the Wazuh agent.
Stop the IDS before tearing down the OVS overlays.

## Scenario 2 — opt-in Pi host hardening

After recovering the Pi storage, follow [host hardening](hardening/README.md).
The Pi-local profile includes key-only SSH, a scoped host firewall, kernel
restrictions, bounded persistent logging, audit watches and a timed rollback.
It is independent of the insecure launcher and PKI lifecycle; explicit live
acceptance is required before confirming.
