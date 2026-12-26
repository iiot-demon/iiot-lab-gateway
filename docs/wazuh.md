# Wazuh Cloud integration — Raspberry Pi gateway

The Wazuh agent belongs on the Raspberry Pi host OS. The independent preparation
layer is [wazuh/](../wazuh/README.md). Run locally from the gateway checkout:

```bash
cd ~/iiot-lab-gateway/wazuh
ansible-playbook playbooks/up.yaml -K
ansible-playbook playbooks/verify.yaml -K
```

This stages monitoring artifacts only. The gateway already writes invalid UDP
packet security events to `runtime/security/events.jsonl` in its checkout; the
role derives the actual path. The earlier `localfile-snippet.xml` is a legacy
example for deployments under `/opt`; prefer the generated configuration fragment.

When Wazuh Cloud is provisioned, use the provider-generated enrollment settings
for the Pi architecture and the deployed agent version. Keep keys outside Git,
review and merge the staged fragment into the enrolled agent's existing local
configuration, then validate the security event ingestion and create Cloud-side
rules (starting with `iiot_invalid_udp_packet`). See the preparation README for
full activation and verification steps.

Do not ship every accelerometer sample to Wazuh. Node-RED gets process telemetry;
Wazuh gets host and security events. Cloud connectivity must never be required
for local process control. The [Pi-local Suricata layer](../suricata/README.md) emits alert-only EVE JSON. On an enrolled agent, run `ansible-playbook playbooks/suricata-up.yaml -K` from `wazuh/` to safely add its log source, then enable/verify the Suricata integration in the Cloud dashboard. No Cloud enrollment or live Cloud ingestion is claimed active yet.
