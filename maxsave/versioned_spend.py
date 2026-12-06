"""Version 2 transaction authorization for a height-gated wallet upgrade."""

from base64 import b64decode, b64encode
from binascii import Error as Base64Error

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from maxsave.core import sha256d
from maxsave.ledger import _apply_authenticated_transaction, _apply_transaction, _encode, spend_message
from maxsave.signing import decode_hex

from maxsave.hashed_address import ED25519, HRP, PUBLIC_KEY_SIZES, decode_address
from maxsave.hashed_spend import SIGNATURE_SIZES, signing_message, verify_spend


VERSION = 2
TX_DOMAIN = b"MAXSAVE-RESEARCH-TX-v2\x00"


def _transaction_message(unsigned, genesis):
    return TX_DOMAIN + genesis + unsigned


def transaction_fields(transaction):
    if (isinstance(transaction, list) and len(transaction) == 2
            and type(transaction[0]) is int and transaction[0] == VERSION):
        return transaction[1]
    return transaction


def transaction_id(transaction, genesis):
    fields = transaction_fields(transaction)
    inputs, outputs, _ = fields
    if fields is not transaction:
        message = _transaction_message(encode_unsigned(inputs, outputs), genesis)
    else:
        message = spend_message(inputs, outputs, genesis)
    return sha256d(message).hex()


def validate_owner(owner):
    if isinstance(owner, str) and owner.startswith(HRP + "1"):
        decode_address(owner)
    else:
        decode_hex(owner, 32)


def _base64_field(value, length):
    if not isinstance(value, str) or len(value) != 4 * ((length + 2) // 3):
        raise ValueError("invalid witness field length")
    try:
        field = b64decode(value, validate=True)
    except (Base64Error, ValueError) as exc:
        raise ValueError("invalid witness field") from exc
    if len(field) != length or b64encode(field).decode("ascii") != value:
        raise ValueError("noncanonical witness field")
    return field


def _verify_input(owner, witness, unsigned, genesis):
    if not owner.startswith(HRP + "1"):
        key = Ed25519PublicKey.from_public_bytes(decode_hex(owner, 32))
        signature = decode_hex(witness, SIGNATURE_SIZES[ED25519])
        try:
            key.verify(signature, signing_message(genesis, ED25519, unsigned))
        except InvalidSignature as exc:
            raise ValueError("invalid legacy owner signature for version 2") from exc
        return

    version, _ = decode_address(owner)
    if not isinstance(witness, list) or len(witness) != 2:
        raise ValueError("expected public key and signature witness")
    public_key = _base64_field(witness[0], PUBLIC_KEY_SIZES[version])
    signature = _base64_field(witness[1], SIGNATURE_SIZES[version])
    verify_spend(owner, public_key, signature, genesis, unsigned)


def apply_versioned_transaction(coins, transaction, height, genesis, activation_height):
    if isinstance(transaction, list) and len(transaction) == 2:
        if activation_height is None or height < activation_height:
            raise ValueError("hashed spends are inactive at this height")
        apply_v2(coins, transaction, height, genesis)
    else:
        _apply_transaction(coins, transaction, height, genesis)


def apply_v2(coins, transaction, height, genesis):
    if (not isinstance(transaction, list) or len(transaction) != 2
            or type(transaction[0]) is not int or transaction[0] != VERSION):
        raise ValueError("expected a version 2 transaction")
    _apply_authenticated_transaction(
        coins, transaction[1], height, genesis,
        validate_owner=validate_owner, transaction_message=_transaction_message,
        verify_input=_verify_input,
    )


def encode_unsigned(inputs, outputs):
    return _encode([inputs, outputs])
