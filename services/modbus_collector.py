"""Configuration-driven read-only Modbus telemetry. PLC remains the controller."""
import argparse
import json
import logging
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt
import yaml
from modbus_tls import modbus_client
from transport_tls import mqtt_tls
from pymodbus.exceptions import ModbusException

LOG = logging.getLogger("collector")
DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "config/devices.yaml"


def decode_int16(raw):
    return raw - 65536 if raw >= 32768 else raw


def integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label} must be an integer in {low}..{high}")
    return value


def positive(value, label):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{label} must be a positive finite number")
    return float(value)


def load_config(path):
    with open(path, encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if not isinstance(config, dict) or not isinstance(config.get("devices"), dict) or not config["devices"]:
        raise ValueError("devices must be a nonempty mapping")
    poll = positive(config.get("poll_interval", 2), "poll_interval")
    timeout = positive(config.get("timeout", 1.5), "timeout")
    devices = {}
    for name, spec in config["devices"].items():
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", name) or not isinstance(spec, dict):
            raise ValueError("Invalid device name or specification")
        if spec.get("protocol") != "modbus_tcp":
            raise ValueError(f"{name}: unsupported protocol")
        host = spec.get("host")
        if not isinstance(host, str) or not host or any(c.isspace() for c in host):
            raise ValueError(f"{name}: invalid host")
        port = integer(spec.get("port", 5020), 1, 65535, f"{name}.port")
        unit = integer(spec.get("unit_id", 1), 0, 247, f"{name}.unit_id")
        register = spec.get("register")
        if not isinstance(register, dict) or register.get("type") not in ("input", "coil"):
            raise ValueError(f"{name}: only read-only input registers and coils are supported")
        address = integer(register.get("address"), 0, 65535, f"{name}.address")
        integer(register.get("count", 1), 1, 1, f"{name}.count")
        scale = positive(register.get("scale", 1), f"{name}.scale")
        devices[name] = dict(host=host, port=port, unit=unit,
                             kind=register["type"], address=address, scale=scale)
    return poll, timeout, devices


def read_device(client, spec):
    if not client.connect():
        raise ConnectionError(f"Modbus endpoint {spec['host']}:{spec['port']} unavailable")
    if spec["kind"] == "input":
        reply = client.read_input_registers(address=spec["address"], count=1, device_id=spec["unit"])
        if reply.isError():
            raise RuntimeError(f"Modbus error: {reply}")
        return decode_int16(reply.registers[0]) * spec["scale"]
    reply = client.read_coils(address=spec["address"], count=1, device_id=spec["unit"])
    if reply.isError():
        raise RuntimeError(f"Modbus error: {reply}")
    return bool(reply.bits[0])


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def collect(devices, connections, publisher=None):
    status = {"source": "pi-gateway", "timestamp": timestamp(), "connected": [], "errors": {}}
    for name, spec in devices.items():
        client = connections[name]
        try:
            value = read_device(client, spec)
            payload = {"value": value, "timestamp": timestamp(), "source": name}
            if publisher is not None:
                publisher.publish(f"factory/ot/{name}", json.dumps(payload), qos=0)
            else:
                print(f"[PASS] {name} {spec['host']}:{spec['port']} = {value}")
            status["connected"].append(name)
        except (OSError, ValueError, RuntimeError, ModbusException, IndexError) as error:
            client.close()
            LOG.warning("%s (%s:%d): %s", name, spec["host"], spec["port"], error)
            status["errors"][name] = str(error)
    if publisher is not None:
        publisher.publish("factory/ot/gateway/status", json.dumps(status), qos=0)
    return status


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", action="store_true", help="Read each endpoint once; do not publish")
    parser.add_argument("--config", default=os.getenv("OT_DEVICE_CONFIG", str(DEFAULT_CONFIG)))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    poll, timeout, devices = load_config(args.config)
    connections = {name: modbus_client(spec["host"], port=spec["port"], timeout=timeout, retries=0)
                   for name, spec in devices.items()}
    publisher = None
    try:
        if args.probe:
            return int(bool(collect(devices, connections)["errors"]))
        publisher = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="iiot-modbus-collector")
        mqtt_tls(publisher)
        publisher.connect(os.getenv("MQTT_HOST", "broker"), int(os.getenv("MQTT_PORT", "1883")), keepalive=60)
        publisher.loop_start()
        LOG.info("Polling %d configured devices every %.2fs (best effort)", len(devices), poll)
        while True:
            started = time.monotonic()
            collect(devices, connections, publisher)
            time.sleep(max(0, poll - (time.monotonic() - started)))
    finally:
        for connection in connections.values():
            connection.close()
        if publisher is not None:
            publisher.disconnect()
            publisher.loop_stop()


if __name__ == "__main__":
    raise SystemExit(main())
