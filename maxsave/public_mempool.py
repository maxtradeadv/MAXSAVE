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

def validated_packages(parent, candidates, genesis, miner):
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
                _apply_transaction(trial, tx, parent.height + 1, genesis)
            if len(encode_payload(miner, 0, selected + package)) > MAX_PACKAGE_BYTES:
                continue
        except (ValueError, TypeError, IndexError, OverflowError, RecursionError):
            continue
        seen.add(ident)
        coins = trial
        selected.extend(package)
    return selected
