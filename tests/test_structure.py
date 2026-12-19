import unittest
import configparser
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]


class StructureTests(unittest.TestCase):
    def test_three_services(self):
        config = yaml.safe_load((ROOT / "compose.yaml").read_text())
        self.assertEqual({"broker", "modbus-collector", "wifi-accelerometer", "cloud-forwarder"}, set(config["services"]))
        self.assertEqual(["cloud"], config["services"]["cloud-forwarder"]["profiles"])
        self.assertIn("MQTT_BIND_IP", config["services"]["broker"]["ports"][0])
        self.assertIn("UDP_BIND_IP", config["services"]["wifi-accelerometer"]["ports"][0])

    def test_gateway_services_use_one_prebuilt_image(self):
        services = yaml.safe_load((ROOT / "compose.yaml").read_text())["services"]
        images = set()
        for name in ("modbus-collector", "wifi-accelerometer", "cloud-forwarder"):
            service = services[name]
            self.assertNotIn("build", service)
            self.assertEqual("missing", service["pull_policy"])
            images.add(service["image"])
        self.assertEqual({"${GATEWAY_IMAGE:-ghcr.io/iiot-demon/iiot-lab-gateway:main}"}, images)

    def test_deployment_paths_never_build(self):
        paths = [
            "gateway/playbooks/up.yaml",
            "gateway/playbooks/cloud-up.yaml",
            "wifi-ap/playbooks/up.yaml",
            "ansible/playbooks/deploy.yml",
            "ansible/playbooks/cloud-forwarder.yml",
            "scripts/app-lifecycle.sh",
        ]
        for path in paths:
            with self.subTest(path=path):
                content = (ROOT / path).read_text()
                self.assertNotIn("--build", content)
                self.assertIn("--no-build", content)

    def test_wifi_ap_activation_is_conditional_and_waits_longer(self):
        playbook = yaml.safe_load((ROOT / "wifi-ap/playbooks/up.yaml").read_text())
        tasks = {task["name"]: task for task in playbook[0]["tasks"]}
        saved = tasks["Read current AP profile settings without exposing the password"]
        self.assertTrue(saved["no_log"])
        self.assertFalse(saved["changed_when"])
        self.assertIn("--show-secrets", saved["ansible.builtin.command"]["argv"])
        configure = tasks["Configure AP and shared IPv4 DHCP without changing uplink"]
        self.assertTrue(configure["no_log"])
        self.assertIn("ap_saved_settings.stdout_lines", configure["when"][1])
        activate = tasks["Activate dedicated AP"]
        self.assertIn("default(90)", activate["ansible.builtin.command"]["argv"][2])
        self.assertIn("ap_configure.changed", activate["when"][1])
        self.assertIn("ap_runtime.stdout_lines", activate["when"][1])
        self.assertIn("ap_address", activate["when"][1])

    def test_complete_insecure_startup_imports_layers_in_order(self):
        directory = ROOT / "insecure"
        cfg = configparser.ConfigParser()
        cfg.read(directory / "ansible.cfg")
        sources = [entry.strip() for entry in cfg["defaults"]["inventory"].split(",")]
        self.assertEqual(["../raspberry-host/host.ini", "../ovs-host/host.ini",
                          "../gateway/host.ini", "../wifi-ap/host.ini"], sources)
        for source in sources:
            self.assertTrue((directory / source).is_file())
        plays = yaml.safe_load((directory / "up.yaml").read_text())
        self.assertTrue(plays[0]["any_errors_fatal"])
        imports = [play["ansible.builtin.import_playbook"] for play in plays[1:]]
        self.assertEqual([
            "../raspberry-host/playbooks/up.yaml", "../ovs-host/playbooks/up.yaml",
            "../gateway/playbooks/up.yaml", "../wifi-ap/playbooks/up.yaml",
            "../gateway/playbooks/cloud-up.yaml", "../gateway/playbooks/verify.yaml",
        ], imports)
        for playbook in imports:
            self.assertTrue((directory / playbook).is_file())

    def test_ethernet_ssh_guard_only_runs_for_real_underlay_changes(self):
        playbook = yaml.safe_load((ROOT / "raspberry-host/playbooks/up.yaml").read_text())
        tasks = {task["name"]: task for task in playbook[0]["tasks"]}
        for name in ("Require Wi-Fi SSH or console for underlay changes",
                     "Refuse changing the current Ethernet SSH transport"):
            conditions = tasks[name]["when"]
            self.assertIn("needs_underlay_change | bool", conditions)
            self.assertIn("lookup('ansible.builtin.env', 'SSH_CONNECTION') | length > 0", conditions)
        guard = tasks["Refuse changing the current Ethernet SSH transport"]
        self.assertIn("uplink_ifname", guard["ansible.builtin.assert"]["that"])
        for task in tasks.values():
            cmd = task.get("ansible.builtin.command", {})
            argv = cmd.get("argv", [])
            if argv[:1] == ["nmcli"] and (
                argv[1:3] in [["connection", "add"], ["connection", "modify"]]
                or "up" in argv
            ):
                self.assertIn("needs_underlay_change | bool", task["when"])

    def test_debian_ot_ansible_inventory(self):
        inv = (ROOT / 'ansible/inventory.example.ini').read_text()
        self.assertIn('ansible_host=192.168.10.1', inv)
        self.assertIn('ansible_user=yhwach', inv)
        self.assertNotIn('ansible_host=192.168.0.62', inv)

    def test_scenario_names(self):
        insecure = yaml.safe_load((ROOT / "scenarios/insecure.yml").read_text())
        secure = yaml.safe_load((ROOT / "scenarios/secure.yml").read_text())
        self.assertEqual(insecure["status"], "deployable_with_prerequisites")
        self.assertEqual(secure["status"], "planned_not_deployable")


if __name__ == "__main__":
    unittest.main()
