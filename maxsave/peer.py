"""Local TCP block exchange for the signed local ledger."""
from contextlib import contextmanager
from functools import partial
from ipaddress import IPv4Address, IPv4Network
import os
import socket
from socketserver import BaseRequestHandler, TCPServer
import struct
from threading import Lock, Thread
from time import monotonic

from .core import Block, FORMAT, GENESIS, MAX_PAYLOAD
from .ledger import LedgerChain


HOST = "127.0.0.1"
TIMEOUT = 2
FRAME_TIMEOUT = 2
BLOCK_MARKER = b"MSVBLOCK\x01"
TRANSACTION_MARKER = b"MSVTXN00\x01"
QUERY_MARKER = b"MSVKNOWN\x01"
MAGIC = BLOCK_MARKER + GENESIS.header.block_id
QUERY = QUERY_MARKER + GENESIS.header.block_id
LENGTH = struct.Struct(">I")
ACCEPTED = b"\x01"
REJECTED = b"\x00"


VPN_RANGE = IPv4Network("100.64.0.0/10")
LAN_RANGES = tuple(IPv4Network(network) for network in
                   ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def local_host(value, *, vpn=False):
    """Accept local IPv4, with shared VPN address space available by opt-in."""
    try:
        address = IPv4Address(value)
    except ValueError as exc:
        raise ValueError("Gunakan alamat IPv4 lokal, misalnya 192.168.1.42.") from exc
    if not (address.is_loopback or any(address in network for network in LAN_RANGES)
            or (vpn and address in VPN_RANGE)):
        raise ValueError("Alamat harus berupa IPv4 privat yang didukung mode ini.")
    return str(address)


def _receive(sock, size, *, deadline=None):
    data = bytearray()
    while len(data) < size:
        if deadline is not None:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError("block frame deadline exceeded")
            sock.settimeout(remaining)
        part = sock.recv(size - len(data))
        if not part:
            raise ValueError("truncated block frame")
        data.extend(part)
    return bytes(data)


class _BlockServer(TCPServer):
    allow_reuse_address = os.name == "posix"

    def verify_request(self, request, client_address):
        return self.allowed_source is None or client_address[0] in self.allowed_source


class _BlockRequest(BaseRequestHandler):
    def handle(self):
        read = partial(_receive, self.request, deadline=monotonic() + FRAME_TIMEOUT)
        result = REJECTED
        try:
            marker = read(len(MAGIC))
            if marker == QUERY_MARKER + self.server.peer.genesis_id:
                if self.server.peer.knows(read(32)):
                    result = ACCEPTED
            elif marker == BLOCK_MARKER + self.server.peer.genesis_id:
                size, = LENGTH.unpack(read(LENGTH.size))
                if not FORMAT.size <= size <= FORMAT.size + MAX_PAYLOAD:
                    raise ValueError("invalid frame length")
                block = Block.decode(read(size))
                self.server.peer.add(block, persist=self.server.persist)
                result = ACCEPTED
            elif (marker == TRANSACTION_MARKER + self.server.peer.genesis_id
                  and self.server.receive_transaction is not None):
                size, = LENGTH.unpack(read(LENGTH.size))
                if not 1 <= size <= MAX_PAYLOAD:
                    raise ValueError("invalid transaction frame length")
                self.server.receive_transaction(read(size))
                result = ACCEPTED
        except (ValueError, OSError, RecursionError):
            pass
        try:
            self.request.settimeout(TIMEOUT)
            self.request.sendall(result)
        except OSError:
            pass


def send_block(port, block, *, host=HOST, genesis_id=GENESIS.header.block_id, vpn=False, source=None):
    """Return whether a local peer validated the block."""
    payload = block.encode()
    return _request(port, BLOCK_MARKER + genesis_id + LENGTH.pack(len(payload)) + payload, host, vpn, source)


def _request(port, message, host, vpn, source=None):
    source_address = (local_host(source, vpn=vpn), 0) if source is not None else None
    with socket.create_connection((local_host(host, vpn=vpn), port), timeout=TIMEOUT,
                                  source_address=source_address) as sock:
        sock.sendall(message)
        response = _receive(sock, 1)
    if response == ACCEPTED:
        return True
    if response == REJECTED:
        return False
    raise ValueError("invalid block response")


class StaleMiningJob(ValueError):
    """The active tip changed before the mined block could be submitted."""


class LocalPeer:
    def __init__(self, *, genesis=GENESIS):
        self._ledger = LedgerChain(genesis=genesis)
        self.genesis_id = self._ledger.genesis_id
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
                raise StaleMiningJob("mining job became stale")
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

    def send_active_branch(self, port, *, host=HOST, stopped=lambda: False, vpn=False, source=None):
        """Offer this peer's active branch in parent-first order."""
        blocks = self.active_blocks()
        # Known blocks imply known ancestors. Older listeners reject QUERY.
        low, high = 0, len(blocks)
        while low < high:
            if stopped():
                return 0
            middle = (low + high) // 2
            if _request(port, QUERY_MARKER + self.genesis_id + blocks[middle].header.block_id, host, vpn, source):
                low = middle + 1
            else:
                high = middle
        for sent, block in enumerate(blocks[low:]):
            if stopped():
                return sent
            if not send_block(port, block, host=host, genesis_id=self.genesis_id, vpn=vpn, source=source):
                raise ValueError("peer rejected active branch block")
        return len(blocks) - low

    def send_transaction(self, data, port, *, host=HOST, source=None):
        return _request(port, TRANSACTION_MARKER + self.genesis_id + LENGTH.pack(len(data)) + data,
                        host, False, source)

    @contextmanager
    def listen(self, port=0, *, persist=None, host=HOST, vpn=False, allowed_source=None, receive_transaction=None):
        if vpn and allowed_source is None:
            raise ValueError("Penerima VPN wajib menentukan alamat pengirim.")
        bind = local_host(host, vpn=vpn)
        sources = None
        if allowed_source is not None:
            addresses = [allowed_source] if isinstance(allowed_source, str) else allowed_source
            sources = {local_host(address, vpn=vpn) for address in addresses}
        with _BlockServer((bind, port), _BlockRequest) as server:
            server.allowed_source = sources
            server.receive_transaction = receive_transaction
            server.peer = self
            server.persist = persist
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
            thread.start()
            try:
                yield server.server_address[1]
            finally:
                server.shutdown()
                thread.join()
