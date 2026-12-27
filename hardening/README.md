# Scenario 2 — Pi host hardening (Ansible)

Independent **Pi-local** layer in the gateway repo, following the same
layout as `raspberry-host/`, `ovs-host/`, `suricata/` and `wazuh/`.
No Python lifecycle script: Ansible owns package installs, configuration,
templates, systemd services, runtime checks and recovery.

## 1. Prepare after recovering storage

**Do not install or activate this profile on the failed boot medium.**
Recover/replace it and fix dpkg on healthy storage. The checks reject RO
filesystems, recent storage/power errors and nonzero available EXT4 error
counters, but cannot prove capacity or reliability. Use a known-good drive
and a tested local console. Keep the existing SSH session open.

On the Pi:

    cd ~/iiot-lab-gateway/hardening
    ansible-playbook playbooks/report.yaml -K
    ansible-playbook playbooks/prepare.yaml -K -e hardening_confirm_healthy_storage=true
    ansible-playbook playbooks/preflight.yaml -K

Prepare installs required auditd/nftables/AppArmor utilities/SMART/debsums
packages if absent, enables auditd and checks prerequisites. It does not
schedule unattended upgrades. Package installation and its dependencies are
not rolled back by down. Report is read-only and shows local listeners and
service/package state; review before sharing it.

## 2. Apply the secure host profile

Stop insecure gateway applications without deleting volumes or OVS. The
rootful Docker daemon, SSH and auditd must already be running. Test a new
public-key SSH login from your management host:

    ssh -o BatchMode=yes -o PreferredAuthentications=publickey yhwach@192.168.10.1 'id'

Edit `vars.yml` or supply extra variables. For example, the existing
Ethernet administration host is 192.168.10.2; replace the example Wi-Fi
source with the actual admin workstation IP, or omit it with tested console
recovery. Never allow the entire OT overlay or 0/0 as a management range.

    ansible-playbook playbooks/up.yaml -K -e '{
      "hardening_admin":"yhwach",
      "hardening_ssh_sources":[
        {"interface":"eth0","cidr":"192.168.10.2/32"},
        {"interface":"wlan0","cidr":"192.168.0.100/32"}
      ],
      "hardening_confirm_key_access":true,
      "hardening_confirm_healthy_storage":true
    }'

The default VXLAN allow rule covers eth0, local 192.168.10.1, peer
192.168.10.2 and UDP 4789 (both VNIs). Override the four
`hardening_vxlan_*` variables only if your ovs-host inventory changes.
If you use Tailscale SSH, add the actual peer IP on tailscale0. Incoming
direct WireGuard connections may fall back to relays. SSH uses existing
effective sshd ports. Custom Match/Include rules, socket-activated SSH and
existing managed paths are refused, not overwritten.

The up playbook snapshots current runtime sysctls and previously active
services, stages root-owned recovery playbooks and templates, validates the
nft candidate, and runs native activation tasks under a root-owned flock.
The watchdog uses **the same lock**, and is armed before mutation. If you
lose access or fail to confirm within 10 minutes, systemd invokes the
root-owned Ansible rollback. If apply is still running, rollback waits for
the lock. Do not reboot in the confirmation window; a still-enabled timer
also arms on boot. This cannot recover from a kernel/physical drive failure.

## 3. Verify and confirm

From a second terminal, test a new key-only SSH connection through each
intended management path. Verify OT MQTT mTLS, Modbus polling, cloud
telemetry, Suricata and Wazuh remain operational; test denied connections
only in your own controlled lab. Pre-stage PKI bundles and images so the
ten-minute window is sufficient. The separate secure application lifecycle
is unchanged.

    ansible-playbook playbooks/verify.yaml -K
    ansible-playbook playbooks/confirm.yaml -K -e hardening_confirm_access=true

Confirmation is explicit; it does not remotely prove connectivity.
If already applied, up verifies the saved profile rather than overwriting it.

## 4. Rollback and reapply

    ansible-playbook playbooks/down.yaml -K
    ansible-playbook playbooks/reset.yaml -K

Down restores prior runtime sysctls, removes only the owned nftables table,
own audit watches and drop-ins, then reloads SSH and journald. Existing
foreign OVS/firewall policies, Docker volumes, installed packages and logs
are not removed. Reset is optional and succeeds only after a completed
rollback with no leftover config or owned firewall table.

Recovery code and snapshots are root-owned (0700 state directory) at
`/var/lib/iiot-pi-hardening`, independent of the working repository. If the
checkout is unavailable, use console recovery:

    sudo env ANSIBLE_CONFIG=/var/lib/iiot-pi-hardening/ansible.cfg \
      /usr/bin/flock /var/lib/iiot-pi-hardening/transaction.lock \
      /usr/bin/ansible-playbook -i localhost, -c local \
      /var/lib/iiot-pi-hardening/rollback-local.yaml

