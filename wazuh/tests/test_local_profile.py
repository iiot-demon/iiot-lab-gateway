import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "files"))
import local_profile as profile
from collector import collecting

CONF = b"""<?xml version="1.0"?>
<ossec_config>
  <!-- unrelated </syscheck> -->
  <client><server><address>manager.invalid</address></server></client>
  <syscheck><disabled>no</disabled><directories>/etc,/bin</directories></syscheck>
  <sca><enabled>yes</enabled></sca>
  <wodle name="syscollector"><disabled>no</disabled></wodle>
</ossec_config>
<ossec_config>
  <localfile><location>journald</location><log_format>journald</log_format></localfile>
</ossec_config>"""
EVE = b'<localfile><location>/eve.json</location><log_format>json</log_format></localfile>'
FRAGMENT = b"""<ossec_config>
  <wodle name="syscollector"><packages>yes</packages></wodle>
  <syscheck><directories>/etc</directories><directories>/lab</directories></syscheck>
  <sca><policies><policy enabled="yes">/lab.yml</policy></policies></sca>
  <localfile><location>journald</location><log_format>journald</log_format><filter field="MESSAGE">^IIOT</filter></localfile>
""" + EVE + b"</ossec_config>"


class LocalProfile(unittest.TestCase):
    def test_roundtrip(self):
        for conf in (CONF, CONF.replace(b"unrelated", "łączność".encode()),
                     CONF.replace(b"<client>", EVE+b"<client>"), b"<ossec_config>\n</ossec_config>"):
            with self.subTest():
                merged = profile.render(conf, FRAGMENT)
                self.assertEqual(profile.render(merged, FRAGMENT), merged)
                self.assertEqual(profile.original(merged), conf)
                for name in (b"/eve.json", b">journald</location>", b"syscollector", b"/lab.yml", b"<packages>yes"):
                    self.assertEqual(merged.count(name), 1)
                self.assertIn(b"<directories>/lab", merged)

    def test_reject_conflicts(self):
        for old in (CONF.replace(b'<client>', EVE+EVE+b'<client>'),
                    CONF.replace(b'<client>', EVE.replace(b'json</log_format>', b'syslog</log_format>')+b'<client>'),
                    CONF.replace(b"<disabled>no", b"<disabled>yes"),
                    CONF.replace(b"<enabled>yes", b"<enabled>no"),
                    CONF+profile.BEGIN, CONF+profile.END):
            with self.assertRaises(ValueError):
                profile.render(old, FRAGMENT)
        for tag in (b"<active-response/>", b"<client/>", b'<wodle name="docker-listener"/>'):
            with self.assertRaises(ValueError):
                profile.render(CONF, FRAGMENT.replace(EVE,tag))

    def test_keep_manual_changes(self):
        changed = profile.render(CONF, FRAGMENT).replace(b"/eve.json", b"/changed.json")
        with self.assertRaises(ValueError):
            profile.original(changed)
        with self.assertRaises(ValueError):
            profile.render(changed, FRAGMENT)

    def test_rotated_eve_requires_new_reader(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root/"42/fd").mkdir(parents=True)
            (root/"42/exe").symlink_to("/var/ossec/bin/wazuh-logcollector")
            eve = root/"eve.json"
            eve.touch()
            os.link(eve, root/"42/fd/7")
            self.assertTrue(collecting(root,eve))
            eve.unlink()
            eve.touch()
            self.assertFalse(collecting(root,eve))
