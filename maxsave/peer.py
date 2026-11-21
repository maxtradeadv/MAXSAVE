"""Loopback TCP block exchange for the signed local ledger."""
from contextlib import contextmanager
import socket
from socketserver import BaseRequestHandler, TCPServer
import struct
from threading import Lock, Thread

from .core import Block, FORMAT, GENESIS, MAX_PAYLOAD
from .ledger import LedgerChain


HOST = "127.0.0.1"
TIMEOUT = 2
MAGIC = b"MSVBLOCK\x01" + GENESIS.header.block_id
QUERY = b"MSVKNOWN\x01" + GENESIS.header.block_id
LENGTH = struct.Struct(">I")
ACCEPTED = b"\x01"
REJECTED = b"\x00"


def _receive(sock, size):
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size - len(data))
        if not part:
            raise ValueError("truncated block frame")
        data.extend(part)
    return bytes(data)


class _BlockRequest(BaseRequestHandler):
    def handle(self):
        self.request.settimeout(TIMEOUT)
        result = REJECTED
        try:
            marker = _receive(self.request, len(MAGIC))
            if marker == QUERY:
                if self.server.peer.knows(_receive(self.request, 32)):
                    result = ACCEPTED
            elif marker == MAGIC:
                size, = LENGTH.unpack(_receive(self.request, LENGTH.size))
                if not FORMAT.size <= size <= FORMAT.size + MAX_PAYLOAD:
                    raise ValueError("invalid frame length")
                block = Block.decode(_receive(self.request, size))
                self.server.peer.add(block, persist=self.server.persist)
                result = ACCEPTED
        except (ValueError, OSError):
            pass
        try:
            self.request.sendall(result)
        except OSError:
            pass


def send_block(port, block):
    """Return whether a loopback peer validated the block."""
    payload = block.encode()
    return _request(port, MAGIC + LENGTH.pack(len(payload)) + payload)


def _request(port, message):
    with socket.create_connection((HOST, port), timeout=TIMEOUT) as sock:
        sock.sendall(message)
        response = _receive(sock, 1)
    if response == ACCEPTED:
        return True
    if response == REJECTED:
        return False
    raise ValueError("invalid block response")


class LocalPeer:
    def __init__(self):
        self._ledger = LedgerChain()
        self._lock = Lock()

    @property
    def tip(self):
        with self._lock:
            return self._ledger.tip

    def add(self, block, *, persist=None):
        with self._lock:
            return self._ledger.add(block, persist=persist)

    def add_on_tip(self, block, *, persist=None):
        with self._lock:
            if block.header.parent != self._ledger.tip_id:
                raise ValueError("mining job became stale")
            return self._ledger.add(block, persist=persist)

    def knows(self, block_id):
        with self._lock:
            return self._ledger.knows(block_id)

    def accepted_blocks(self):
        with self._lock:
            return self._ledger.accepted_blocks()

    def active_blocks(self):
        with self._lock:
            return self._ledger.active_blocks()

    def send_active_branch(self, port):
        """Offer this peer's active branch in parent-first order."""
        blocks = self.active_blocks()
        # Known blocks imply known ancestors. Older listeners reject QUERY.
        low, high = 0, len(blocks)
        while low < high:
            middle = (low + high) // 2
            if _request(port, QUERY + blocks[middle].header.block_id):
                low = middle + 1
            else:
                high = middle
        for block in blocks[low:]:
            if not send_block(port, block):
                raise ValueError("peer rejected active branch block")
        return len(blocks) - low

    @contextmanager
    def listen(self, port=0, *, persist=None):
        with TCPServer((HOST, port), _BlockRequest) as server:
            server.peer = self
            server.persist = persist
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
            thread.start()
            try:
                yield server.server_address[1]
            finally:
                server.shutdown()
                thread.join()
