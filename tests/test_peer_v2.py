import sys,unittest,base64
from pathlib import Path
from hashlib import sha256
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_v2 import PeerClient,peer_url
from pow_header_candidate import ResearchHeader

class PeerTests(unittest.TestCase):
    def test_failover_independent_validation(self):
        g=sha256(b"peer-test").digest()
        p=PeerClient(["https://one.example/api/v2/","https://two.example/api/v2/"],g)
        payload=b"test"
        h=ResearchHeader(g,sha256(payload).digest(),1,1,0)
        row={"seq":1,"id":h.block_id.hex(),"parent":g.hex(),"data":base64.b64encode(h.encode()+payload).decode()}
        def request(url,path,body=None):
            if "one.example" in url: raise OSError("offline")
            if path=="status": return {"genesis":g.hex(),"emission_version":4,"database_ok":True}
            return {"blocks":[row] if path.endswith("=0") else []}
        p.request=request
        journal=Mock()
        self.assertEqual(p.sync(journal,100),1)
        journal.accept.assert_called_once_with(h.encode(),payload,local_time=100)
        self.assertEqual(list(p.cursors.values()),[0,1])
        p.cursors[p.urls[1]]=0
        journal.accept.side_effect=ValueError("invalid proof")
        self.assertEqual(p.sync(journal,100),0)
        self.assertEqual(list(p.cursors.values()),[0,0])

    def test_network_boundary(self):
        for url in ["http://example.org/api/v2/","https://user@example.org/api/v2/","https://example.org/api/v2/?x=1"]:
            with self.assertRaises(ValueError):peer_url(url)

    def test_dripping_response_times_out_and_next_peer_still_syncs(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread
        from time import sleep

        genesis = sha256(b"deadline-test").digest()
        status = (
            b'{"genesis":"' + genesis.hex().encode("ascii")
            + b'","emission_version":4,"database_ok":true}'
        )

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path.endswith("/blocks?after=0"):
                    body = b'{"blocks":[]}'
                else:
                    body = status
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    if self.server.drip:
                        for byte in body:
                            self.wfile.write(bytes([byte]))
                            sleep(0.05)
                    else:
                        self.wfile.write(body)
                except OSError:
                    pass

        urls = []
        for drip in (True, False):
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            server.drip = drip
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            urls.append("http://127.0.0.1:{}/api/v2/".format(server.server_port))

        client = PeerClient(urls, genesis, timeout=0.35)
        self.assertEqual(client.sync(Mock(), 100), 1)

    def test_forwarded_port_closing_without_response_is_a_connection_failure(self):
        from socket import SHUT_RDWR
        from socketserver import BaseRequestHandler, TCPServer
        from threading import Thread

        class ClosedUpstream(BaseRequestHandler):
            def handle(self):
                self.request.recv(4096)
                self.request.shutdown(SHUT_RDWR)

        with TCPServer(("127.0.0.1", 0), ClosedUpstream) as server:
            thread = Thread(target=server.handle_request, daemon=True)
            thread.start()
            url = "http://127.0.0.1:{}/api/v2/".format(server.server_address[1])
            client = PeerClient([url], bytes(32), timeout=2)
            with self.assertRaises(ConnectionError):
                client.request(url, "status")
            thread.join(timeout=2)
            self.assertFalse(thread.is_alive())
