import configparser
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]

class CloudOverlayTests(unittest.TestCase):
    def test_inventory(self):
        c = configparser.ConfigParser()
        c.read(ROOT / "ovs-host/host.ini")
        v = c["ovs:vars"]
        self.assertEqual(v["tunnel_key"], "100")
        self.assertEqual(v["cloud_key"], "200")
        self.assertEqual(v["cloud_bridge"], "br-cloud")
        self.assertEqual(v["cloud_tunnel"], "vxlan1")
        self.assertEqual(v["cloud_address"], "172.30.99.1/24")
        self.assertEqual(v["cloud_peer_ip"], "172.30.99.2")
    def test_overlay_lifecycle(self):
        for action in ("up", "verify", "down"):
            play = yaml.safe_load((ROOT / "ovs-host/playbooks" / (action + ".yaml")).read_text())[0]
            self.assertTrue(play["become"])
            self.assertEqual(play["hosts"], "ovs")
        guard = (ROOT / "ovs-host/templates/cloud-guard.nft.j2").read_text()
        self.assertIn("table inet iiot_cloud_guard", guard)
        self.assertNotIn("flush ruleset", guard)
