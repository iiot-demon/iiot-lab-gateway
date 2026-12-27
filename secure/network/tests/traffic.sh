#!/bin/bash
# Disposable CI runner only. Use the actual Docker bridge, iptables and nftables.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true ]]
trap 'docker rm -f pi-test-10 pi-test-11 pi-test-12 pi-test-13' EXIT
for n in 10 11 12 13; do
  docker run -d --name "pi-test-$n" --ip "172.30.40.$n" --network iiot-s2-dmz alpine:3.22 sleep 120
done
in_net() {
  sudo nsenter -t "$(docker inspect -f '{{.State.Pid}}' "pi-test-$1")" -n python3 - "${@:2}"
}
in_net 10 <<'PY' &
import socket, selectors
sel = selectors.DefaultSelector()
for port in (1883,9999):
    s = socket.socket()
    s.bind(('',port))
    s.listen()
    sel.register(s,selectors.EVENT_READ)
for _ in range(2):
    ready=sel.select(timeout=25)
    assert ready
    c,_=ready[0][0].fileobj.accept()
    with c:
        c.sendall(b'ok')
PY
server=$!
sleep 1
for n in 13 11 12; do
  in_net "$n" "$n" <<'PY'
import socket,sys
for port in (9999,1883):
    allowed=port==1883 and sys.argv[1] in ('11','12')
    try:
        conn=socket.create_connection(('172.30.40.10',port),timeout=2)
    except TimeoutError:
        assert not allowed, (sys.argv[1],port)
    else:
        with conn:
            assert allowed and conn.recv(2)==b'ok', (sys.argv[1],port)
PY
done
wait "$server"
