# Raspberry Pi endpoint security monitoring — Wazuh (preparation)

This Pi-local Ansible role prepares monitoring artifacts on the Raspberry Pi
**host**, not in the gateway containers or on Debian. It is independent of the
insecure launcher and follows the other gateway layers. The manager/indexer/dashboard
will be provided by Wazuh Cloud later; no local server is deployed.

## Stage configuration

Requirements: Ansible Core and sudo on Raspberry Pi OS (Debian family).
Run from the existing independent gateway checkout **on the Pi**:

```bash
cd ~/iiot-lab-gateway/wazuh
ansible-playbook playbooks/up.yaml -K
ansible-playbook playbooks/verify.yaml -K
```

The inventory targets localhost only; it is not a distributed playbook.
The role derives the checkout path automatically, so gateway security events
are collected from that checkout instead of a hardcoded /opt path.
The verify playbook checks the staged artifacts only, not a live agent.
There is no down playbook because no service, network or active policy is started.

The playbook is idempotent and only writes the following root-owned artifacts under
`/etc/iiot-security/wazuh/` (override `wazuh_stage_dir` for testing):

- `ossec.conf.fragment.xml` — local Wazuh agent configuration fragment. It is not
  a complete agent configuration and deliberately has no manager identity or credentials.
- `iiot-sca.yml` — gateway-specific local SCA policy.
- `iiot-audit.rules` — proposed auditd watches for existing sensitive configuration paths.

It does **not** install software, alter the firewall, modify an existing agent,
load audit rules, run SCA commands, enable active response, restart services, or connect to Cloud.
No secret contents or enrollment parameters are stored in this repository.

## Monitoring scope

- Syscollector: OS, packages, network interfaces, listening ports, processes,
  users, groups and services. Future Cloud manager matches package inventory
  against CVEs; the agent alone does not perform that correlation.
- FIM: selected SSH, sudo, systemd, nftables, audit and IIoT configuration paths.
  File contents/diffs are not requested by these entries. Review any overlapping
  existing FIM policies before activation. Do not monitor Docker data volumes,
  whole home directories, enrollment key files, or raw plant/phone data.
- SCA: effective global SSH configuration, audit service status, existing IIoT
  cloud guard/table and baseline OVS bridges (Pi). These are targeted
  read-only checks, not proof of correct segmentation. Review SSH Match blocks,
  test recovery access and run real allowed/denied flow tests separately.
- Auditd: narrowly scoped writes and ownership/permission changes to configuration
  files/directories present during staging; no global syscall capture.
- Authentication: existing auth.log if present, otherwise filtered journald.
- Gateway application: existing `runtime/security/events.jsonl` in the gateway checkout,
  or an explicitly configured security-event path.
- Optional network/container inputs are opt-in until their producers exist.

## Optional settings

Set inventory variables or pass JSON extra vars. Do not set these before reviewing
the corresponding logging configuration and Wazuh version compatibility.

| Variable | Default | Purpose |
| --- | --- | --- |
| wazuh_checkout_root | derived | Actual gateway checkout on the Pi |
| wazuh_fim_extra_paths | [] | Additional specific host config files/directories |
| wazuh_iiot_events_log | empty | Explicit JSONL security events; otherwise derived from checkout |
| wazuh_collect_suricata | false | Add Suricata EVE JSON collection and service check |
| wazuh_suricata_eve_path | /var/log/iiot-suricata/eve.json | Host-local EVE path |
| wazuh_collect_nftables | false | Filter kernel journal for the IIoT denial prefix |
| wazuh_nftables_log_prefix | IIOT_DENY | Future firewall must emit the matching prefix with rate limiting |
| wazuh_collect_docker_events | false | Add Docker listener module; needs compatible Python Docker SDK and reviewed API access |
| wazuh_secure_mqtt_conf | empty | Optional host file for static secure MQTT SCA checks |

Current guard rules do not yet emit the proposed denial prefix. Suricata EVE is produced by the [Pi-local IDS](../suricata/README.md). Enable staging with `-e wazuh_collect_suricata=true`; activate *only* EVE collection on an already enrolled agent using `ansible-playbook playbooks/suricata-up.yaml -K`. Docker listener needs independent setup/verification; on rootless Docker, do not
assume the default host socket covers the user's daemon. Do not grant the Wazuh
agent additional Docker socket access just to make monitoring work. Prefer a
reviewed event export if needed. Scan container image packages in CI separately.

## Future activation with Wazuh Cloud

1. Provision Cloud and use the provider's instructions/packages for the deployed
   manager version, OS and CPU architecture. Enroll the Pi using
   provider-generated enrollment settings stored outside Git (e.g. Ansible Vault).
2. Review the rendered profile and compare its options with the deployed agent
   version. Merge relevant sections into **existing** local ossec.conf after backing
   it up, retaining the provider-generated identity, keys and transport settings.
   Deduplicate existing localfile, syscollector and FIM settings. Do not replace
   the complete configuration with the fragment.
3. Keep the SCA YAML on the host and reference it via the local configuration.
   Do not distribute these command checks remotely or enable remote commands.
   Validate policy and configuration using the installed agent's version-specific
   validation tools before restarting the agent.
4. Install auditd if needed. Review the staged watches, ensure paths still exist,
   merge without deleting existing rules, then load using the host's audit policy
   management procedure during a maintenance window. Verify the audit key
   `iiot_security_config` appears on the dashboard.
5. Configure agent groups and manager-side rules separately. Test agent connection,
   inventory/CVE findings, FIM metadata (not secret contents), SCA results and
   actual auth, audit, gateway, firewall and Suricata events.
6. Verify that losing Cloud connectivity never stops OT process control. Begin in
   detection-only mode; do not make automated isolation of controllers or actuators
   a default response.

This role is a preparation layer, not a fully enrolled or hardened system.
Runtime SCA checks, manager-side custom rules, alert correlation, anomaly-detection
integration, secure profile enforcement and Cloud enrollment are future work.

References: [Wazuh SCA](https://documentation.wazuh.com/current/user-manual/capabilities/sec-config-assessment/how-to-configure.html),
[Syscollector](https://documentation.wazuh.com/current/user-manual/capabilities/system-inventory/index.html),
[Docker monitoring](https://documentation.wazuh.com/current/user-manual/capabilities/container-security/monitoring-docker.html),
[localfile](https://documentation.wazuh.com/current/user-manual/reference/ossec-conf/localfile.html).

To stage collection of gateway container compliance failures from the host
journal, run `ansible-playbook playbooks/up.yaml -K -e wazuh_collect_container_policy=true`
after enabling the [container hardening timer](../hardening/README.md). Review
and merge the staged localfile section into the existing agent configuration.
Use the manager's custom rules to turn the IIOT_CONTAINER_POLICY prefix into
an alert. This does not enroll the agent or grant Docker socket access.
