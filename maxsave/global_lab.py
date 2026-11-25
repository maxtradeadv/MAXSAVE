"""G04 laboratory bootstrap: bounded peer discovery and relay on loopback only.

No public listener or trust in advertised ledger state. This is a test harness
for discovery, not a production Internet transport.
"""
from contextlib import contextmanager, ExitStack
import json
from threading import Event, Thread
from urllib.request import urlopen, ProxyHandler, build_opener
from urllib.parse import urlsplit
from http.server import HTTPServer, BaseHTTPRequestHandler

from .discovery_link import StoredReceiver
from .lan_sync import relay_lan
from .network import DISCOVERY_GENESIS

GENESIS_ID = DISCOVERY_GENESIS.header.block_id.hex()
MAX_PEERS = 8


def discover(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1"
            or parsed.username or parsed.password or parsed.path != "/peers"
            or parsed.query or parsed.fragment):
        raise ValueError("laboratory bootstrap must use loopback")
    # Never follow redirects or use proxies in the laboratory.
    from urllib.request import HTTPRedirectHandler
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(url, timeout=2) as response:
        raw = response.read(4097)
    if len(raw) > 4096:
        raise ValueError("oversized peer list")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("genesis") != GENESIS_ID:
        raise ValueError("wrong bootstrap genesis")
    ports = data.get("ports")
    if (not isinstance(ports, list) or len(ports) > MAX_PEERS
            or any(type(p) is not int or not 1 <= p <= 65535 for p in ports)):
        raise ValueError("invalid peer list")
    return tuple(dict.fromkeys(ports))


@contextmanager
def bootstrap(ports):
    """Static seed manifest for the laboratory; no registration or wallet data."""
    payload = json.dumps({"genesis": GENESIS_ID, "ports": list(ports)}).encode()
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/peers":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        def log_message(self, *args):
            pass
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            yield "http://127.0.0.1:%d/peers" % server.server_port
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def auto_relay(path, own_port, bootstrap_url, *, interval=0.1):
    """Discover seed endpoints once, then retain connections independently."""
    ports = discover(bootstrap_url)
    with ExitStack() as stack:
        for port in ports:
            if port != own_port:
                stack.enter_context(relay_lan(path, "127.0.0.1", port,
                    genesis=DISCOVERY_GENESIS, interval=interval,
                    report=lambda _: None))
        yield ports
