"""Create and recover a password-protected ML-DSA-65 wallet for staging."""

import argparse
from getpass import getpass
from pathlib import Path
import sys

from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maxsave.local import _write_private
from maxsave.wallet_file import _decrypt_seed, _encrypt_seed

from maxsave.hashed_address import ML_DSA_65, encode_address


PREFIX = b"MAXSAVE ML-DSA-65 STAGING WALLET\x00\x01"
WALLET_FILENAME = "wallet-security-staging.key"


def create_wallet(directory, password):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = MLDSA65PrivateKey.generate()
    encrypted = _encrypt_seed(PREFIX, key.private_bytes_raw(), password)
    _write_private(directory / WALLET_FILENAME, encrypted)
    return key


def open_wallet(directory, password):
    encrypted = (directory / WALLET_FILENAME).read_bytes()
    return MLDSA65PrivateKey.from_seed_bytes(_decrypt_seed(PREFIX, encrypted, password))


def address_for(key):
    return encode_address(ML_DSA_65, key.public_key().public_bytes_raw())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "open"))
    parser.add_argument("--data-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.action == "create":
            password = getpass("Kata sandi wallet staging: ")
            if password != getpass("Ulangi kata sandi: "):
                raise ValueError("kedua kata sandi berbeda")
            key = create_wallet(args.data_dir, password.encode("utf-8"))
        else:
            key = open_wallet(args.data_dir, getpass("Kata sandi wallet staging: ").encode("utf-8"))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Wallet staging: {exc}\n")
    print(address_for(key))


if __name__ == "__main__":
    main()
