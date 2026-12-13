import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))
from cloud_forwarder import forwarded_topic


class TopicFilterTests(unittest.TestCase):
    def test_only_ot_telemetry(self):
        self.assertTrue(forwarded_topic("factory/ot/temperature"))
        self.assertTrue(forwarded_topic("factory/ot/gateway/status"))
        self.assertTrue(forwarded_topic("factory/ot/phone/accelerometer"))
        self.assertFalse(forwarded_topic("factory/analytics/process"))
        self.assertFalse(forwarded_topic("factory/ot/"))
        self.assertFalse(forwarded_topic("factory/otevil/temperature"))


if __name__ == "__main__":
    unittest.main()
