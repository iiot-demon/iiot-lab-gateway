# Pi-local lifecycle (primary workflow)

Debian is the orchestrator; the gateway repository and its Compose/Ansible
runtime live on the Pi. No source copying or implicit Git pulls occur.

On Pi, as the login user (not sudo):
```sh
sudo apt install ansible-core
cd ~/iiot-lab-gateway
cp -n config/gateway.env.example config/gateway.env
chmod 600 config/gateway.env
# edit config/gateway.env for actual addresses
./lab.sh base verify
./lab.sh base up
./lab.sh ovs up
./lab.sh app up
./lab.sh app verify
```

Docker Engine, Compose v2 with --wait, and active NetworkManager must already
be available; base up installs diagnostic packages, not replacement network
managers or Docker distributions. Use GATEWAY_ASK_BECOME_PASS=1 if sudo needs
a password. No automatic changes to wlan0. Base mode uses a persistent
manual eth0 profile named iiot-ot-base (192.168.10.1/24, no default route).
This deliberately does not enable NAT/DHCP or forwarding. The legacy shared
router script is separate and must not manage the same profile concurrently.

If eth0 has another active profile (e.g. ot-network or iiot-ot-shared), base
up refuses takeover. From local console or verified Wi-Fi SSH, inspect
nmcli connection show and deactivate/disable autoconnect of the old profile
only if you intentionally want to migrate. Keep a rollback path. Do not
perform this over OT SSH. Base verification requires link carrier.

For existing /opt/iiot-lab-gateway deployments, stop the old Compose project
without -v and migrate its private environment file to the checkout if needed
before starting here. The project name and broker volume remain the same;
do not run old and new deployment paths simultaneously.

OVS base mode creates only the empty lab-owned br-iiot bridge. No physical
port, VLAN, Docker connection, IP migration or forwarding rules are added.

Shutdown (reverse order):
```sh
./lab.sh app down
./lab.sh ovs down --confirm-network-down
./lab.sh base down --confirm-network-down
```
Base teardown disables autoconnect and deactivates only its own profile;
it does not uninstall packages, flush routes, delete profiles or stop wlan0.
Other profiles may reconnect. OVS teardown refuses unowned or nonempty
bridges and leaves the daemon running. Network changes can interrupt OT;
base mutations require console or Wi-Fi SSH, never OT SSH. Do not bypass
the wrapper or strip the SSH environment. The legacy remote Ansible
playbooks are retained for compatibility, not the primary workflow.

Verify reports the service/container and broker health, not end-to-end sensor
traffic. All operations are lab-only; use console access before network changes.

## Routed OT upgrade

Base up persists 172.30.88.0/24 via 192.168.10.3 on the owned eth0 profile.
Stop gateway apps first when migrating; base up refuses reactivation while
they are running. No route changes to wlan0. Modbus collector reads
config/devices.yaml (four endpoints on port 5020); old OT_HOST/OT_*_PORT and
OT_POLL_SECONDS entries in gateway.env are ignored and may be removed.
Leave UDP/MQTT/cloud settings untouched. App up checks local services;
app verify also issues read-only Modbus requests from the collector container.
Bring up the Debian routed simulation before full app verification.
The existing Python process controller continues read/write control separately.
