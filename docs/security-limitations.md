# Security baseline and later phases

Scenario 1 is deliberately vulnerable **inside a physically controlled lab**.

| Surface | Scenario 1 | Scenario 2 target |
|---|---|---|
| MQTT | plaintext TCP 1883, allow_anonymous=true | TLS, broker ACLs, device identities |
| Phone UDP | no cryptographic integrity/authentication | signed messages, anti-replay, dedicated IoT segment |
| Modbus TCP | reads unencrypted; devices accept unauthenticated write commands | collector allowlist, OT segmentation, detection |
| Linux network | NetworkManager shared OT/IoT NAT to Wi-Fi upstream | default-deny nftables, limited egress, OT/DMZ separation |
| SSH management | existing secure Wi-Fi path left untouched | separate management zone and key-based access |
| Host vulnerability management | not yet instrumented | Wazuh agent + central vulnerability monitoring |
| Intrusion detection | basic JSONL invalid-packet events only | Suricata with verified traffic visibility and Wazuh rules |
| Resilience | no automatic rollback/failover | documented limitation |

**Deliberate safeguards:** initial deployment does not disable SSH authentication, flush firewall rules, expose MQTT to all interfaces, or allow inbound port forwarding from the internet. This protects your existing management connection and home network while still giving an insecure IIoT protocol baseline.

Modbus polling and phone telemetry do **not** participate in process control. A Pi failure must not stop the autonomous Python process controller.

Future Wazuh integration: the receiver writes newline-delimited JSON security events to `runtime/security/events.jsonl`, which can be collected by a host Wazuh agent via a `localfile` config. Wazuh Cloud enrollment and custom rules are **not implemented** here; never place cloud credentials in Git.
