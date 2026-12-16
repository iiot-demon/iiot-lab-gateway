import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services'))

from modbus_collector import decode_int16, load_config, read_device
from unittest.mock import Mock
from udp_receiver import normalize_packet


class CollectorTests(unittest.TestCase):
    def test_signed_decode(self):
        self.assertEqual(decode_int16(65535), -1)
        self.assertEqual(decode_int16(2150), 2150)

    def test_routed_inventory(self):
        poll, timeout, devices = load_config(ROOT / "config/devices.yaml")
        self.assertEqual(2, poll)
        self.assertEqual({"temperature": "172.30.88.20", "level": "172.30.88.21",
                          "heater": "172.30.88.30", "valve": "172.30.88.31"},
                         {name: spec["host"] for name, spec in devices.items()})
        self.assertEqual({5020}, {spec["port"] for spec in devices.values()})

    def test_read_only_register_and_coil(self):
        _, _, devices = load_config(ROOT / "config/devices.yaml")
        client = Mock()
        client.connect.return_value = True
        reply = Mock()
        reply.isError.return_value = False
        reply.registers = [65535]
        reply.bits = [True]
        client.read_input_registers.return_value = reply
        client.read_coils.return_value = reply
        self.assertAlmostEqual(-0.01, read_device(client, devices["temperature"]))
        self.assertIs(True, read_device(client, devices["heater"]))
        client.read_input_registers.assert_called_once_with(address=0, count=1, device_id=1)
        client.read_coils.assert_called_once_with(address=0, count=1, device_id=1)


class UDPSensorTests(unittest.TestCase):
    def test_valid_packet(self):
        self.assertEqual(normalize_packet(b'{"x":0,"y":-1.3,"z":9.8,"seq":1,"timestamp_ms":50}'),
                         {"x": 0.0, "y": -1.3, "z": 9.8, "seq": 1, "timestamp_ms": 50})

    def test_missing_axis(self):
        with self.assertRaises(ValueError):
            normalize_packet(b'{"x":1,"y":2}')

    def test_invalid_finite(self):
        with self.assertRaises(ValueError):
            normalize_packet(b'{"x":NaN,"y":1,"z":2}')

    def test_reject_boolean_value(self):
        with self.assertRaises(ValueError):
            normalize_packet(b'{"x":true,"y":1,"z":2}')

    def test_reject_negative_seq(self):
        with self.assertRaises(ValueError):
            normalize_packet(b'{"x":1,"y":1,"z":1,"seq":-1}')


if __name__ == '__main__':
    unittest.main()
