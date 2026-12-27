# Gateway monitoring with Wazuh 4.14

Run on the Raspberry Pi from the root of `~/iiot-lab-gateway`. The two
gateway-owned OVS bridges must already exist. These playbooks have no
manager address, enrollment password or cloud credentials.

## Before enrollment

```bash
bash stack.sh monitoring
```

The command starts or updates passive Suricata, checks its mirrors and EVE
file, renders the local monitoring profile, and applies it to an existing
agent. An inactive agent stays inactive. An already running agent restarts
only when the XML changes. Plan for a short monitoring interruption.
If the agent is absent the command reports staged-only status.

For a new installation use an already configured, signed Wazuh APT
repository. Select a 4.14 agent version compatible with your manager.
The following example assumes the manager runs 4.14.12.

```bash
apt-cache madison wazuh-agent
bash stack.sh monitoring-install 4.14.12-1
```

Installation requires a fresh host without /var/ossec. It checks repository
availability and installs the exact version, leaves the service stopped and
disabled, then performs the same local setup. It never replaces an existing
agent or attempts enrollment. Resolve a partial package installation first.

```bash
bash stack.sh monitoring-verify
```

This checks the deployed IDS profile and signatures, two capture targets,
staged files, installed XML, and the logcollector, syscheck and modules
configuration parsers. A stopped agent can pass the local configuration
checks. An active agent must also hold the current EVE file open.
A successful local check says nothing about remote event delivery.

## After you enroll the Pi

Configure the manager endpoint and enroll separately. Do not copy enrollment
keys into the repository. Then run the following on the Pi.

```bash
bash stack.sh monitoring-activate
bash stack.sh monitoring-verify
```

Activation requires a nonempty local client.keys file. It starts the agent
if necessary and enables startup after checking the EVE reader. Confirm
agent connectivity, event ingestion and dashboard alerts on the manager.
Do not duplicate the EVE source in a central policy.

## Scope and recovery

- Suricata supplies alert-only JSON from /var/log/iiot-suricata/eve.json.
  No raw packets or application payloads are exported by these rules.
- Collect authentication, audit, gateway security events, rate-limited
  Scenario 2 inet denials (IIOT_DENY) and host container compliance failures
  (IIOT_CONTAINER_POLICY). Existing unfiltered journald input covers these
  journal records. Otherwise the profile adds filtered inputs. Existing
  event producers must be active. Reapply the secure network policy to
  start emitting the new firewall prefix.
- Keep package inventory enabled for later manager vulnerability correlation.
  FIM covers selected host, gateway, firewall and sensor configuration paths.
  Added entries disable content diffs. The local SCA policy checks SSH,
  auditd, OVS, the gateway guard and Suricata. The agent gets no additional
  Docker socket access. The existing hardening role owns active audit rules.
- Ansible stages XML, SCA and proposed audit watches at
  /etc/iiot-security/wazuh. For staging alone run the original up and verify
  playbooks from wazuh/. The older suricata-up.yaml is an EVE-only option
  for already running agents. The combined command recognizes that input.
- The merger preserves existing client and unrelated XML, rejects conflicts,
  refuses manual edits inside its marked blocks, creates a backup on changes
  and restores the previous agent configuration
  on validation or restart failure. Protect configuration backups like the
  original. Inspect /var/ossec/logs/ossec.log locally on errors.
- `bash stack.sh monitoring-remove` removes only the managed XML additions.
  It retains the agent, credentials, staged files, existing log sources and
  running IDS. To stop the IDS separately use its down playbook before
  removing OVS bridges.
