"""Receive unauthenticated Android accelerometer JSON via UDP and publish MQTT.

Scenario 1 intentionally lacks identity, integrity and replay protection.
Unexpected or malformed datagrams are logged as JSONL for later Wazuh analysis.
"""
import json
import logging
import math
import os
import socket
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt

LOG = logging.getLogger("accelerometer")
LOGFILE = Path("/var/log/iiot-security/events.jsonl")


def normalize_packet(raw):
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("JSON root must be object")
    result = {}
    for axis in ("x", "y", "z"):
        v = data.get(axis)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"{axis} must be a number")
        if not math.isfinite(v) or abs(v) > 1000:
            raise ValueError(f"{axis} outside allowed sensor range")
        result[axis] = float(v)
    for field in ("seq", "timestamp_ms"):
        if field in data:
            value = data[field]
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field} must be nonnegative integer")
            result[field] = value
    return result


def event_now():
    return datetime.now(timezone.utc).isoformat()


def write_security_event(name, address, reason):
    event = {"event_type": name, "source": "wifi-accelerometer",
             "src_ip": address[0], "timestamp": event_now(), "reason": reason}
    LOG.warning("Security event: %s", json.dumps(event))
    try:
        LOGFILE.parent.mkdir(parents=True, exist_ok=True)
        with LOGFILE.open("a", encoding="utf-8") as file:
            file.write(json.dumps(event) + "\n")
    except OSError as exc:
        LOG.warning("Unable to persist security event: %s", exc)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="iiot-wifi-receiver")
    client.connect(os.getenv("MQTT_HOST", "broker"), int(os.getenv("MQTT_PORT", "1883")), keepalive=60)
    client.loop_start()
    port = int(os.getenv("UDP_PORT", "5005"))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("0.0.0.0", port))
        LOG.info("Listening for Wi-Fi accelerometer UDP on port %d", port)
        while True:
            raw, address = receiver.recvfrom(8192)
            if len(raw) > 2048:
                write_security_event("iiot_invalid_udp_packet", address, "oversized datagram")
                continue
            try:
                payload = normalize_packet(raw)
            except (UnicodeError, ValueError, json.JSONDecodeError) as exc:
                write_security_event("iiot_invalid_udp_packet", address, str(exc))
                continue
            payload.update({"source": "android-accelerometer", "src_ip": address[0],
                            "received_at": event_now()})
            client.publish("factory/ot/phone/accelerometer", json.dumps(payload), qos=0)


if __name__ == "__main__":
    main()
