"""Research-only permissionless signed telemetry; no wallet keys or consensus authority."""
import json
import os
import re
import time
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

DOMAIN = b"MAXSAVE/public-telemetry/v1\x00"
GENESIS = "c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389"
HEX = re.compile(r"[0-9a-f]{64}")
FIELDS = {"schema", "genesis", "identity", "timestamp", "rate_milli_hs", "source", "ledger_authority"}

def identity(path):
    """Create a dedicated local identity without registration; never read wallet keys."""
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        if path.is_symlink() or not path.is_file():
            raise ValueError("Invalid identity file")
        with path.open("rb") as stream:
            raw = stream.read(33)
        return Ed25519PrivateKey.from_private_bytes(raw)
    key = Ed25519PrivateKey.generate()
    with os.fdopen(fd, "wb") as stream:
        stream.write(key.private_bytes_raw())
    return key

def canonical(report):
    return DOMAIN + json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")

def sign(key, rate_milli_hs, timestamp=None):
    report = dict(schema=1, genesis=GENESIS, identity=key.public_key().public_bytes_raw().hex(),
                  timestamp=int(time.time()) if timestamp is None else timestamp,
                  rate_milli_hs=rate_milli_hs, source="miner-reported", ledger_authority=False)
    return dict(report=report, signature=key.sign(canonical(report)).hex())

def verify(envelope, now):
    if not isinstance(envelope, dict) or set(envelope) != {"report", "signature"}:
        return False
    r, sig = envelope["report"], envelope["signature"]
    if not isinstance(r, dict) or set(r) != FIELDS or not isinstance(sig,str) or not re.fullmatch(r"[0-9a-f]{128}",sig):
        return False
    if (type(r["schema"]) is not int or r["schema"] != 1 or r["genesis"] != GENESIS or
        not isinstance(r["identity"],str) or not HEX.fullmatch(r["identity"]) or
        type(r["timestamp"]) is not int or abs(now-r["timestamp"]) > 300 or
        type(r["rate_milli_hs"]) is not int or not 0 <= r["rate_milli_hs"] <= 10**15 or
        r["source"] != "miner-reported" or r["ledger_authority"] is not False):
        return False
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(r["identity"])).verify(bytes.fromhex(sig),canonical(r))
        return True
    except (InvalidSignature,ValueError):
        return False

class ResearchStore:
    """Bounded local prototype, not Sybil resistant, not a public HTTP endpoint."""
    def __init__(self, capacity=1024):
        if type(capacity) is not int or not 1 <= capacity <= 65536:
            raise ValueError("capacity")
        self.capacity = capacity
        self.rows = {}
    def ingest(self, raw, now):
        if not isinstance(raw,bytes) or len(raw)>2048:
            return False
        try:
            envelope=json.loads(raw)
        except (ValueError,RecursionError):
            return False
        if not verify(envelope,now):
            return False
        r=envelope["report"]
        self.rows={k:v for k,v in self.rows.items() if now-v["timestamp"]<900}
        old=self.rows.get(r["identity"])
        if old and r["timestamp"]-old["timestamp"]<60:
            return False
        if old is None and len(self.rows)>=self.capacity:
            return False
        self.rows[r["identity"]]=r.copy()
        return True
