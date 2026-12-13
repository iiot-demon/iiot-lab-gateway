# Wazuh Cloud integration — later increment

The initial insecure profile provides only JSONL events from invalid UDP packets, written to `runtime/security/events.jsonl`. No agent or cloud credentials are shipped.

To connect to hosted Wazuh Cloud later:

1. Create a Wazuh Cloud deployment and obtain the provider-generated **agent enrollment command** and supported package for Pi's architecture. Do not copy tokens into Git.
2. Install the agent on the Raspberry Pi **host OS**; the central manager remains in Wazuh Cloud.
3. Add the provided `wazuh/localfile-snippet.xml` `<localfile>` block under the existing agent `<ossec_config>` and restart the agent.
4. In the cloud ruleset editor, add custom matching rule(s) for `event_type=iiot_invalid_udp_packet`.
5. Test using a malformed datagram; verify its JSON event appears in the cloud.

Do not ship every accelerometer sample to Wazuh. Node-RED gets process telemetry; Wazuh gets host and security events.

No claim that custom rules, agent enrollment, Suricata monitoring or cloud detection are currently active.
