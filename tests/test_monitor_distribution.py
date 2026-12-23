import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.monitor_capacity import scenario, nearest_origins, relay_ring
from public_telemetry_runtime import monitor_origins


class DistributionTests(unittest.TestCase):
    def test_placement(self):
        origins = [f"https://r{i}.example" for i in range(128)]
        ring = relay_ring(origins)
        first = nearest_origins(ring, bytes(32))
        self.assertEqual(len(set(first)), 4)
        self.assertEqual(first, nearest_origins(relay_ring(reversed(origins)), bytes(32)))
        self.assertEqual(first, nearest_origins(ring, b"\xff"*32))
        self.assertEqual(scenario(100, 8)["copies"], 200)
        self.assertGreater(scenario(100, 8, limit=1)["over_capacity"], 0)

    def test_invalid_directory(self):
        for values in (["http://relay.example"], ["https://a.example", "https://a.example/"],
                       ["https://user@a.example"], ["https://a.example/path"]):
            with self.assertRaises(ValueError):
                monitor_origins(values)

    def test_directory_excludes_official_route(self):
        import json
        from scripts import profile_miner
        from maxsave import online_wallet
        from public_telemetry_runtime import create_reporter
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            origins = [f"https://r{i}.example" for i in range(12)]
            path = root/"seeds.json"
            path.write_text(json.dumps(origins))
            args = ["mesh", "--mine", "a"*64, "--peer", "https://peer.example/api/v2/",
                    "--monitor-directory", str(path)]
            with patch.object(sys, "argv", args):
                with self.assertRaises(SystemExit):
                    profile_miner.main(mesh_only=True)

            def inspect():
                self.assertIn("--no-cloudflare", sys.argv)
                reporter = create_reporter(root, allow_cloudflare=False, wallet="a"*64)
                try:
                    self.assertEqual(len(reporter.seeds), 4)
                    self.assertTrue(set(reporter.seeds) <= set(origins))
                finally:
                    reporter.close()
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine-v2"))
            with patch.object(sys, "argv", args + ["--public-monitor"]), patch.object(
                    online_wallet, "ensure_native"), patch("online_node.main", side_effect=inspect) as run:
                profile_miner.main(mesh_only=True)
                run.assert_called_once()
            self.assertIsNone(create_reporter(root, allow_cloudflare=False))

    def test_readonly_field_check(self):
        from scripts.monitor_field import observe, protocol
        from unittest.mock import Mock
        sender = protocol.Ed25519PrivateKey.generate()
        report = protocol.sign(sender, 1500, 1000)
        page = dict(reports=[report], active_identities=99, rate_milli_hs="999999")
        def read(now):
            client = Mock()
            client.page.side_effect = [OSError(), page, page]
            return observe(["a", "b", "c"], client, now)
        self.assertEqual(read(5560)["active_milli_hs"], 1500)
        self.assertEqual(read(5561)["active"], 0)
        self.assertEqual(read(5561)["signed_observed"], 1)
        self.assertIsNone(observe(["a"], Mock(page=Mock(side_effect=OSError)), 1000)["active"])
