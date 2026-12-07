"""Prepare a local ML-DSA-65 wallet before the address protocol activates."""

from base64 import b64encode
from getpass import getpass

from cryptography.exceptions import UnsupportedAlgorithm

from .hashed_address import ML_DSA_65, decode_address, encode_address
from .hashed_spend import signing_message
from .local import _change_wallet_password, _write_private
from .versioned_spend import VERSION, encode_unsigned, validate_owner
from .wallet import Wallet, balance_for
from .wallet_file import _decrypt_seed, _encrypt_seed


WALLET_FILENAME = "wallet-mldsa65.key"
# The wallet format and key type are authenticated along with the salt and nonce.
PREFIX = b"MAXSAVE WALLET\x00\x02" + bytes([ML_DSA_65])


def _key_type():
    try:
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey
    except ImportError as exc:
        raise ValueError("ML-DSA-65 memerlukan paket cryptography yang mendukungnya.") from exc
    return MLDSA65PrivateKey


def create_wallet(directory, password):
    try:
        key = _key_type().generate()
    except UnsupportedAlgorithm as exc:
        raise ValueError("Backend cryptography ini belum mendukung ML-DSA-65.") from exc
    encrypted = _encrypt_key(key, password)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    _write_private(directory / WALLET_FILENAME, encrypted)
    return key


def _encrypt_key(key, password):
    return _encrypt_seed(PREFIX, key.private_bytes_raw(), password)


def _decrypt_key(data, password):
    seed = _decrypt_seed(PREFIX, data, password)
    try:
        return _key_type().from_seed_bytes(seed)
    except UnsupportedAlgorithm as exc:
        raise ValueError("Backend cryptography ini belum mendukung ML-DSA-65.") from exc


def open_wallet(directory, password):
    return _decrypt_key((directory / WALLET_FILENAME).read_bytes(), password)


def change_wallet_password(directory, current, replacement):
    return _change_wallet_password(directory / WALLET_FILENAME, current, replacement,
                                   _decrypt_key, _encrypt_key, SpendWallet)


def validate_address(address):
    if decode_address(address)[0] != ML_DSA_65:
        raise ValueError("expected an ML-DSA-65 address")


def address_for(key):
    return encode_address(ML_DSA_65, key.public_key().public_bytes_raw())


class SpendWallet(Wallet):
    # Repeated public keys and signatures keep the witness format simple.
    # Eight witnesses leave room for the normal outputs under the block cap.
    MAX_INPUTS = 8

    def __init__(self, key):
        self._private_key = key
        self.address = address_for(key)

    def balance(self, tip):
        return balance_for(self.address, tip, validate_address=validate_owner)

    def transfer(self, tip, recipient, atoms, *, genesis_id, reward_cutoff=None):
        validate_owner(recipient)
        inputs, outputs = self._payment(tip, recipient, atoms, reward_cutoff, self.MAX_INPUTS)
        unsigned = encode_unsigned(inputs, outputs)
        signature = self._private_key.sign(signing_message(genesis_id, ML_DSA_65, unsigned))
        public = self._private_key.public_key().public_bytes_raw()
        witness = [b64encode(value).decode("ascii") for value in (public, signature)]
        witnesses = [witness] * len(inputs) if isinstance(inputs, list) else witness
        return [VERSION, [inputs, outputs, witnesses]]

    transfer_versioned = transfer


def prepare_wallet(directory, action):
    if action == "create" and (directory / WALLET_FILENAME).exists():
        raise ValueError(f"{WALLET_FILENAME} sudah ada. Gunakan opsi open untuk membukanya.")
    password = getpass("Kata sandi wallet ML-DSA-65: ")
    if action == "create":
        if password != getpass("Ulangi kata sandi: "):
            raise ValueError("Kedua kata sandi berbeda.")
        key = create_wallet(directory, password.encode("utf-8"))
    else:
        key = open_wallet(directory, password.encode("utf-8"))
    return {"address": address_for(key), "wallet_file": WALLET_FILENAME, "online_receive_enabled": False}
