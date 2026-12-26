#!/usr/bin/env bash
# Run only inside a dedicated, private network AND mount namespace.
set -Eeuo pipefail
[[ "${IIOT_TEST_NETNS:-}" == yes ]] || { echo "Use the CI unshare wrapper"; exit 2; }
# Guard against accidental execution in PID 1's network namespace.
[[ "$(readlink /proc/self/ns/net)" != "$(readlink /proc/1/ns/net)" ]]
policy="${1:?rendered policy required}"
mgmt="iiot-mgmt-$$"
ot="iiot-ot-$$"
backend="iiot-backend-$$"
pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  for ns in "$mgmt" "$ot" "$backend"; do ip netns del "$ns" 2>/dev/null || true; done
}
trap cleanup EXIT
ip link set lo up
for ns in "$mgmt" "$ot" "$backend"; do ip netns add "$ns"; done
pair() {
  local outer="$1" ns="$2" outer_ip="$3" inner_ip="$4"
  ip link add "$outer" type veth peer name peer
  ip link set peer netns "$ns"
  ip addr add "$outer_ip" dev "$outer"
  ip link set "$outer" up
  ip -n "$ns" addr add "$inner_ip" dev peer
  ip -n "$ns" link set lo up
  ip -n "$ns" link set peer up
}
pair eth0 "$mgmt" 192.168.10.1/24 192.168.10.2/24
ip -n "$mgmt" addr add 192.168.10.3/24 dev peer
pair br-sim "$ot" 172.30.88.1/24 172.30.88.50/24
pair docker-test "$backend" 10.77.0.1/24 10.77.0.2/24
ip -n "$backend" route add default via 10.77.0.1
ip -n "$mgmt" route add 172.30.88.0/24 via 192.168.10.1
sysctl -qw net.ipv4.ip_forward=1
nft -f "$policy"
nft -f - <<'NFT'
table ip iiot_test_nat {
  chain prerouting {
    type nat hook prerouting priority dstnat; policy accept;
    ip daddr 172.30.88.1 tcp dport 1883 dnat to 10.77.0.2:1883
    ip daddr 172.30.88.1 tcp dport 1884 dnat to 10.77.0.2:1884
  }
}
NFT
# Listeners only in the isolated lab namespaces; no actual sshd or Docker daemon.
listener='import socket,sys,time; sockets=[]; exec("for port in sys.argv[1:]:\n s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind((\"0.0.0.0\",int(port))); s.listen(10); sockets.append(s)"); time.sleep(40)'
python3 -c "$listener" 22 9999 &
pids+=("$!")
ip netns exec "$backend" python3 -c "$listener" 1883 1884 &
pids+=("$!")
sleep 1
probe() {
  local ns="$1" source="$2" dest="$3" port="$4" expected="$5"
  ip netns exec "$ns" python3 - "$source" "$dest" "$port" "$expected" <<'PY'
import socket, sys
source, dest, port, expected = sys.argv[1:]
try:
    with socket.create_connection((dest, int(port)), timeout=1.5, source_address=(source, 0)):
        allowed = True
except OSError:
    allowed = False
assert allowed == (expected == "allow"), f"{source} -> {dest}:{port}: expected {expected}, allowed={allowed}"
print(f"PASS {source} -> {dest}:{port}: {expected}")
PY
}
probe "$mgmt" 192.168.10.2 192.168.10.1 22 allow
probe "$mgmt" 192.168.10.3 192.168.10.1 22 deny
probe "$mgmt" 192.168.10.2 192.168.10.1 9999 deny
probe "$ot" 172.30.88.50 172.30.88.1 1883 allow
probe "$ot" 172.30.88.50 172.30.88.1 1884 deny
probe "$mgmt" 192.168.10.2 172.30.88.1 1883 deny
nft list table inet iiot_pi_host
