"""Measure example transaction layouts against the current relay's payload budget."""

from base64 import b64encode
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

from maxsave.hashed_address import ML_DSA_65, encode_address
from maxsave.hashed_spend import signing_message

PAYLOAD_BUDGET = 65_536


def encode(value):
    return json.dumps(value, separators=(",", ":")).encode("ascii")


def main():
    key = MLDSA65PrivateKey.generate()
    public_key = key.public_key().public_bytes_raw()
    owner = encode_address(ML_DSA_65, public_key)
    recipient_key = MLDSA65PrivateKey.generate().public_key().public_bytes_raw()
    recipient = encode_address(ML_DSA_65, recipient_key)
    outputs = [[recipient, 1_000_000], [owner, 999_000_000]]
    # Each example spends one output and creates a payment and change.
    for label, encode_bytes in (("hex", bytes.hex), ("base64", lambda value: b64encode(value).decode("ascii"))):
        transactions = []
        while True:
            number = len(transactions)
            coin = f"{number:064x}:0"
            spend = encode([coin, outputs])
            signature = key.sign(signing_message(bytes(32), ML_DSA_65, spend))
            transaction = [coin, outputs, [encode_bytes(public_key), encode_bytes(signature)]]
            candidate = encode([owner, 0, transactions + [transaction]])
            if number == 0:
                print(f"{label}: {len(encode(transaction))} bytes per example transaction")
            if len(candidate) > PAYLOAD_BUDGET:
                print(f"{label}: {number} whole example transactions per payload")
                break
            transactions.append(transaction)


if __name__ == "__main__":
    main()