## Controls and compatibility

| Area | Applied |
| --- | --- |
| SSH | Key-only, no direct root or empty-password login, no X11/agent forwarding; effective settings validated |
| Sudo | use_pty, no password feedback; existing sudo policy retained |
| Kernel | ASLR, ptrace/kernel-pointer/dmesg restrictions, protected links/FIFOs/regular files, TCP syncookies, redirect/source routing restrictions on supported interfaces |
| Firewall | Own inet iiot_pi_host table, default-deny input, rate-limited logs, new DNAT connections restricted to existing OT MQTT broker |
| Logging | Persistent journald, compressed, bounded rotation (128 MiB persistent, 64 MiB runtime, 14 days, 1 GiB keep-free); disabled systemd core capture |
| Audit | Targeted write/attribute file watches, persistent audit rules; no global audit reset |
| Storage | Mount flags, free space, kernel I/O errors, available EXT4 counters and firmware power flags |
| Verification | Actual effective SSH, sysctls, file checksums/modes, stateless nft runtime rule snapshot, audit rules and previously active services |

No blanket routing/forwarding/egress policy, Docker daemon networking
changes, module blacklists, IPv6/USB/Bluetooth disabling, forced AppArmor,
secure boot or unattended OS updates. OVS-switched traffic is not fully
enforced by a host nftables table; separate OT/DMZ segmentation, per-device
Modbus authorization, container policy and staged update pipeline remain
needed. The optional legacy unsecured phone UDP receiver is not permitted.
The host firewall does not grant access past other existing firewall policies.
If external ruleset management flushes this table, reapply the owned unit and
verify. Review auditd log rotation and forward audit/firewall events to Wazuh;
this role does not enroll the agent. This is a defense-in-depth baseline,
not formal CIS or IEC 62443 compliance.

CI syntax-checks all public and recovery playbooks, renders actual Ansible
templates, exercises validation guards, checks real nftables/sshd/sudo
syntax and tests allowed/blocked TCP and DNAT flows in private network
namespaces. A live test on a healthy Pi is still mandatory.

## Scenario 2 container hardening

Container deployment is included in the existing secure lifecycle. To run it
directly, use the same local user/daemon and private PKI bundle as the secure
launcher. Prepare network and PKI first. Requires Ansible Core, Docker Compose
v2, and the same existing workload dependencies. Use Debian/Pi cgroup v2.


On the Pi, in the gateway checkout:

    sudo env IIOT_PKI_DIR="$HOME/.local/share/iiot-pki/gateway" ansible-playbook -i localhost, -c local hardening/playbooks/containers-up.yaml
    sudo env IIOT_PKI_DIR="$HOME/.local/share/iiot-pki/gateway" ansible-playbook -i localhost, -c local hardening/playbooks/containers-verify.yaml

These playbooks complement the transactional Pi host-hardening playbooks. They
are separate because they require live Scenario 2 networking and certificates.
Broker runs as the image's mosquitto UID 1883, collector and forwarder as
distinct UIDs 21101/21102. The normal probe checks real Modbus connectivity.


Every long-running secure container drops all Linux capabilities, uses
no-new-privileges, a read-only root filesystem, a bounded noexec /tmp and
bounded Docker logs. Docker's default seccomp and (where supported)
docker-default AppArmor profiles remain in force. The verifier checks actual
PID 1 security flags and cgroup v2 limits, in addition to Compose and Docker
inspect. No new custom seccomp/AppArmor profiles, privileged application
containers or Docker socket mounts are required. Broker and Node-RED data
volumes remain writable as required by those services.

The source PKI bundle remains private and unchanged. Ansible makes copies
under its private .container-runtime directory, with per-service paths and
0400 files owned by that service's container UID. It uses a short-lived,
networkless Python helper with only CHOWN and DAC_OVERRIDE for correct UID
translation under either rootful or rootless Docker. No keys are passed in
environment variables or exposed to other workloads. Changed credential
generations recreate their consumers. Stop the secure stack before removing
or replacing the bundle; the down command preserves named volumes and PKI.
Do not recursively chmod/chown the bundle to make startup work.


The up playbook also installs the root-owned iiot-gateway-containers.timer.
Every two minutes it checks the expected containers, configured runtime policy,
and whether they are running, restarting, OOM-killed or unhealthy. Failures are
reported to the host journal with IIOT_CONTAINER_POLICY. This is lightweight
detection; no automatic kill or restart action is performed by the monitor.
Use:

    sudo journalctl -u iiot-gateway-containers.service -n 50 --no-pager
    sudo systemctl start iiot-gateway-containers.service

The secure lifecycle down stops the timer after stopping containers. If taking
the stack down manually, disable the timer first. Never mount the Docker socket
in an application container. The periodic monitor is host-side only.

