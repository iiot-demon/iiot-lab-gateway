import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services'))

from modbus_collector import decode_int16, endpoints
from udp_receiver import normalize_packet


class CollectorTests(unittest.TestCase):
    def test_signed_decode(self):
        self.assertEqual(decode_int16(65535), -1)
        self.assertEqual(decode_int16(2150), 2150)

    def test_four_remote_modbus_ports(self):
        expected = {"temperature": 15020, "level": 15021, "heater": 15030, "valve": 15031}
        actual = {name: port for name, (port, _) in endpoints({}).items()}
        self.assertEqual(expected, actual)

    def test_independent_port_override(self):
        self.assertEqual(endpoints({"OT_LEVEL_PORT": "25021"})["level"][0], 25021)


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
