"""Untrusted relay package validation against a locally verified tip.

Relay acceptance is not confirmation. No consensus rules are changed.
"""
import json
from hashlib import sha256
from .ledger import _apply_transaction, encode_payload

MAX_PACKAGE_BYTES = 65536
MAX_PACKAGES = 64
MAX_TRANSACTIONS = 256

def package_bytes(package):
    if not isinstance(package, list) or not 1 <= len(package) <= MAX_TRANSACTIONS:
        raise ValueError("invalid package size")
    raw = json.dumps(package, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
    if len(raw) > MAX_PACKAGE_BYTES:
        raise ValueError("package too large")
    return raw

def package_id(package):
    return sha256(package_bytes(package)).hexdigest()

def validated_packages(parent, candidates, genesis, miner, *, apply_transaction=_apply_transaction):
    """Select whole packages, rejecting conflicts and invalid signatures."""
    coins = dict(parent.state.coins) if parent.state else {}
    selected = []
    seen = set()
    for index, package in enumerate(candidates):
        if index >= MAX_PACKAGES:
            break
        try:
            ident = package_id(package)
            if ident in seen:
                continue
            trial = dict(coins)
            for tx in package:
                apply_transaction(trial, tx, parent.height + 1, genesis)
            if len(encode_payload(miner, 0, selected + package)) > MAX_PACKAGE_BYTES:
                continue
        except (ValueError, TypeError, IndexError, OverflowError, RecursionError):
            continue
        seen.add(ident)
        coins = trial
        selected.extend(package)
    return selected

def broadcast(api, package, genesis):
    """Publish signed bytes only; never release reservations on relay failure."""
    import base64
    raw = package_bytes(package)
    result = api("mempool", {"genesis": genesis.hex(), "emission_version": 4,
                            "data": base64.b64encode(raw).decode("ascii")})
    if result.get("cached") is not True or result.get("id") != sha256(raw).hexdigest():
        raise ValueError("invalid mempool acknowledgement")
    return result["id"]

def fetch_packages(api, genesis):
    """Bound network reads and verify relay identities before ledger validation."""
    import base64
    import binascii
    cursor = 0
    packages = []
    for _ in range(8):
        response = api("mempool?after=" + str(cursor))
        if response.get("genesis") != genesis.hex():
            raise ValueError("wrong mempool genesis")
        rows = response.get("packages")
        if not isinstance(rows, list) or len(rows) > 8:
            raise ValueError("invalid mempool page")
        if not rows:
            break
        for row in rows:
            if not isinstance(row, dict) or type(row.get("seq")) is not int or row["seq"] <= cursor:
                raise ValueError("invalid mempool cursor")
            cursor = row["seq"]
            try:
                encoded = row["data"]
                if not isinstance(encoded, str) or len(encoded) > 87384:
                    continue
                raw = base64.b64decode(encoded, validate=True)
                if len(raw) > MAX_PACKAGE_BYTES or sha256(raw).hexdigest() != row.get("id"):
                    continue
                package = json.loads(raw)
                package_bytes(package)
                packages.append(package)
            except (KeyError, ValueError, TypeError, binascii.Error, RecursionError):
                continue
    return packages
