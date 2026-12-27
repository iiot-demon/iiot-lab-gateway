"""Generate harmless OFFLINE-only lab traffic and verify Suricata policy alerts.
No network sockets are opened and no packets are sent to any device.
"""
import argparse
import json
import pathlib
import struct
import ssl
from scapy.all import Ether, IP, TCP, Raw, wrpcap


def fixture(path, secure=False):
    packets = []
    def add(src, dst, sport, dport, seq, ack, flags, payload=b""):
        p = Ether(src="02:00:00:00:00:01", dst="02:00:00:00:00:02") / IP(src=src, dst=dst) / TCP(
            sport=sport, dport=dport, seq=seq, ack=ack, flags=flags)
        if payload:
            p = p / Raw(payload)
        p.time = 1700000000 + len(packets) * .1
        packets.append(p)
    def modbus(src, sport, write):
        dst, dport = "172.30.88.30", 5020
        request = struct.pack("!HHHB", 1, 0, 6, 1) + struct.pack("!BHH", 5 if write else 1, 0, 0xff00 if write else 1)
        response = request if write else struct.pack("!HHHB", 1, 0, 4, 1) + b"\x01\x01\x01"
        add(src, dst, sport, dport, 1000, 0, "S")
        add(dst, src, dport, sport, 2000, 1001, "SA")
        add(src, dst, sport, dport, 1001, 2001, "A")
        add(src, dst, sport, dport, 1001, 2001, "PA", request)
        add(dst, src, dport, sport, 2001, 1001 + len(request), "PA", response)
        add(src, dst, sport, dport, 1001 + len(request), 2001 + len(response), "A")
    modbus("172.30.88.1", 41001, False)   # permitted collector read
    modbus("172.30.88.40", 41002, True)   # permitted controller write
    modbus("172.30.88.1", 41003, True)    # offline fixture: non-controller write
    add("172.30.88.50", "172.30.88.20", 41004, 5020, 1000, 0, "S")
    add("172.30.99.10", "172.30.99.2", 41005, 1884, 1000, 0, "S")
    add("172.30.88.21", "172.30.88.1", 41006, 1883, 1000, 0, "S")
    add("172.30.88.50", "172.30.88.1", 41007, 1883, 1000, 0, "S")
    add("172.30.99.1", "172.30.99.2", 41008, 1884, 1000, 0, "S")
    if secure:
        modbus("172.30.20.40", 41100, False)
        add("172.30.20.40", "172.30.88.20", 41101, 5020, 1000, 0, "S")
        add("172.30.30.50", "172.30.88.1", 41102, 1883, 1000, 0, "S")
        add("172.30.30.50", "172.30.99.2", 41103, 1884, 1000, 0, "S")
        add("172.30.30.50", "172.30.88.1", 41104, 8080, 1000, 0, "S")
        add("172.30.20.40", "172.30.88.20", 41105, 502, 1000, 0, "S")

        def send_record(dst, sport, dport, data):
            src = "172.30.30.51"
            add(src, dst, sport, dport, 1000, 0, "S")
            add(dst, src, dport, sport, 2000, 1001, "SA")
            add(src, dst, sport, dport, 1001, 2001, "A")
            add(src, dst, sport, dport, 1001, 2001, "PA", data)
            add(dst, src, dport, sport, 2001, 1001 + len(data), "A")
            add(src, dst, sport, dport, 1001 + len(data), 2001, "FA")
            add(dst, src, dport, sport, 2001, 1002 + len(data), "FA")
            add(src, dst, sport, dport, 1002 + len(data), 2002, "A")
        send_record("172.30.88.1", 41106, 1883, bytes.fromhex("10 10 00 04 4d515454 04 02 003c 0004 74657374"))
        out = ssl.MemoryBIO()
        tls = ssl.create_default_context().wrap_bio(ssl.MemoryBIO(), out, server_hostname="broker.test")
        try:
            tls.do_handshake()
        except ssl.SSLWantReadError:
            pass
        hello = out.read()
        send_record("172.30.88.1", 41107, 1883, hello)
        send_record("172.30.89.10", 41108, 443, hello)
    wrpcap(str(path), packets)


def verify(path, secure=False):
    events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    alerts = [event for event in events if event["event_type"] == "alert"]
    found = {event["alert"]["signature_id"] for event in alerts}
    if secure:
        pairs = {(e["src_port"], e["alert"]["signature_id"]) for e in alerts}
        required = {(41002,4200001), (41007,4200004), (41100,4200010),
                    (41103,4200003), (41103,4200012), (41104,4200013),
                    (41105,4200015), (41106,4200011), (41108,4200014)}
        assert required <= pairs, (required - pairs, pairs)
        assert not any(port in (41008,41101,41102,41107) for port,_ in pairs), pairs
        assert (41100,4200001) not in pairs and (41106,4200004) not in pairs
    else:
        assert found == {4200001, 4200002, 4200003, 4200004}, found
        assert all(event.get("src_port") not in {41001, 41002, 41007, 41008} for event in alerts)
    assert all(not {"payload", "payload_printable", "packet"} & event.keys() for event in alerts)
    assert len(events) == len(alerts), "The Wazuh stream must contain alerts only"
    print("PASS: expected signatures, approved flows quiet, no raw payload")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["generate", "verify"])
    parser.add_argument("path", type=pathlib.Path)
    parser.add_argument("--secure", action="store_true")
    args = parser.parse_args()
    (fixture if args.action == "generate" else verify)(args.path, args.secure)
