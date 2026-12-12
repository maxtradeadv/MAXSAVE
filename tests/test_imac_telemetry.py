import importlib.util
import json
from pathlib import Path
import threading
import time
import unittest
from http.client import HTTPConnection
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / "research/mobile-miner/imac-relay-bridge.py"
spec = importlib.util.spec_from_file_location("imac_bridge", path)
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class ImacTelemetryTests(unittest.TestCase):
    def test_authenticated_ephemeral_storage(self):
        token = "a" * 64
        with bridge.BridgeServer(token, port=0) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def call(method="GET", report=None, auth=token, query=""):
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        headers = {"Authorization": "Bearer " + auth}
                        body = json.dumps(report).encode() if report is not None else None
                        conn.request(method, "/api/v2/monitor-telemetry"+query, body, headers)
                        res = conn.getresponse()
                        return res.status, json.loads(res.read())
                    finally:
                        conn.close()
                now = int(time.time())
                report = dict(schema=1, source="miner-reported", ledger_authority=False,
                              worker="iMac", address="b"*64, timestamp=now, total_hashes=500,
                              rate_10s=500, rate_60s=None, rate_15m=None, peak_hs=520)
                with patch.object(bridge, "relay_request", side_effect=AssertionError("Never access native relay")):
                    self.assertEqual(call(auth="c"*64)[0], 401)
                    self.assertEqual(call(query="?x=1")[0], 400)
                    self.assertEqual(call("POST", dict(report, total_hashes=-1))[0], 400)
                    self.assertEqual(call("POST", dict(report, timestamp=now-301))[0], 400)
                    self.assertEqual(call("POST", report)[0], 200)
                    self.assertEqual(call("POST", report)[0], 429)
                    status, snapshot = call()
                    self.assertEqual(status, 200)
                    self.assertFalse(snapshot["ledger_authority"])
                    self.assertEqual(snapshot["workers"][0]["rate_10s"], 500)
                    with patch.object(bridge.time, "time", return_value=now+901):
                        self.assertEqual(call()[1]["workers"], [])
            finally:
                server.shutdown()
                thread.join(5)

    def test_direct_credentials_are_scoped(self):
        with bridge.BridgeServer("a"*64, port=0, telemetry_tokens={"GET":"b"*64,"POST":"c"*64}) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def call(method, path, token, headers=None):
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        conn.request(method, path, headers=dict(headers or {}, Authorization="Bearer "+token))
                        res = conn.getresponse()
                        return res.status, dict(res.getheaders()), res.read()
                    finally:
                        conn.close()
                route = "/api/v2/monitor-telemetry"
                self.assertEqual(call("GET", route, "b"*64)[0], 200)
                self.assertEqual(call("GET", route, "c"*64)[0], 401)
                self.assertEqual(call("POST", route, "b"*64)[0], 401)
                self.assertEqual(call("POST", route, "c"*64)[0], 400)
                self.assertEqual(call("GET", "/api/v2/status", "b"*64)[0], 401)
                self.assertEqual(call("GET", "/api/v2/status", "c"*64)[0], 401)
                headers = {"Origin":"https://mobile.maxsave.workers.dev",
                           "Access-Control-Request-Method":"GET",
                           "Access-Control-Request-Headers":"authorization"}
                self.assertEqual(call("OPTIONS", route, "", headers)[0], 204)
                headers["Origin"] = "https://example.invalid"
                self.assertEqual(call("OPTIONS", route, "", headers)[0], 403)
            finally:
                server.shutdown()
                thread.join(5)

    def test_standalone_assets_do_not_expose_telemetry(self):
        with bridge.BridgeServer("a"*64, port=0) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for path, status in (("/monitor/",200),("/monitor/?utm_source=chatgpt.com",200),("/monitor/telemetry.js",200),("/monitor/telemetry.js?v=1",200),("/monitor/telemetry.css",200),("/api/v2/monitor-telemetry",401),("/api/v2/monitor-telemetry?utm_source=chatgpt.com",401),("/monitor/unknown?utm_source=chatgpt.com",401)):
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        conn.request("GET",path)
                        res = conn.getresponse()
                        self.assertEqual(res.status,status)
                        body=res.read()
                        self.assertNotIn(b"a"*64,body)
                        if status==200:
                            self.assertIn("default-src 'none'",res.getheader("Content-Security-Policy"))
                            if path.endswith(".css"):
                                self.assertTrue(res.getheader("Content-Type").startswith("text/css"))
                                self.assertIn("style-src 'self'",res.getheader("Content-Security-Policy"))
                    finally:
                        conn.close()
            finally:
                server.shutdown()
                thread.join(5)
