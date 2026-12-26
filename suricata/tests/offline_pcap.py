"""Generate harmless OFFLINE-only lab traffic and verify Suricata policy alerts.
No network sockets are opened and no packets are sent to any device.
"""
import argparse
import json
import pathlib
import struct
from scapy.all import Ether, IP, TCP, Raw, wrpcap


def fixture(path):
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
    wrpcap(str(path), packets)


def verify(path):
    events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    alerts = [event for event in events if event["event_type"] == "alert"]
    found = {event["alert"]["signature_id"] for event in alerts}
    assert found == {4200001, 4200002, 4200003, 4200004}, found
    assert all(event.get("src_port") not in {41001, 41002, 41007, 41008} for event in alerts)
    assert all(not {"payload", "payload_printable", "packet"} & event.keys() for event in alerts)
    assert len(events) == len(alerts), "The Wazuh stream must contain alerts only"
    print("PASS: all four signatures, approved flows quiet, no raw payload")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["generate", "verify"])
    parser.add_argument("path", type=pathlib.Path)
    args = parser.parse_args()
    (fixture if args.action == "generate" else verify)(args.path)
