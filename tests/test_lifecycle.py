import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class LifecycleSafetyTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(["bash", str(ROOT / "lab.sh"), *args],
                              capture_output=True, text=True,
                              env={**os.environ, "SSH_CONNECTION": "", "SSH_CLIENT": "", "SSH_TTY": ""})

    def test_down_requires_confirmation(self):
        for layer in ("base", "ovs"):
            with self.subTest(layer=layer):
                result = self.run_cli(layer, "down")
                self.assertEqual(result.returncode, 2)
                self.assertIn("--confirm-network-down", result.stderr)

    def test_unknown_action(self):
        self.assertEqual(self.run_cli("base", "destroy").returncode, 2)

    def test_shell_syntax(self):
        for path in [ROOT / "lab.sh", *(ROOT / "scripts").glob("*.sh")]:
            with self.subTest(path=path):
                subprocess.run(["bash", "-n", str(path)], check=True)
