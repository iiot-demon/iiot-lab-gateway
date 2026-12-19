# Scenario 1 — complete insecure gateway startup

Run on the Raspberry Pi console or via its existing Wi-Fi management path.
Ethernet SSH is also accepted when the underlay already matches the requested
configuration; actual Ethernet reconfiguration still requires Wi-Fi SSH or console:

```bash
cd ~/iiot-lab-gateway/insecure
ansible-playbook up.yaml -K
```

The local ansible.cfg combines the four existing layer inventories. Edit those
inventories, not a second copy of the network settings. An inconsistent shared
setting fails preflight before any network changes. To invoke from the repository root,
use `ANSIBLE_CONFIG=insecure/ansible.cfg ansible-playbook insecure/up.yaml -K`.

Order:
1. Raspberry Pi Ethernet underlay.
2. OVS OT and cloud VXLAN overlays, including the cloud segmentation guard.
3. Local MQTT broker and Modbus collector.
4. Phone AP and UDP-to-MQTT receiver.
5. Outbound cloud MQTT forwarder.
6. Live Modbus probe from the collector.

Each layer retains its own safety checks and verification. The Wi-Fi password
is prompted privately (or provided by Ansible Vault). Use the same password
on repeat deployments to avoid reactivating an unchanged AP. Existing images
are reused; missing images are pulled, never compiled on the Pi. To refresh
cached images, use the separate gateway images playbook before startup.

Prerequisites: the existing host packages and working Wi-Fi uplink described
in [Pi VXLAN deployment](../docs/pi-vxlan.md); Debian OT endpoints, cloud
VXLAN peer and cloud MQTT broker must be running for the final live checks.
If the cloud listener is unavailable, the cloud stage fails explicitly; earlier
successful stages remain running. This does not start Debian or Android on
your behalf. Connect the phone to IIOT-LAB and run the sender to test real
telemetry. The existing OVS playbook can restart overlay address/guard services
on reruns; startup is not a zero-disruption upgrade.

Scenario 1 is plaintext/unauthenticated MQTT and UDP in a controlled lab;
the existing inter-overlay segmentation guard is deliberately retained.
Do not expose these services to the public Internet.
