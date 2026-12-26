"""Optional outbound-only MQTT process telemetry forwarder to simulated cloud.

This does not use a network bridge between OT and IT, does not expose a server
port and never forwards cloud-originated actuator commands. Scenario 1 is
deliberately plaintext/unauthenticated; secure tunnel and auth come later.
"""
import logging
import os

import paho.mqtt.client as mqtt
from transport_tls import mqtt_tls

LOG = logging.getLogger("cloud-forwarder")


def forwarded_topic(topic):
    return topic.startswith("factory/ot/") and len(topic) > len("factory/ot/")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cloud_host = os.getenv("CLOUD_MQTT_HOST", "").strip()
    if not cloud_host:
        raise SystemExit("CLOUD_MQTT_HOST is required; optional cloud profile disabled until configured")

    source = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="iiot-gateway-cloud-source")
    target = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="iiot-gateway-cloud-forwarder")
    mqtt_tls(source)
    mqtt_tls(target, "CLOUD_MQTT_TLS_DIR")
    connected = {"cloud": False}

    def cloud_connected(client, userdata, flags, reason_code, properties):
        connected["cloud"] = not reason_code.is_failure
        if connected["cloud"]:
            LOG.info("Connected to cloud MQTT %s:%s", cloud_host, os.getenv("CLOUD_MQTT_PORT", "1884"))
        else:
            LOG.error("Cloud MQTT connect rejected: %s", reason_code)

    def cloud_disconnected(client, userdata, flags, reason_code, properties):
        connected["cloud"] = False
        LOG.warning("Cloud MQTT disconnected: %s", reason_code)

    def source_connected(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            LOG.error("Local broker rejected forwarder: %s", reason_code)
            return
        client.subscribe("factory/ot/#", qos=0)
        LOG.info("Subscribed to local factory/ot/#; cloud forwarding enabled")

    def source_message(client, userdata, message):
        if not forwarded_topic(message.topic):
            return
        if not connected["cloud"]:
            return  # Scenario 1 has no store-and-forward; measure outages.
        info = target.publish(message.topic, payload=message.payload, qos=1,
                              retain=False)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            LOG.warning("Cloud publication failed for %s: %s", message.topic, info.rc)

    target.on_connect = cloud_connected
    target.on_disconnect = cloud_disconnected
    source.on_connect = source_connected
    source.on_message = source_message

    target.connect_async(cloud_host, int(os.getenv("CLOUD_MQTT_PORT", "1884")), keepalive=30)
    target.loop_start()
    source.connect_async(os.getenv("MQTT_HOST", "broker"),
                         int(os.getenv("MQTT_PORT", "1883")), keepalive=30)
    try:
        source.loop_forever(retry_first_connection=True)
    finally:
        target.loop_stop()
        target.disconnect()


if __name__ == "__main__":
    main()
