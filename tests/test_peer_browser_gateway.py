import http.client
from pathlib import Path
import sys
from threading import Thread
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine-v2"))
from peer_service import PeerService, browser_origin


class BrowserGatewayTest(unittest.TestCase):
    def test_only_configured_origin_receives_cors_on_mobile_routes(self):
        origin = "https://mobile.example"
        journal = Mock()
        journal.db.execute.return_value = []
        with PeerService(("127.0.0.1", 0), journal, bytes(32), cors_origin=origin) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()

            def request(method, path, headers):
                conn = http.client.HTTPConnection(*server.server_address, timeout=2)
                try:
                    conn.request(method, path, headers=headers)
                    with conn.getresponse() as response:
                        response.read()
                        return response.status, dict(response.getheaders())
                finally:
                    conn.close()

            try:
                path = "/api/v2/blocks?after=0"
                approved = {"Origin": origin, "Access-Control-Request-Method": "POST",
                            "Access-Control-Request-Headers": "content-type"}
                status, headers = request("OPTIONS", "/api/v2/blocks", approved)
                self.assertEqual(status, 204)
                self.assertEqual(headers["Access-Control-Allow-Origin"], origin)
                self.assertEqual(headers["Access-Control-Allow-Methods"], "GET, POST")
                self.assertNotIn("Access-Control-Allow-Credentials", headers)
                self.assertEqual(request("OPTIONS", "/api/v2/mempool", approved)[0], 403)
                denied = dict(approved, Origin="https://unrelated.example")
                status, headers = request("OPTIONS", "/api/v2/blocks", denied)
                self.assertEqual(status, 403)
                self.assertNotIn("Access-Control-Allow-Origin", headers)
                self.assertEqual(request("GET", path, {"Origin": origin})[1]
                                 ["Access-Control-Allow-Origin"], origin)
                self.assertNotIn("Access-Control-Allow-Origin", request("GET", path, {})[1])
                self.assertNotIn("Access-Control-Allow-Origin",
                                 request("GET", "/api/v2/branch", {"Origin": origin})[1])
            finally:
                server.shutdown()
                worker.join(timeout=2)

    def test_origin_must_be_exact_and_https(self):
        for value in ("*", "http://mobile.example", "https://mobile.example/",
                      "https://user@mobile.example", "https://mobile.example?x=1",
                      "https://mobile.example\r\nX-Injected: value"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                browser_origin(value)
