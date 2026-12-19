# Raspberry Pi local Ansible / VXLAN deployment

Run from the trusted Pi checkout, preferably using the local console or SSH
over the existing Wi-Fi management connection. Do not mix with the old
routed workflow. Stop legacy gateway containers before changing Ethernet.

## Topology
- eth0: 192.168.10.1/24, static NetworkManager profile, no default route.
- wlan0: unchanged Wi-Fi management/uplink.
- br-sim: 172.30.88.1/24, MTU 1450, persisted through systemd.
- vxlan0: remote 192.168.10.2, local 192.168.10.1, VNI 100, UDP 4789.
- Existing Modbus devices retain 172.30.88.20/.21/.30/.31 port 5020.
- Broker publishes on 172.30.88.1:1883. Gateway containers keep their normal
  Docker bridge; the collector reaches the OT network using the Pi's connected
  route (Docker's normal outbound masquerade), not a direct OVS veth.
- Phone AP and receiver have a separate [Ansible lifecycle](../wifi-ap/README.md). Cloud forwarding uses the separate cloud VXLAN and guard.

## Requirements
NetworkManager, Docker Engine and Compose v2 with --wait support, Ansible Core,
Internet access for packages/images, and a working wlan0 default route.
Check the active Ethernet connection with nmcli device status; if it is not
iiot-ot-base, set conn_name to the actual dedicated Ethernet profile in
raspberry-host/host.ini, after confirming it belongs only to eth0.
The up playbook removes the legacy routed OT path on that dedicated profile;
it refuses unexpected saved routes. Keep a backup before migration. It never modifies wlan0.
If an existing br-sim was created manually, the playbook refuses to take
ownership. Inspect and remove that empty lab bridge before deployment.
The old empty br-iiot bridge can remain unused.

## Start

For the full Scenario 1 gateway, use [the combined Ansible entry point](../insecure/README.md):

    cd ~/iiot-lab-gateway/insecure
    ansible-playbook up.yaml -K

Or start core layers separately:

    cd ~/iiot-lab-gateway
    ansible-playbook -i raspberry-host/host.ini raspberry-host/playbooks/up.yaml -K
    ansible-playbook -i ovs-host/host.ini ovs-host/playbooks/up.yaml -K
    ansible-playbook -i gateway/host.ini gateway/playbooks/up.yaml -K

No gateway.env is required by these local playbooks. Inventory supplies the
broker bind address. Existing config/gateway.env and legacy deployment files
are not modified. The new gateway workflow selects only broker and collector.
If legacy containers are running, stop them through their original checkout
before running the new workflow. The Compose project name and named volume
stay unchanged.

Optional phone integration after gateway up:

    ansible-playbook -i wifi-ap/host.ini wifi-ap/playbooks/up.yaml -K
    ansible-playbook -i wifi-ap/host.ini wifi-ap/playbooks/verify.yaml -K

## Verify

    ansible-playbook -i raspberry-host/host.ini raspberry-host/playbooks/verify.yaml -K
    ansible-playbook -i ovs-host/host.ini ovs-host/playbooks/verify.yaml -K
    ansible-playbook -i gateway/host.ini gateway/playbooks/verify.yaml -K

Start Debian OT endpoints before the gateway's end-to-end Modbus probe.
Verify MQTT telemetry from the Pi broker and camera publishers separately.
VXLAN is not encrypted or authenticated; allow UDP 4789 only between the lab
peers. This is the insecure scenario, not production isolation.

## Stop in reverse order

If phone integration was started, run wifi-ap/down.yaml first.

    ansible-playbook -i gateway/host.ini gateway/playbooks/down.yaml -K
    ansible-playbook -i ovs-host/host.ini ovs-host/playbooks/down.yaml -K -e confirm_network_down=true
    ansible-playbook -i raspberry-host/host.ini raspberry-host/playbooks/down.yaml -K -e confirm_network_down=true

Gateway down retains MQTT data and removes core containers only. Overlay
down refuses an unowned bridge or extra ports and retains other bridges.
Underlay down only disables/deactivates the selected Ethernet profile.
