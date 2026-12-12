import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / "research/mobile-miner/desktop-telemetry.py"
spec = importlib.util.spec_from_file_location("desktop_telemetry", path)
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class DesktopTelemetryTests(unittest.TestCase):
    def test_real_report_format(self):
        self.assertEqual(adapter.parse_report(
            "miner speed 10s/60s/15m \x1b[1;36m325.0 270.5 -\x1b[0m H/s max "
            "\x1b[36m350.0\x1b[0m H/s · 55,868 hashes"),
            dict(rate_10s=325.0, rate_60s=270.5, rate_15m=None,
                 peak_hs=350.0, total_hashes=55868))

    def test_non_reports_and_invalid_values(self):
        for line in ("wallet password", "speed 10s/60s/15m -1 2 3 H/s max 4 H/s · 5 hashes",
                     "speed 10s/60s/15m 1 2 3 H/s max 4 H/s · 999999999999999999 hashes",
                     "x" * 4097):
            self.assertIsNone(adapter.parse_report(line))
