"""Read-only Modbus TCP telemetry collector for the Debian OT simulation.

The four simulated devices listen on 5020 internally but the *Debian host*
publishes distinct ports 15020/15021/15030/15031. Pi is another Modbus client,
NOT the process controller. No Modbus write functions are used.
"""
import json
import logging
import os
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
from pymodbus.client import ModbusTcpClient

LOG = logging.getLogger("collector")


def decode_int16(raw):
    return raw - 65536 if raw >= 32768 else raw


def endpoints(env=os.environ):
    return {
        "temperature": (int(env.get("OT_TEMPERATURE_PORT", "15020")), "sensor"),
        "level": (int(env.get("OT_LEVEL_PORT", "15021")), "sensor"),
        "heater": (int(env.get("OT_HEATER_PORT", "15030")), "actuator"),
        "valve": (int(env.get("OT_VALVE_PORT", "15031")), "actuator"),
    }


def read_device(host, port, kind):
    client = ModbusTcpClient(host, port=port, timeout=1.5, retries=0)
    try:
        if not client.connect():
            raise ConnectionError(f"Modbus endpoint {host}:{port} unavailable")
        if kind == "sensor":
            reply = client.read_input_registers(address=0, count=1, device_id=1)
            if reply.isError():
                raise RuntimeError(f"Modbus error: {reply}")
            return decode_int16(reply.registers[0]) / 100.0
        reply = client.read_coils(address=0, count=1, device_id=1)
        if reply.isError():
            raise RuntimeError(f"Modbus error: {reply}")
        return bool(reply.bits[0])
    finally:
        client.close()


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    host = os.getenv("OT_HOST", "192.168.10.3")
    poll = max(0.5, float(os.getenv("OT_POLL_SECONDS", "2")))
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="iiot-modbus-collector")
    client.connect(os.getenv("MQTT_HOST", "broker"), int(os.getenv("MQTT_PORT", "1883")), keepalive=60)
    client.loop_start()
    LOG.info("Polling OT Modbus on %s at %.2fs intervals", host, poll)
    try:
        while True:
            status = {"source": "pi-gateway", "timestamp": timestamp(), "connected": [], "errors": {}}
            for name, (port, kind) in endpoints().items():
                try:
                    value = read_device(host, port, kind)
                    topic = f"factory/ot/{name}"
                    payload = {"value": value, "timestamp": timestamp(), "source": name}
                    client.publish(topic, json.dumps(payload), qos=0)
                    status["connected"].append(name)
                except (OSError, ValueError, RuntimeError) as error:
                    LOG.warning("%s (%s:%d): %s", name, host, port, error)
                    status["errors"][name] = str(error)
            client.publish("factory/ot/gateway/status", json.dumps(status), qos=0)
            time.sleep(poll)
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
