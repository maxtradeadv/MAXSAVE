"""Ed25519 authorization for the signed local ledger profile."""
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .core import GENESIS


DOMAIN = b"MSVLOCAL-SIGNED-SPEND-v1\x00"
LOCAL_GENESIS_ID = GENESIS.header.block_id


def decode_hex(value, size):
    if not isinstance(value, str) or len(value) != size * 2:
        raise ValueError("invalid hex field length")
    try:
        decoded = bytes.fromhex(value)
    except ValueError as exc:
        raise ValueError("invalid hex field") from exc
    if decoded.hex() != value:
        raise ValueError("hex field must be canonical lowercase")
    return decoded


def signing_message(encoded_spend, genesis_id=LOCAL_GENESIS_ID):
    return DOMAIN + genesis_id + encoded_spend


def verify_spend(owner, signature, encoded_spend, genesis_id=LOCAL_GENESIS_ID):
    public_key = Ed25519PublicKey.from_public_bytes(decode_hex(owner, 32))
    signature_bytes = decode_hex(signature, 64)
    try:
        public_key.verify(signature_bytes, signing_message(encoded_spend, genesis_id))
    except InvalidSignature as exc:
        raise ValueError("invalid spend signature") from exc
