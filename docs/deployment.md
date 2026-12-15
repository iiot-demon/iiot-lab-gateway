# Deployment on Raspberry Pi (Scenario 1)

## Controller and addressing

- **Primary Ansible controller:** Debian VM at `192.168.10.3/24` (VirtualBox Ethernet bridged to host `eno2`).
- **Primary management:** from Debian `ssh yhwach@192.168.10.1`, reaching Pi `eth0` over the OT Ethernet segment.
- **Secondary emergency/recovery management:** Pi `wlan0` on home Wi-Fi, currently `192.168.0.62`. This IP is DHCP and may change. The playbooks never modify `wlan0`.
- Pi OT port: `eth0` at `192.168.10.1/24` once stable.
- Arch Ethernet: `eno2` at `192.168.10.2/24`.
- Debian VM: `192.168.10.3/24` on a VirtualBox NIC bridged onto Arch's `eno2`.
- Debian has Docker Compose simulation from `iiot-lab-infra` with `OT_BIND_IP=192.168.10.3`.

**Known blocker:** prior capture showed intermittent ARP and ~90–98% ping loss between Pi and Arch. Fix cable/interface IP instability before OT deployment tests. NAT won't solve Layer 2 loss.

## Direct on the Pi (optional development/debugging)

```bash
ssh yhwach@192.168.0.62
git clone https://github.com/iiot-demon/iiot-lab-gateway.git
cd iiot-lab-gateway
cp config/gateway.env.example config/gateway.env
# Edit the file if the Pi's wlan0 DHCP address has changed or if OT uses another IP.
./lab.sh preflight
./lab.sh router-check
```

With Ethernet confirmed stable, explicitly enable NAT/DHCP:

```bash
sudo ./scripts/configure-ot-router.sh --apply
```

That sets only **eth0** to NetworkManager shared IPv4 at `192.168.10.1/24`. It may reconnect eth0. It does NOT reconfigure wlan0 (SSH uplink) or require adding NAT iptables manually.

Run services:

```bash
./lab.sh deploy
./lab.sh verify
./lab.sh logs
```

The MQTT listener is published on `192.168.10.1:1883` by default, not on all LAN interfaces; UDP is published on `192.168.0.62:5005` initially. Docker needs these IPs assigned to the Pi before deployment or it will reject the port mappings.

## Ansible from Debian (primary)

Clone `iiot-lab-gateway` onto Debian next to `iiot-lab-infra` (the Pi does not need a Git clone when deployed via Ansible).

```bash
# On Debian VM:
cd ~/iiot-project
git clone https://github.com/iiot-demon/iiot-lab-gateway.git
cd iiot-lab-gateway
cp ansible/inventory.example.ini ansible/inventory.ini

# Test the direct Ethernet management link:
ssh yhwach@192.168.10.1
ansible -i ansible/inventory.ini gateway -m ping

ansible-playbook -i ansible/inventory.ini ansible/playbooks/preflight.yml
ansible-playbook -i ansible/inventory.ini ansible/playbooks/bootstrap.yml -K
ansible-playbook -i ansible/inventory.ini ansible/playbooks/deploy.yml -K
ansible-playbook -i ansible/inventory.ini ansible/playbooks/verify.yml -K
```

Ensure Debian already has Ansible installed, the bridged NIC is `192.168.10.3/24`, SSH is allowed on Pi `eth0`, and the link no longer has the severe packet loss previously observed. No NAT/default gateway is required for same-subnet SSH. For a detailed checklist see [debian-controller.md](debian-controller.md).

To explicitly enable router changes **from Debian** (only after link diagnostics, with working Wi-Fi recovery SSH):

```bash
ansible-playbook -i ansible/inventory.ini ansible/playbooks/router.yml -K \
  -e gateway_allow_router_changes=true
```

Ansible creates `/opt/iiot-lab-gateway/config/gateway.env` **only if missing**; edit that remote private file on the Pi for your actual OT and Wi-Fi IP addresses before starting the services. The Ansible controller does not need to modify the Pi's Wi-Fi configuration. Note that direct local checkout and Ansible-managed deployment are separate paths; don't run two gateways simultaneously.

## Telemetry check

From Arch or Debian on the OT segment, the Pi's Mosquitto subscriber should be reachable:

```bash
mosquitto_sub -h 192.168.10.1 -p 1883 -t 'factory/ot/#' -v
```

From another Wi-Fi client on your home WLAN (until the separate hotspot is enabled), send a test UDP accelerometer packet:

```bash
printf '{"x":0.1,"y":0.2,"z":9.7,"seq":1}' | nc -u -w1 192.168.0.62 5005
```

On the Pi, use `sudo tcpdump -ni wlan0 udp port 5005` to confirm packets are actually arriving. Changing the sender to a Wi-Fi hotspot requires updating `UDP_BIND_IP` and the phone destination IP.

**Do not expose MQTT 1883 or UDP 5005 through your home router.**

## Optional outbound cloud telemetry bridge

After deploying `iiot-lab-cloud` on a separate IT host, configure the cloud MQTT broker to listen on an IP the Pi can reach from its Wi-Fi uplink. The initial version uses anonymous plaintext MQTT, so restrict this to a controlled network. Do not port-forward it.

On the Pi, edit the **remote** file:

```bash
sudo nano /opt/iiot-lab-gateway/config/gateway.env
```

Append or update:

```dotenv
CLOUD_MQTT_HOST=192.168.0.166
CLOUD_MQTT_PORT=1884
```

From Debian's gateway checkout:

```bash
git pull --ff-only
ANSIBLE_TIMEOUT=60 ansible-playbook -i ansible/inventory.ini ansible/playbooks/deploy.yml -K
ANSIBLE_TIMEOUT=60 ansible-playbook -i ansible/inventory.ini ansible/playbooks/cloud-forwarder.yml -K
```

The first playbook updates the Pi's source files but does not enable the cloud profile. The second explicitly starts the `cloud-forwarder` container. It subscribes to the Pi broker `factory/ot/#` and republishes only those messages to the cloud broker; it never exposes Modbus ports or forwards cloud commands to the process controller. No OT NAT configuration is necessary, because the outbound path uses Pi `wlan0`.

See the cloud repo's [integration guide](https://github.com/iiot-demon/iiot-lab-cloud/blob/main/docs/integration.md).
