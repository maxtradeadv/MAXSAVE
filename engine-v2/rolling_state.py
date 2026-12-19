"""Bounded linear validator for historical audits and authenticated snapshots.

Only the tip retains a spendable ledger. Never use this object as a fork index.
"""
from collections import deque
from dataclasses import replace
from hashlib import sha256
import hmac
import json
import zlib

from chainstate_snapshot import ledger_bytes, parse_verified_ledger, MAX_SNAPSHOT_BYTES
from pow_chain_candidate import ConsensusChain, Entry
from pow_header_candidate import KEY_DELAY, KEY_EPOCH, ResearchHeader

INTERVAL = 60
CONTEXT = KEY_EPOCH + KEY_DELAY + 1
LIMIT = MAX_SNAPSHOT_BYTES + 512 * 1024
DOMAIN = b"MAXSAVE/rolling-state/v1\x00"


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def unpack(data):
    if not isinstance(data, bytes) or not 0 < len(data) <= LIMIT:
        raise ValueError("invalid compressed size")
    decoder = zlib.decompressobj()
    raw = decoder.decompress(data, LIMIT + 1)
    if len(raw) > LIMIT or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise ValueError("invalid state stream")
    return raw


def block_id(value):
    if not isinstance(value, str) or len(value) != 64 or bytes.fromhex(value).hex() != value:
        raise ValueError("invalid block id")
    return bytes.fromhex(value)


def encode(chain, tip):
    """Canonical state commitment independent of relay ordering and compression."""
    end = chain.entries[tip]
    if not end.height:
        raise ValueError("empty ledger")
    metadata = getattr(chain.entries, "metadata", chain.entries.__getitem__)
    rows = []
    current = end
    for _ in range(min(CONTEXT, end.height)):
        rows.append([current.block_id.hex(), current.timestamp])
        parent = current.parent
        if len(rows) < min(CONTEXT, end.height):
            current = metadata(parent)
    return canonical(dict(schema=1, genesis=chain.anchor_id.hex(), height=end.height,
                          target=str(end.target), work=str(end.cumulative_work),
                          context=rows[::-1], parent=parent.hex(),
                          ledger=json.loads(ledger_bytes(end))))


class LinearAudit(ConsensusChain):
    def __init__(self, backend):
        from online_node import GENESIS, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT
        super().__init__(GENESIS, GENESIS_TIME, INITIAL_TARGET, backend, pow_limit=POW_LIMIT)
        self.window = deque()

    @property
    def head(self):
        return self.entries[self.tip]

    def accept(self, raw, payload, *, local_time):
        header = ResearchHeader.decode(raw)
        if header.parent != self.tip or header.block_id in self.entries:
            raise ValueError("audit requires consecutive active blocks")
        prev = self.head
        result = super().accept(raw, payload, local_time=local_time)
        if prev.height:
            self.entries[prev.block_id] = replace(prev, state=None)
        self.window.append(result.block_id)
        if len(self.window) > CONTEXT:
            del self.entries[self.window.popleft()]
        return result

    @classmethod
    def from_verified(cls, raw, backend):
        """Only call after local authentication of previously validated data."""
        if len(raw) > LIMIT:
            raise ValueError("oversize checkpoint")
        chain = cls(backend)
        data = json.loads(raw)
        h = data["height"]
        if type(h) is not int or not 0 < h < 2**53 or data["genesis"] != chain.anchor_id.hex():
            raise ValueError("invalid checkpoint network or height")
        rows = data["context"]
        if not isinstance(rows, list) or len(rows) != min(h, CONTEXT):
            raise ValueError("missing consensus history")
        parent = block_id(data["parent"])
        if (h <= CONTEXT) != (parent == chain.anchor_id):
            raise ValueError("wrong checkpoint parent")
        timestamp = chain.head.timestamp
        target, work = int(data["target"]), int(data["work"])
        if not 1 <= target <= chain.pow_limit or not h <= work <= h * 2**256:
            raise ValueError("invalid work")
        for height, (ident, stamp) in enumerate(rows, h-len(rows)+1):
            key = block_id(ident)
            if key in chain.entries or type(stamp) is not int or not timestamp < stamp < 2**53:
                raise ValueError("invalid history")
            # Historical stubs are only used for branch seed IDs and timestamps.
            chain.entries[key] = Entry(key, parent, height, stamp, 0, 0)
            chain.window.append(key)
            parent, timestamp = key, stamp
        chain.tip = parent
        state = parse_verified_ledger(canonical(data["ledger"]), chain.anchor_id, h)
        chain.entries[parent] = replace(chain.head, state=state, target=target, cumulative_work=work)
        if encode(chain, parent) != raw:
            raise ValueError("noncanonical checkpoint")
        return chain


def seal(chain, secret, rules):
    compressed = zlib.compress(encode(chain, chain.tip), 3)
    return hmac.digest(secret, DOMAIN + rules + compressed, "sha256") + compressed


def resume(blob, secret, rules, backend):
    if not 32 < len(blob) <= LIMIT + 32 or not hmac.compare_digest(
            blob[:32], hmac.digest(secret, DOMAIN + rules + blob[32:], "sha256")):
        raise ValueError("untrusted audit progress")
    return LinearAudit.from_verified(unpack(blob[32:]), backend)
