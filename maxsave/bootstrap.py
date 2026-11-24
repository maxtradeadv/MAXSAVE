"""Serve a single-authority public testnet chain behind a local TLS proxy."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
import json
from pathlib import Path
import socket
import sqlite3
from threading import BoundedSemaphore, Lock, Timer

from .block_store import BlockStore, BlockStoreBusy
from .core import Block, FORMAT, MAX_PAYLOAD
from .network import PUBLIC_TESTNET_GENESIS, PUBLIC_TESTNET_MAX_BLOCKS
from .signing import decode_hex


PROTOCOL = "maxsave-bootstrap-v1"
BLOCK_BATCH_SIZE = 8
MAX_BLOCK_BYTES = FORMAT.size + MAX_PAYLOAD
MAX_CONCURRENT_REQUESTS = 8
REQUEST_TIMEOUT = 10

_BUSY_BODY = b'{"error":"bootstrap busy"}'
_BUSY_RESPONSE = (
    b"HTTP/1.0 503 Service Unavailable\r\n"
    b"Content-Type: application/json; charset=utf-8\r\n"
    b"Cache-Control: no-store\r\nConnection: close\r\nRetry-After: 1\r\n"
    b"Content-Length: " + str(len(_BUSY_BODY)).encode("ascii") + b"\r\n\r\n" + _BUSY_BODY
)


class Conflict(ValueError):
    """The request no longer matches the bootstrap chain."""


class BootstrapServer(ThreadingHTTPServer):
    daemon_threads = False
    request_queue_size = 16

    def __init__(self, address, data_dir):
        self._state_lock = Lock()
        self._slots = BoundedSemaphore(MAX_CONCURRENT_REQUESTS)
        data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        # The application's writer lock also excludes wallet CLI writers in this directory.
        self._writer = sqlite3.connect(data_dir / "wallet-writer.sqlite3", timeout=0,
                                       check_same_thread=False)
        try:
            self._writer.execute("BEGIN IMMEDIATE")
            self._store = BlockStore(data_dir / "blocks.sqlite3", genesis=PUBLIC_TESTNET_GENESIS)
            self._peer = self._store.restore()
            active = self._peer.active_blocks()
            if len(active) != len(self._peer.accepted_blocks()):
                raise ValueError("bootstrap storage contains a competing branch")
            self._blocks = [PUBLIC_TESTNET_GENESIS, *active]
            self._heights = {block.header.block_id: height for height, block in enumerate(self._blocks)}
            self._genesis = self._peer.genesis_id.hex()
            super().__init__(address, Handler)
        except BaseException:
            self._writer.close()
            raise

    def server_close(self):
        try:
            super().server_close()
        finally:
            self._writer.close()

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            try:
                request.settimeout(0.1)
                request.sendall(_BUSY_RESPONSE)
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    @staticmethod
    def _expire_request(request):
        try:
            request.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def process_request_thread(self, request, client_address):
        deadline = Timer(REQUEST_TIMEOUT, self._expire_request, args=(request,))
        deadline.daemon = True
        try:
            deadline.start()
            try:
                super().process_request_thread(request, client_address)
            finally:
                deadline.cancel()
                deadline.join()
        finally:
            self._slots.release()

    def _head(self):
        return {"genesis": self._genesis, "height": len(self._blocks) - 1,
                "tip": self._blocks[-1].header.block_id.hex()}

    def _status(self):
        return {"protocol": PROTOCOL, **self._head(), "max_height": PUBLIC_TESTNET_MAX_BLOCKS}

    def status(self):
        with self._state_lock:
            return self._status()

    def blocks_after(self, parent):
        with self._state_lock:
            height = self._heights.get(parent)
            if height is None:
                raise Conflict("parent is not on the active chain")
            head = self._head()
            page = self._blocks[height + 1:height + 1 + BLOCK_BATCH_SIZE]
        return {**head, "parent": parent.hex(), "blocks": [block.encode().hex() for block in page]}

    def submit(self, encoded):
        block = Block.decode(encoded)
        block_id = block.header.block_id
        if block_id == self._peer.genesis_id:
            raise ValueError("genesis cannot be submitted")
        with self._state_lock:
            height = self._heights.get(block_id)
            if height is not None:
                if self._blocks[height] != block:
                    raise ValueError("block payload does not match the stored block")
                return self._status()
            if block.header.parent != self._blocks[-1].header.block_id:
                raise Conflict("candidate does not extend the current tip")
            if len(self._blocks) - 1 >= PUBLIC_TESTNET_MAX_BLOCKS:
                raise Conflict("the public testnet height limit was reached")
            self._peer.add_on_tip(block, persist=self._store.append)
            self._heights[block_id] = len(self._blocks)
            self._blocks.append(block)
            return self._status()


class Handler(BaseHTTPRequestHandler):
    def version_string(self):
        return PROTOCOL

    def log_message(self, format, *args):
        pass

    def handle(self):
        try:
            super().handle()
        except OSError:
            # The client or request deadline closed the connection.
            pass

    def _json(self, code, value):
        data = json.dumps(value, separators=(",", ":")).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        if code == 503:
            self.send_header("Retry-After", "1")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        try:
            if ("Transfer-Encoding" in self.headers
                    or self.headers.get_all("Content-Length") not in (None, ["0"])):
                raise ValueError("GET does not accept a request body")
            if self.path == "/v1/status":
                result = self.server.status()
            elif path == "/v1/blocks":
                if not query.startswith("after="):
                    raise ValueError("expected an after block ID")
                result = self.server.blocks_after(decode_hex(query[len("after="):], 32))
            else:
                self._json(404, {"error": "unknown endpoint"})
                return
        except Conflict as exc:
            self._json(409, {"error": str(exc)})
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
        else:
            self._json(200, result)

    def _block_body(self):
        types = self.headers.get_all("Content-Type", [])
        if len(types) != 1 or types[0].lower() != "application/octet-stream":
            raise ValueError("expected application/octet-stream")
        if "Transfer-Encoding" in self.headers:
            raise ValueError("transfer encoding is not supported")
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1:
            raise ValueError("expected one content length")
        length = lengths[0]
        if not (1 <= len(length) <= len(str(MAX_BLOCK_BYTES)) and length.isascii() and length.isdecimal()):
            raise ValueError("invalid block length")
        size = int(length)
        if not FORMAT.size <= size <= MAX_BLOCK_BYTES:
            raise ValueError("invalid block length")
        body = self.rfile.read(size)
        if len(body) != size:
            raise ValueError("incomplete block body")
        return body

    def do_POST(self):
        if self.path != "/v1/blocks":
            self._json(404, {"error": "unknown endpoint"})
            return
        try:
            body = self._block_body()
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
            return
        try:
            status = self.server.submit(body)
        except Conflict as exc:
            self._json(409, {"error": str(exc)})
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
        except BlockStoreBusy:
            self._json(503, {"error": "block storage is busy"})
        except (OSError, sqlite3.Error):
            self._json(500, {"error": "block storage failed"})
        else:
            self._json(200, status)


def make_server(data_dir, host="127.0.0.1", port=18766):
    if not IPv4Address(host).is_loopback:
        raise ValueError("bootstrap HTTP must bind to an IPv4 loopback address")
    if not 0 <= port <= 65535:
        raise ValueError("bootstrap port must be between 0 and 65535")
    return BootstrapServer((host, port), Path(data_dir))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18766)
    args = parser.parse_args(argv)
    try:
        with make_server(args.data_dir, args.bind, args.port) as server:
            host, port = server.server_address
            print(json.dumps({"event": "ready", "host": host, "port": port, **server.status()}), flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Bootstrap failed: {exc}\n")


if __name__ == "__main__":
    main()
