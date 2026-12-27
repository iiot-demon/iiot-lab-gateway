# Passive network IDS — Raspberry Pi gateway

This independent Pi-local Ansible layer uses Suricata with Open vSwitch
mirroring. It can run without Wazuh Cloud, and is not an inline firewall or IPS.
It never changes the OT controller's commands or forwards mirrored packets.
Start the existing gateway OVS layer before deploying this IDS.

```text
Pi br-sim   ── mirror ── iiot-ids-ot    ┐
                                       ├─ Suricata ── EVE JSON ── Wazuh agent ── Cloud
Pi br-cloud ── mirror ── iiot-ids-cloud ┘
```

The two local mirror output ports have no IP addresses; existing forwarding,
VXLANs, brokers and other mirrors are not replaced. The helper requires
gateway-owned bridges and refuses to take over conflicting ports/mirrors.
The independent service is `iiot-suricata.service`. It rechecks its mirror
ports at boot. An already active/enabled stock Suricata service is not taken
over. The playbook will install the distribution package if necessary.

Scenario 1 can restart with the IDS running. Gateway overlay startup and
verification check the installed mirror configuration, ownership and live
capture interfaces before accepting an extra port. The OT bridge accepts
only `iiot-ids-ot` and the cloud bridge accepts only `iiot-ids-cloud` alongside
their respective tunnels. To check just these attachments on the Pi, run
`ansible-playbook -i ovs-host/host.ini ovs-host/playbooks/verify.yaml --tags inspect -K`.
Remove the IDS with its down playbook before tearing down the bridges.

## Deploy and check

Run on the Raspberry Pi, from the gateway checkout (not the parent repo):

```bash
cd ~/iiot-lab-gateway
ansible-playbook -i suricata/host.ini suricata/playbooks/up.yaml -K
ansible-playbook -i suricata/host.ini suricata/playbooks/verify.yaml -K
sudo systemctl status iiot-suricata.service
sudo tail -n 10 /var/log/iiot-suricata/eve.json
sudo tail -n 20 /var/log/iiot-suricata/stats.log
```

An empty EVE file is normal when no rule fires, and zero RX counters can be
normal on idle bridges. Verify mirror RX counters increase during normal
traffic, and monitor capture drops, CPU, memory, and disk usage on the Pi.
No attack or write probe needs to be sent to a running plant.

## Initial IIoT policy signatures

| SID | Detection |
| --- | --- |
| 4200001 | TCP connection attempt to a Modbus device from an unexpected client |
| 4200002 | Modbus write request from outside the approved controller address |
| 4200003 | Connection attempt to the cloud MQTT broker from an unexpected source |
| 4200004 | Connection attempt to the OT MQTT broker from an unexpected source |

These are intentionally small, rate-limited baseline rules, not a full threat
feed. Review the addresses and permitted flows in `vars.yml` for the actual
deployment; update the allowlists when the secure profile, segmentation or
broker access changes. An IP address is not proof of device identity.
Encrypted payloads are not decrypted by Suricata. The IDS only sees frames
which actually cross the Pi's bridges: local traffic switched entirely
inside the Debian OT host, unrelated Wi-Fi/physical interfaces, and other
unmirrored networks are outside its visibility. In particular, controller
writes to devices on the Debian-only bridge may never reach the Pi.
Add a separate passive Debian sensor later if east-west OT coverage is required.

EVE emits alert metadata (no raw packet or payload fields), while local stats
are retained separately. Files live in `/var/log/iiot-suricata`, with root-owned
access and log rotation (7 rotations, size trigger checked when logrotate runs;
this is not a hard disk quota). No remote upload is performed by Suricata.

## Secure profile and local Wazuh handoff

The Pi selects the secure profile when /etc/iiot-s2.nft exists. Reapplying
the gateway network or rolling back refreshes an active IDS. The independent
up and verify playbooks accept `-e suricata_profile=secure` or
`-e suricata_profile=baseline` for controlled testing. The verifier compares
the installed settings and signatures with the selected profile.

The secure profile expects controller 172.30.20.40, MQTT publishers
172.30.30.50–52, the four field devices in 172.30.88.0/24 and the existing
gateway and cloud broker addresses. It retains 4200001, 4200003 and 4200004.
The plaintext write rule 4200002 stays in Scenario 1.

| SID | Scenario 2 observation |
|---|---|
| 4200010 | Recognized cleartext Modbus on a protected device link |
| 4200011 | Cleartext MQTT CONNECT header to a protected broker |
| 4200012 | Direct TCP connection attempt from an OT subnet to the cloud subnet |
| 4200013 | Known publisher contacting the OT broker outside port 1883 |
| 4200014 | Publisher TLS ClientHello header to a different destination |
| 4200015 | Controller contacting a field device outside port 5020 |

Header matches are indicators. They do not authenticate the peer, inspect
encrypted writes or guarantee detection of every protocol variant.
A mirror sees only frames reaching the gateway. Use the broker, controller
and application logs for authorized operations inside TLS sessions.

Run `bash stack.sh monitoring` from the Pi checkout to set up both layers.
See [local agent configuration](../wazuh/README.md) for the separate
post-enrollment step. Keep a single local EVE source per agent.

## Stop, without affecting process forwarding

```bash
cd ~/iiot-lab-gateway
ansible-playbook -i suricata/host.ini suricata/playbooks/down.yaml -K
```

Run before bringing down the OVS layer. This stops/disables the dedicated
service and removes only its owned mirror ports and mirror objects. Logs,
settings, packages, and the Wazuh agent are retained. The gateway OVS
teardown refuses to proceed while this IDS is active. If EVE collection has
been enabled, it remains configured until intentionally removed or adjusted.

## Validation

The GitHub workflow tests the configuration helpers, Ansible syntax,
deployment on temporary OVS bridges, capture RX counters, idempotent mirror
creation, and teardown preserving the existing bridge/ordinary port.
The offline PCAP fixture tests the actual signature engine against synthetic
allowed and unexpected Modbus/MQTT flows; it never sends traffic to a plant.
The Pi, particular installed distribution/architecture, and enrolled Cloud
agent still need a live acceptance test.
