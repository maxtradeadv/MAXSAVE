import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch, MagicMock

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

    def test_sender_uses_fixed_https_endpoint_and_header(self):
        response = MagicMock()
        response.__enter__.return_value.status = 200
        with patch.object(adapter.urllib.request, "build_opener") as opener:
            opener.return_value.open.return_value = response
            self.assertTrue(adapter.send_report({"total_hashes": 5}, "a" * 64))
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, adapter.ENDPOINT)
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(request.get_header("Authorization"), "Bearer " + "a" * 64)
            self.assertNotIn(b"a" * 64, request.data)
            self.assertEqual(opener.return_value.open.call_args.kwargs["timeout"], 5)
            self.assertIsInstance(opener.call_args.args[0], adapter.NoRedirect)

    def test_direct_sender_endpoint_and_user_agent(self):
        response = MagicMock()
        response.__enter__.return_value.status = 200
        with patch.object(adapter.urllib.request, "build_opener") as opener:
            opener.return_value.open.return_value = response
            self.assertTrue(adapter.send_report({"total_hashes":5}, "b"*64, adapter.IMAC_ENDPOINT))
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, adapter.IMAC_ENDPOINT)
            self.assertEqual(request.get_header("User-agent"), "MAXSAVE-Telemetry/1.0")
            self.assertEqual(request.get_header("Authorization"), "Bearer "+"b"*64)
            with self.assertRaises(ValueError):
                adapter.send_report({}, "b"*64, "https://example.invalid/")
