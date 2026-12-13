# Debian VM as Ansible controller (Scenario 1)

## Primary management architecture

```text
Arch workstation (VirtualBox physical host; Ethernet eno2)
  └── Debian VM: Ethernet 192.168.10.3/24
       ├── iiot-lab-infra: Docker OT simulation
       └── iiot-lab-gateway: Ansible controller checkout
               |
               | SSH to yhwach@192.168.10.1 (TCP 22, SAME subnet)
               v
       Raspberry Pi eth0: 192.168.10.1/24
         ├── MQTT, Modbus collector, optional NAT/DHCP
         └── wlan0: 192.168.0.62/24 (upstream internet, SSH recovery only)
```

**Why:** in the insecure baseline, an engineering workstation located inside the factory/OT network has SSH and Ansible access to the gateway. This is intentionally a management-plane/OT-plane trust-boundary weakness. In the secure scenario, management will be restricted to a dedicated management zone.

## Requirements

1. In VirtualBox, bridge the Debian VM's OT adapter to Arch physical `eno2`; set static `192.168.10.3/24`. Your old `169.254.x.x` link-local address is not a suitable OT management address.
2. Pi `eth0` must hold `192.168.10.1/24`; use `ip -br -4 addr show eth0` on the Pi. Its Wi-Fi remains associated with the home router; do not make `wlan0` a hotspot.
3. **Fix physical Ethernet loss first.** Earlier ping/ARP tests showed ~90-98% loss. Ansible will be unreliable until the link is stable. On Debian `ping -c 30 -I <OT_NIC> 192.168.10.1`. There should be approximately 0% packet loss.
4. The Pi SSH server must listen on `eth0:22`; ensure login to `yhwach` works via `ssh yhwach@192.168.10.1`. Use SSH key authentication when available.
5. The Debian VM needs Ansible installed (this repository intentionally does not install Debian packages or create the VM). Pi needs Python 3, sudo permissions for `yhwach`, NetworkManager and Docker Engine/Compose.
6. If Debian keeps its old VirtualBox NAT adapter for downloads, that is a documented egress bypass and must be disabled for controlled segmentation experiments. It does *not* affect direct same-subnet SSH.

## Commands on Debian VM

```bash
cd ~/iiot-project
git clone https://github.com/iiot-demon/iiot-lab-gateway.git
cd iiot-lab-gateway
cp ansible/inventory.example.ini ansible/inventory.ini

# Confirm link, no Pi routing/NAT required for these tests:
ip -br -4 addr
ip route get 192.168.10.1
ping -c 30 192.168.10.1
ssh yhwach@192.168.10.1
ansible -i ansible/inventory.ini gateway -m ping

# All playbooks operate on the Pi, remotely over the OT Ethernet NIC:
ansible-playbook -i ansible/inventory.ini ansible/playbooks/preflight.yml
ansible-playbook -i ansible/inventory.ini ansible/playbooks/bootstrap.yml -K

# Check /opt/iiot-lab-gateway/config/gateway.env on Pi, then:
ansible-playbook -i ansible/inventory.ini ansible/playbooks/deploy.yml -K
ansible-playbook -i ansible/inventory.ini ansible/playbooks/verify.yml -K
```

Do not confuse `ansible ... -m ping` (Ansible SSH/Python test) with ICMP `ping`; both are useful, and the Ethernet loss must be resolved for either to work reliably.

## Optional OT NAT

Using Ansible to manage `eth0` from the OT side creates a potential **self-disconnect** if a network change resets the interface. Do not apply `router.yml` until a separate working Wi-Fi SSH session or a local console provides recovery access.

If you intentionally want the Pi to NAT Debian OT egress to Wi-Fi, run:

```bash
ansible-playbook -i ansible/inventory.ini ansible/playbooks/router.yml -K \
  -e gateway_allow_router_changes=true
```

The current router playbook is not transactional/rollback-safe. This is a lab limitation. Debian can continue using same-subnet Modbus and Ansible without configuring any OT default gateway or NAT.

## Observability

- Broker (from Debian): `192.168.10.1:1883` (anonymous plaintext for Scenario 1 only).
- Debian device Modbus published ports: `192.168.10.3:15020`, `15021`, `15030`, `15031`; the Pi collector reads these.
- Raspberry Pi Wi-Fi (`192.168.0.62`) is upstream plus fallback SSH, **not** Ansible target.
