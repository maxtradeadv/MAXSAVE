"""Loopback CORS adapter for a private mobile trial with an existing relay."""
import argparse
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


READ_PATHS = {"/api/v2/" + name for name in ("status", "blocks", "mempool", "branch", "block")}
WRITE_PATH = "/api/v2/blocks"
BODY_LIMIT = 96 * 1024
RESPONSE_LIMIT = 8 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body=b"", content_type=None):
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Vary", "Origin")
        if self.headers.get("Origin") == self.server.origin:
            self.send_header("Access-Control-Allow-Origin", self.server.origin)
        if status == 204 and self.command == "OPTIONS":
            self.send_header("Access-Control-Allow-Methods", "POST")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
        if content_type:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_OPTIONS(self):
        if self.headers.get("Origin") != self.server.origin:
            return self.reply(403)
        requested = self.headers.get("Access-Control-Request-Headers", "").lower().strip()
        if (self.path != WRITE_PATH or self.headers.get("Access-Control-Request-Method") != "POST"
                or requested != "content-type"):
            return self.reply(400)
        self.reply(204)

    def do_GET(self):
        if (not self.path.startswith("/api/v2/")
                or urlsplit(self.path).path not in READ_PATHS):
            return self.reply(404)
        self.forward()

    def do_POST(self):
        if self.path != WRITE_PATH:
            return self.reply(404)
        if self.headers.get_content_type() != "application/json":
            return self.reply(415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.reply(400)
        if not 0 < size <= BODY_LIMIT or self.headers.get("Transfer-Encoding"):
            return self.reply(400)
        self.forward(size)

    def forward(self, size=0):
        if self.headers.get("Origin") != self.server.origin:
            return self.reply(403)
        headers = {"Content-Type": "application/json"} if size else {}
        conn = HTTPConnection("127.0.0.1", self.server.upstream_port, timeout=12)
        try:
            self.connection.settimeout(12)
            body = self.rfile.read(size) if size else None
            if body is not None and len(body) != size:
                return self.reply(400)
            conn.request(self.command, self.path, body=body, headers=headers)
            result = conn.getresponse()
            data = result.read(RESPONSE_LIMIT + 1)
            if len(data) > RESPONSE_LIMIT or 300 <= result.status < 400:
                return self.reply(502)
        except (OSError, HTTPException):
            return self.reply(503)
        finally:
            conn.close()
        self.reply(result.status, data, result.getheader("Content-Type"))


def https_origin(value):
    try:
        url = urlsplit(value)
        authority = url.hostname + (":" + str(url.port) if url.port not in (None, 443) else "")
        if url.scheme == "https" and value == "https://" + authority:
            return value
    except (ValueError, TypeError):
        pass
    raise argparse.ArgumentTypeError("Use the exact HTTPS site origin with no path or trailing slash")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", type=https_origin, required=True)
    parser.add_argument("--upstream-port", type=int, required=True)
    parser.add_argument("--port", type=int, default=18450)
    args = parser.parse_args()
    if (not all(1 <= port <= 65535 for port in (args.port, args.upstream_port))
            or args.port == args.upstream_port):
        parser.error("Use distinct valid loopback ports")
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.origin = args.origin
        server.upstream_port = args.upstream_port
        print("Trial proxy on 127.0.0.1:%s for %s" % (args.port, args.origin), flush=True)
        server.serve_forever()
