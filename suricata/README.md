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

## Wazuh integration

Optional staging of the existing gateway Wazuh security profile:

```bash
cd ~/iiot-lab-gateway/wazuh
ansible-playbook playbooks/up.yaml -e wazuh_collect_suricata=true -K
ansible-playbook playbooks/verify.yaml -e wazuh_collect_suricata=true -K
```

Staging alone does not install or enroll the Wazuh agent. Once the Pi is
enrolled in Wazuh Cloud, with the agent and IDS running, activate only EVE
collection with the following separate playbook:

```bash
ansible-playbook playbooks/suricata-up.yaml -K
```

It checks for exactly one existing JSON localfile for
`/var/log/iiot-suricata/eve.json`, inserts one if absent, validates the
agent configuration with the installed logcollector, backs up the old
configuration, and restarts the agent only if needed. Conflicting entries
require manual review. Enrollment credentials, manager settings, and other
agent configuration are not replaced. See [Wazuh preparation](../wazuh/README.md)
for the remaining optional SCA/FIM/audit settings. Do not separately add a
duplicate EVE localfile via agent-group configuration.

On the management side, enable the native Suricata integration if required
by the deployed Wazuh version. In the Wazuh dashboard, inspect the agent's
Suricata alerts and filter by signature IDs 4200001–4200004. Wazuh 4.x
includes native JSON rules for Suricata; newer releases may require enabling
the Suricata integration through Ruleset management. See the [Wazuh
Suricata integration documentation](https://documentation.wazuh.com/current/proof-of-concept-guide/integrate-network-ids-suricata.html).
No Cloud-side rule change or enrollment is automated.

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
