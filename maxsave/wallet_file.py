"""Versioned encryption for the local Ed25519 wallet file."""

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id


_MAGIC = b"MAXSAVE WALLET\x00"
_V1 = _MAGIC + b"\x01"
_SALT_SIZE = 16
_NONCE_SIZE = 12
_SEED_SIZE = 32
_TAG_SIZE = 16


def _derive_v1(password, salt):
    # RFC 9106's memory-constrained profile. Version 1 fixes the cost;
    # bytes from a wallet file never determine the resource requirements.
    return Argon2id(
        salt=salt, length=32, iterations=3, lanes=4, memory_cost=64 * 1024,
    ).derive(password)


def encrypt_key(key, password):
    if not password:
        raise ValueError("wallet password must not be empty")
    salt = os.urandom(_SALT_SIZE)
    nonce = os.urandom(_NONCE_SIZE)
    header = _V1 + salt + nonce
    seed = key.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    return header + AESGCM(_derive_v1(password, salt)).encrypt(nonce, seed, header)


def decrypt_key(data, password):
    if data.startswith(_MAGIC):
        if not data.startswith(_V1):
            raise ValueError("unsupported MAXSAVE wallet file version")
        salt_end = len(_V1) + _SALT_SIZE
        header_end = salt_end + _NONCE_SIZE
        if len(data) != header_end + _SEED_SIZE + _TAG_SIZE:
            raise ValueError("invalid MAXSAVE wallet file length")
        salt = data[len(_V1):salt_end]
        nonce = data[salt_end:header_end]
        try:
            seed = AESGCM(_derive_v1(password, salt)).decrypt(
                nonce, data[header_end:], data[:header_end],
            )
        except InvalidTag as exc:
            raise ValueError("invalid wallet password or damaged wallet file") from exc
        return Ed25519PrivateKey.from_private_bytes(seed)

    key = serialization.load_pem_private_key(data, password)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("expected an Ed25519 wallet")
    return key
