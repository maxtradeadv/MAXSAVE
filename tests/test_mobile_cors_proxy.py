from contextlib import closing
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import unittest

from scripts.mobile_cors_proxy import Handler


class MobileTrialProxy(unittest.TestCase):
    def start_server(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(server.server_close)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.shutdown)
        return server

    def setUp(self):
        forwarded = self.forwarded = []

        class Relay(BaseHTTPRequestHandler):
            def do_GET(self):
                forwarded.append((self.command, self.path, None))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"database_ok":true}')

            def do_POST(self):
                length = int(self.headers["Content-Length"])
                forwarded.append((self.command, self.path, self.rfile.read(length)))
                self.send_response(409)
                self.end_headers()

        relay = self.start_server(Relay)
        self.proxy = self.start_server(Handler)
        self.origin = self.proxy.origin = "https://trial.example"
        self.proxy.upstream_port = relay.server_port

    def request(self, method, path, origin, body=None, **headers):
        with closing(HTTPConnection("127.0.0.1", self.proxy.server_port, timeout=3)) as conn:
            conn.request(method, path, body=body, headers=dict(headers, Origin=origin))
            response = conn.getresponse()
            return response.status, response.getheader("Access-Control-Allow-Origin"), response.read()

    def test_preflight_responds_locally_and_rejects_other_origins(self):
        headers = {"Access-Control-Request-Method": "POST",
                   "Access-Control-Request-Headers": "content-type"}
        self.assertEqual(self.request("OPTIONS", "/api/v2/blocks", self.origin, **headers),
                         (204, self.origin, b""))
        self.assertEqual(self.request("OPTIONS", "/api/v2/blocks", "https://other.example", **headers),
                         (403, None, b""))
        self.assertEqual(self.forwarded, [])

    def test_reads_and_block_submission_keep_upstream_status(self):
        headers = {"Content-Type": "application/json"}
        self.assertEqual(self.request("GET", "/api/v2/status", self.origin),
                         (200, self.origin, b'{"database_ok":true}'))
        self.assertEqual(self.request("POST", "/api/v2/blocks", "https://other.example", b"{}", **headers),
                         (403, None, b""))
        self.assertEqual(self.request("POST", "/api/v2/blocks", self.origin, b"{}", **headers),
                         (409, self.origin, b""))
        self.assertEqual(self.forwarded, [
            ("GET", "/api/v2/status", None), ("POST", "/api/v2/blocks", b"{}")])
