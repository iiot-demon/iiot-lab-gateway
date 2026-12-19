# Phone accelerometer — local Ansible lifecycle

Run after gateway/up.yaml. The receiver uses the prebuilt shared gateway image; no build takes place on the Pi. See [image publishing and refresh](../README.md#prebuilt-gateway-images). This reuses the existing wifi-accelerometer
container (UDP 5005 to MQTT factory/ot/phone/accelerometer).

Default phone_mode=ap configures a dedicated AP-capable wlan1 using
NetworkManager shared mode (DHCP/NAT), SSID IIOT-LAB, 192.168.20.1/24.
It never repurposes wlan0. The AP password is prompted privately or supplied
as ap_password using Ansible Vault; do not commit it. The saved NM profile
is retained on down, with autoconnect disabled.

On up, the saved profile (including its password) is compared privately to
requested settings. An unchanged, fully activated AP with the expected IPv4
address is reused instead of disconnected and restarted. If the password or
other managed fields change, the AP is reactivated, which may briefly affect
clients and a shared physical radio. Activation waits up to 90 seconds by
default; override with `-e ap_activation_timeout=120` if needed. To explicitly
reapply a saved profile, use `-e ap_force_reactivate=true`.
The saved password is never printed by Ansible.

If no second radio is available, set phone_mode=existing in host.ini.
No AP is created: join the phone to the same existing Wi-Fi as the Pi.
The receiver binds only to the current IPv4 address of wlan0. If DHCP
changes that address, rerun up. This mode is not a dedicated isolated AP.

    cd wifi-ap
    ansible-playbook -i host.ini playbooks/up.yaml -K
    ansible-playbook -i host.ini playbooks/verify.yaml -K
    ansible-playbook -i host.ini playbooks/down.yaml -K

Verify reports the phone destination IP and UDP port. Configure the Android
sender to that address on port 5005. Send x/y/z JSON samples, and subscribe
to factory/ot/phone/accelerometer on the lab MQTT broker to confirm live data.
The verify playbook checks configuration and running containers, not actual
phone traffic. Stop wifi-ap before gateway/down.yaml.

The receiver does not attach wlan1 to OVS: the phone is an IP/UDP sensor,
not a member of the simulated industrial Ethernet broadcast domain.
UDP and MQTT are intentionally unauthenticated in the insecure scenario.
