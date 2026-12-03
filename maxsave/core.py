"""In-memory block validation for the MAXSAVE local prototype."""
from copy import copy
from dataclasses import dataclass
import hashlib
import struct


DOMAIN = b"MSVLOCAL"
FORMAT = struct.Struct(">8s32s32s32sQ")
MAX_TARGET = (1 << 256) - 1
LOCAL_TARGET = (1 << 252) - 1
MAX_PAYLOAD = 64 * 1024
ZERO_ID = bytes(32)


def sha256d(data):
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


@dataclass(frozen=True)
class Header:
    parent: bytes
    payload_hash: bytes
    target: int
    nonce: int

    def encode(self):
        for value in (self.parent, self.payload_hash):
            if type(value) is not bytes or len(value) != 32:
                raise ValueError("header hashes must be 32 bytes")
        if type(self.target) is not int or not 1 <= self.target <= MAX_TARGET:
            raise ValueError("invalid target")
        if type(self.nonce) is not int or not 0 <= self.nonce < 1 << 64:
            raise ValueError("invalid nonce")
        return FORMAT.pack(DOMAIN, self.parent, self.payload_hash,
                           self.target.to_bytes(32, "big"), self.nonce)

    @classmethod
    def decode(cls, data):
        if len(data) != FORMAT.size:
            raise ValueError("invalid header size")
        domain, parent, payload_hash, target, nonce = FORMAT.unpack(data)
        if domain != DOMAIN:
            raise ValueError("invalid header domain")
        header = cls(parent, payload_hash, int.from_bytes(target, "big"), nonce)
        header.encode()
        return header

    @property
    def block_id(self):
        return sha256d(self.encode())


@dataclass(frozen=True)
class Block:
    header: Header
    payload: bytes

    def encode(self):
        if type(self.payload) is not bytes or len(self.payload) > MAX_PAYLOAD:
            raise ValueError("invalid block payload")
        return self.header.encode() + self.payload

    @classmethod
    def decode(cls, data):
        if type(data) is not bytes or not FORMAT.size <= len(data) <= FORMAT.size + MAX_PAYLOAD:
            raise ValueError("invalid block encoding")
        return cls(Header.decode(data[:FORMAT.size]), data[FORMAT.size:])


GENESIS = Block(Header(ZERO_ID, sha256d(b""), MAX_TARGET, 0), b"")


@dataclass(frozen=True)
class Entry:
    block: Block
    height: int
    total_work: int
    state: object = None


def fixed_target(parent):
    return LOCAL_TARGET


class Chain:
    """Track validated bodies and retain the current tip on equal work."""

    def __init__(self, target_for_parent=fixed_target, *, genesis=GENESIS):
        self.genesis_id = genesis.header.block_id
        genesis_id = self.genesis_id
        self._entries = {genesis_id: Entry(genesis, 0, 0)}
        self._tip_id = genesis_id
        self._target_for_parent = target_for_parent

    def copy(self):
        # Entries and ledger states are immutable after validation.
        branch = copy(self)
        branch._entries = self._entries.copy()
        return branch

    @property
    def tip_id(self):
        return self._tip_id

    @property
    def tip(self):
        return self._entries[self._tip_id]

    def knows(self, block_id):
        return block_id in self._entries

    def accepted_blocks(self):
        return tuple(entry.block for entry in self._entries.values() if entry.height)

    def active_entries(self):
        entries = [self.tip]
        while entries[-1].height:
            entries.append(self._entries[entries[-1].block.header.parent])
        return tuple(reversed(entries))

    def active_blocks(self):
        return tuple(entry.block for entry in self.active_entries()[1:])

    def _next_state(self, parent, block, block_id):
        return None

    def add(self, block, *, persist=None):
        header = block.header
        if type(block.payload) is not bytes or len(block.payload) > MAX_PAYLOAD:
            raise ValueError("invalid block payload")
        block_id = header.block_id
        if header.payload_hash != sha256d(block.payload):
            raise ValueError("payload commitment mismatch")
        if block_id in self._entries:
            return block_id
        parent = self._entries.get(header.parent)
        if parent is None:
            raise ValueError("unknown parent")
        if header.target != self._target_for_parent(parent):
            raise ValueError("unexpected target")
        if int.from_bytes(block_id, "big") > header.target:
            raise ValueError("insufficient proof of work")
        work = (1 << 256) // (header.target + 1)
        state = self._next_state(parent, block, block_id)
        entry = Entry(block, parent.height + 1, parent.total_work + work, state)
        if persist is not None:
            persist(block)
        self._entries[block_id] = entry
        if entry.total_work > self.tip.total_work:
            self._tip_id = block_id
        return block_id
