import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class MobileMesh(unittest.TestCase):
    def test_standalone(self):
        script = Path(__file__).resolve().parents[1]/"research/mobile-miner/package-mesh.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("mobile-probe.js", "mobile-probe.wasm", "online-wallet-policy.mjs",
                         "RandomX-LICENSE", "SoftFloat-LICENSE", "icon-180.png", "private.txt"):
                (root/name).write_bytes(b"fixture")
            out = root/"site"
            cmd = [sys.executable, str(script), "--compiled", tmp, "--output", str(out), "--gateway"]
            for bad in ("http://a.example", "https://a.example/path", "https://a.workers.dev.",
                        "https://a.example *", "https://a.example:99999"):
                self.assertNotEqual(subprocess.run(cmd+[bad], capture_output=True).returncode, 0)
                self.assertFalse(out.exists())
            subprocess.run(cmd+["https://a.example", "--gateway", "https://b.example"], check=True)
            self.assertFalse((out/"private.txt").exists())
            headers = (out/"_headers").read_text()
            self.assertNotIn("workers.dev", headers)
            self.assertIn("https://a.example https://b.example", headers)
            self.assertIn("TELEMETRY_ROUTES = []", (out/"public-telemetry-mobile.mjs").read_text())
            self.assertIn('const ASSETS = [\n "mining-checkpoint-v1.json"', (out/"offline-sw.js").read_text())
            self.assertIn("SESSION_BYTES = 67108864", (out/"online-miner.mjs").read_text())
            self.assertFalse((out/"rtc-audit.mjs").exists())
            rtc = root/"audit"
            subprocess.run(cmd+["https://a.example", "--rtc-audit", "--output", str(rtc)], check=True)
            self.assertTrue((rtc/"rtc-audit.mjs").exists())
            self.assertIn("manualAudit as createAudit", (rtc/"online-miner.mjs").read_text())
            self.assertIn('const ASSETS = [\n "rtc-audit.mjs"', (rtc/"offline-sw.js").read_text())
