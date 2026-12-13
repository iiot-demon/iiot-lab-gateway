import unittest
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]


class StructureTests(unittest.TestCase):
    def test_three_services(self):
        config = yaml.safe_load((ROOT / "compose.yaml").read_text())
        self.assertEqual({"broker", "modbus-collector", "wifi-accelerometer"}, set(config["services"]))
        self.assertIn("MQTT_BIND_IP", config["services"]["broker"]["ports"][0])
        self.assertIn("UDP_BIND_IP", config["services"]["wifi-accelerometer"]["ports"][0])

    def test_scenario_names(self):
        insecure = yaml.safe_load((ROOT / "scenarios/insecure.yml").read_text())
        secure = yaml.safe_load((ROOT / "scenarios/secure.yml").read_text())
        self.assertEqual(insecure["status"], "deployable_with_prerequisites")
        self.assertEqual(secure["status"], "planned_not_deployable")


if __name__ == "__main__":
    unittest.main()
