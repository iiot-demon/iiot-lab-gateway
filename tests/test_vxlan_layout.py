import configparser
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]

class PiVxlanLayout(unittest.TestCase):
    def test_layers(self):
        for layer, group in (("raspberry-host", "raspberry"), ("ovs-host", "ovs"), ("gateway", "gateway"), ("wifi-ap", "wifi_ap")):
            for action in ("up", "verify", "down"):
                play = yaml.safe_load((ROOT / layer / "playbooks" / (action + ".yaml")).read_text())[0]
                self.assertEqual(group, play["hosts"])
                self.assertTrue(play["become"])
            self.assertIn("localhost ansible_connection=local", (ROOT / layer / "host.ini").read_text())

    def test_overlay_inventory_matches_gateway(self):
        def read(layer, group):
            c = configparser.ConfigParser(allow_no_value=True)
            c.read(ROOT / layer / "host.ini")
            return c[group + ":vars"]
        ovs, gateway = read("ovs-host", "ovs"), read("gateway", "gateway")
        for key in ("bridge_name", "tunnel_name", "tunnel_local_ip", "tunnel_remote_ip", "tunnel_key", "ot_address", "ot_mtu"):
            self.assertEqual(ovs[key], gateway[key])
        self.assertEqual("192.168.10.2", ovs["tunnel_remote_ip"])
        self.assertEqual("172.30.88.1/24", ovs["ot_address"])
