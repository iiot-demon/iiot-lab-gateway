import importlib.util
import pathlib
import tempfile
import unittest
from unittest.mock import patch, Mock

FILE = pathlib.Path(__file__).resolve().parents[1] / "harden.py"
spec = importlib.util.spec_from_file_location("hardening", FILE)
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)

POLICY = dict(admin="yhwach", ssh_allow=[("eth0", "192.168.10.2/32"),
                                       ("wlan0", "2001:db8::1/128")],
              ssh_ports=[22, 2222], vxlan_peer="192.168.10.2",
              vxlan_local="192.168.10.1", vxlan_iface="eth0", vxlan_port=4789)


class TestPolicy(unittest.TestCase):
    def test_scoped_firewall(self):
        rules = h.render_nft(POLICY)
        self.assertIn("policy drop", rules)
        self.assertIn("ct state established,related accept", rules)
        self.assertIn('iifname "eth0" ip saddr 192.168.10.2/32 tcp dport { 22, 2222 }', rules)
        self.assertIn('iifname "wlan0" ip6 saddr 2001:db8::1/128', rules)
        self.assertIn("ct original ip daddr 172.30.88.1", rules)
        self.assertIn("ct original proto-dst 1883", rules)
        self.assertIn("ct status dnat ct direction original counter drop", rules)
        self.assertNotIn("flush ruleset", rules)
        self.assertNotIn("iiot_cloud_guard", rules)
        self.assertNotIn("hook output", rules)
        self.assertNotIn("5005", rules)

    def test_bad_management_inputs(self):
        for value in ("eth0,0.0.0.0/0", "wlan0,::/0", "br-sim,172.30.88.0/24",
                      'x";flush ruleset,1.2.3.4', "eth0,nope", "eth0"):
            with self.subTest(value=value), self.assertRaises((h.Refused, ValueError)):
                h.parse_allow(value)
        self.assertEqual(h.parse_allow("eth0,192.168.10.2"), ("eth0", "192.168.10.2/32"))

    def test_safe_sysctl_scope(self):
        keys = set(h.SYS_MIN) | set(h.SYS_ZERO)
        for forbidden in ("net.ipv4.ip_forward", "net.ipv4.conf.all.rp_filter",
                          "net.ipv6.conf.all.disable_ipv6", "kernel.unprivileged_bpf_disabled"):
            self.assertNotIn(forbidden, keys)
        self.assertTrue(h.optional_interface_key("net.ipv4.conf.eth0.send_redirects"))
        self.assertFalse(h.optional_interface_key("net.ipv4.conf.all.send_redirects"))

    def test_persistence_and_modes(self):
        specs = h.file_specs(POLICY, {"fs.protected_symlinks": 1})
        self.assertEqual(specs[str(h.SUDO)][1], 0o440)
        self.assertIn("OnActiveSec=10min", specs[str(h.TIMER_PATH)][0])
        self.assertIn("rollback --automatic", specs[str(h.ROLLBACK_PATH)][0])
        self.assertIn("ExecStop=-/usr/sbin/nft delete table inet iiot_pi_host", specs[str(h.UNIT_PATH)][0])
        self.assertIn("SystemMaxUse=128M", specs[str(h.JOURNAL)][0])
        self.assertIn("ProcessSizeMax=0", specs[str(h.CORE)][0])
        self.assertEqual(len(specs[str(h.AUDIT)][0].splitlines()), len(h.WATCH_PATHS))

    def test_no_overwriting(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "managed.conf"
            h.write_new(p, "original", 0o600)
            with self.assertRaises(FileExistsError):
                h.write_new(p, "replacement")
            self.assertEqual(p.read_text(), "original")
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)

    @patch.object(h, "run")
    @patch.object(h, "save")
    def test_committed_ignores_automatic_rollback(self, save, run):
        h.rollback({"phase": "committed"}, automatic=True)
        run.assert_not_called()
        save.assert_not_called()

    @patch.object(h, "run")
    @patch.object(h, "save")
    @patch.object(h, "active", return_value=False)
    def test_partial_rollback_does_not_flush_foreign_rules(self, active, save, run):
        with patch.object(h, "UNIT_PATH", pathlib.Path("/this-does-not-exist")), \
             patch.object(h, "TIMER_PATH", pathlib.Path("/this-does-not-exist")):
            s = {"phase": "applying", "files": {}, "old": {}, "firewall_started": True}
            run.return_value = Mock(returncode=0)
            h.rollback(s)
        calls = [tuple(x.args) for x in run.call_args_list]
        self.assertIn(("nft", "delete", "table", "inet", h.TABLE), calls)
        self.assertNotIn(("nft", "flush", "ruleset"), calls)
        self.assertEqual(s["phase"], "rolled_back")
        save.assert_called_once()

    @patch.object(h, "out")
    @patch.object(h.shutil, "disk_usage")
    def test_readonly_refused(self, disk_usage, out):
        out.return_value = "ro,relatime"
        with self.assertRaisesRegex(h.Refused, "not writable"):
            h.health()
        disk_usage.assert_not_called()

    @patch.object(h, "out")
    @patch.object(h.shutil, "disk_usage", return_value=Mock(free=2**31))
    def test_io_error_refused(self, disk_usage, out):
        out.side_effect = ["rw"] * 5 + ["EXT4-fs error (device sda2): bad journal"]
        with self.assertRaisesRegex(h.Refused, "storage/power errors"):
            h.health()


if __name__ == "__main__":
    unittest.main()
