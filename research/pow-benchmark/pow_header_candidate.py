"""Versioned PoW header and branch-bound key experiment, not active consensus.

The historical Discovery header and network identity are not changed.
Native hashing is provided by an explicit callable; there is no SHA fallback.
"""
from dataclasses import dataclass
from hashlib import sha256
import struct

DOMAIN = b"MSVPOW02"
FORMAT = struct.Struct(">8s32s32s32sQQ")
MAX_TARGET = (1 << 256) - 1
KEY_EPOCH = 2048
KEY_DELAY = 64


def _hash32(value):
    if type(value) is not bytes or len(value) != 32:
        raise ValueError("expected 32-byte hash")
    return value


def _uint64(value):
    if type(value) is not int or not 0 <= value < (1 << 64):
        raise ValueError("invalid uint64")
    return value


@dataclass(frozen=True)
class ResearchHeader:
    parent: bytes
    payload_hash: bytes
    target: int
    timestamp: int
    nonce: int

    def encode(self):
        if type(self.target) is not int or not 1 <= self.target <= MAX_TARGET:
            raise ValueError("invalid target")
        return FORMAT.pack(DOMAIN, _hash32(self.parent),
                           _hash32(self.payload_hash),
                           self.target.to_bytes(32, "big"),
                           _uint64(self.timestamp), _uint64(self.nonce))

    @classmethod
    def decode(cls, raw):
        if type(raw) is not bytes or len(raw) != FORMAT.size:
            raise ValueError("invalid header length")
        domain, parent, payload, target, timestamp, nonce = FORMAT.unpack(raw)
        if domain != DOMAIN:
            raise ValueError("invalid header version")
        header = cls(parent, payload, int.from_bytes(target, "big"), timestamp, nonce)
        header.encode()
        return header

    @property
    def block_id(self):
        # Identity only, NOT proof of work.
        return sha256(sha256(self.encode()).digest()).digest()


def key_anchor(height):
    """Select a past branch height; height is the candidate's height."""
    if type(height) is not int or height < 1:
        raise ValueError("invalid height")
    return max(0, ((height - 1) // KEY_EPOCH) * KEY_EPOCH - KEY_DELAY)


def epoch_key(genesis_id, height, ancestor_id):
    """Caller resolves ancestor_id(height) on the candidate parent's branch."""
    anchor = key_anchor(height)
    genesis = _hash32(genesis_id)
    ancestor = _hash32(ancestor_id(anchor))
    if anchor == 0 and ancestor != genesis:
        raise ValueError("wrong genesis ancestor")
    return sha256(b"MSV-RANDOMX-KEY-v2\x00" + genesis +
                  _uint64(anchor).to_bytes(8, "big") + ancestor).digest()


def verify_proof(header, expected_target, key, randomx_hash):
    """Fail closed on missing native backend, wrong target or malformed output.

    The caller must validate the parent, payload commitment and timestamp and
    derive expected_target and key from validated history, not peer claims.
    No assertion is made here that the callable itself implements RandomX.
    """
    raw = header.encode()
    if type(expected_target) is not int or header.target != expected_target:
        raise ValueError("unexpected target")
    _hash32(key)
    if not callable(randomx_hash):
        raise RuntimeError("RandomX backend required")
    digest = _hash32(randomx_hash(key, raw))
    if int.from_bytes(digest, "big") > expected_target:
        raise ValueError("insufficient proof of work")
    return (1 << 256) // (expected_target + 1)
