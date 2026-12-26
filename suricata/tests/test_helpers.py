"""Offline unit tests for the configuration renderer and Wazuh localfile guard."""
import importlib.util
import pathlib
import unittest

import yaml


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HERE = pathlib.Path(__file__).resolve().parents[2]
renderer = load(HERE / "suricata/files/render_config.py")
check = load(HERE / "wazuh/files/check_suricata_config.py")
EVE = "/var/log/iiot-suricata/eve.json"


class Helpers(unittest.TestCase):
    def test_passive_config(self):
        rendered = yaml.safe_load(renderer.render(
            "vars: {}\noutputs: []\n",
            {"groups": {"IIOT_DEVICES": ["172.30.88.20"]},
             "mirrors": [{"port": "iiot-ids-ot"}, {"port": "iiot-ids-cloud"}]},
            "/etc/iiot-suricata", "/var/log/iiot-suricata"))
        self.assertEqual(rendered["app-layer"]["protocols"]["modbus"]["detection-ports"]["dp"], "[502,5020]")
        self.assertEqual([x["interface"] for x in rendered["af-packet"]], ["iiot-ids-ot", "iiot-ids-cloud"])
        self.assertTrue(all("copy-mode" not in x for x in rendered["af-packet"]))
        eve = rendered["outputs"][0]["eve-log"]
        self.assertEqual(len(eve["types"]), 1)
        self.assertFalse(eve["types"][0]["alert"]["payload"])
        self.assertFalse(eve["types"][0]["alert"]["metadata"])

    def test_existing_agent_config_is_preserved(self):
        block = "<ossec_config>\n<client/>\n</ossec_config>\n"
        self.assertEqual(check.state(block, EVE), "absent")
        entry = f"<localfile><location>{EVE}</location><log_format>json</log_format></localfile>"
        present = block.replace("</ossec_config>", entry + "\n</ossec_config>")
        self.assertEqual(check.state(present, EVE), "present")
        with self.assertRaises(ValueError):
            check.state(present + present, EVE)
        with self.assertRaises(ValueError):
            check.state(present.replace("<log_format>json</log_format>", "<log_format>syslog</log_format>"), EVE)
        with self.assertRaises(ValueError):
            check.state("<ossec_config></ossec_config>", EVE)


if __name__ == "__main__":
    unittest.main()
