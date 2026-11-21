"""MAXSAVE local mining and encrypted test wallet commands."""
import argparse
from getpass import getpass
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .block_store import BlockStore
from .miner import mine_on_tip
from .signing import decode_hex
from .wallet import Wallet, balance_for


def create_wallet(path, password):
    if not password:
        raise ValueError("wallet password must not be empty")
    key = Ed25519PrivateKey.generate()
    data = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.BestAvailableEncryption(password))
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            # Publish without replacing an existing wallet, even across concurrent creates.
            os.link(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    return Wallet(key)


def open_wallet(path, password):
    key = serialization.load_pem_private_key(path.read_bytes(), password)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("expected an Ed25519 wallet")
    return Wallet(key)


def _address_metadata(wallet_path, address):
    return {"address": address, "wallet_sha256": sha256(wallet_path.read_bytes()).hexdigest()}


def _save_address(wallet_path, address):
    metadata = _address_metadata(wallet_path, address)
    with NamedTemporaryFile(dir=wallet_path.parent, mode="w", encoding="utf-8",
                            delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(metadata, stream)
            stream.close()
            temporary.replace(wallet_path.with_name("wallet-public.json"))
        finally:
            temporary.unlink(missing_ok=True)


def _default_address(wallet_path):
    if not wallet_path.is_file():
        raise ValueError("buat wallet dahulu dengan wallet-create")
    try:
        metadata = json.loads(wallet_path.with_name("wallet-public.json").read_text(encoding="utf-8"))
        address = metadata["address"]
        decode_hex(address, 32)
        if metadata == _address_metadata(wallet_path, address):
            return address
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        pass
    raise ValueError("jalankan wallet-open sekali untuk memperbarui alamat otomatis")


def mine_saved(peer, store, address, *, transactions=()):
    block = mine_on_tip(peer, address, tier=1, transactions=transactions, persist=store.append)
    if block is None:
        raise ValueError("local nonce window exhausted; previous blocks remain saved")
    return {"height": peer.tip.height, "block": block.header.block_id.hex(),
            "nonce": block.header.nonce, "network": "local-test"}


def account_summary(address, tip):
    funds = balance_for(address, tip)
    return {"height": tip.height, "address": address,
            "spendable_next_block_atoms": funds.spendable_next_block,
            "immature_atoms": funds.immature, "network": "local-test"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path.home() / ".maxsave-local")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("wallet-create")
    commands.add_parser("wallet-open")
    mine = commands.add_parser("mine")
    mine.add_argument("address", nargs="?")
    mine.add_argument("--blocks", type=int, default=1)
    balance = commands.add_parser("balance")
    balance.add_argument("address", nargs="?")
    send = commands.add_parser("send")
    send.add_argument("recipient")
    send.add_argument("atoms", type=int)
    args = parser.parse_args(argv)

    try:
        wallet_path = args.data_dir / "wallet.pem"
        if args.command == "wallet-create":
            args.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            if wallet_path.exists():
                raise ValueError("wallet already exists")
            password = getpass("Kata sandi wallet: ")
            if password != getpass("Ulangi kata sandi: "):
                raise ValueError("wallet passwords differ")
            wallet = create_wallet(wallet_path, password.encode())
            _save_address(wallet_path, wallet.address)
            print(wallet.address)
            return
        if args.command in ("wallet-open", "send"):
            wallet = open_wallet(wallet_path, getpass("Kata sandi wallet: ").encode())
            if args.command == "wallet-open":
                _save_address(wallet_path, wallet.address)
                print(wallet.address)
                return
        address = wallet.address if args.command == "send" else (args.address or _default_address(wallet_path))
        decode_hex(address, 32)
        store_path = args.data_dir / "blocks.sqlite3"
        if args.command == "mine":
            if not 1 <= args.blocks <= 1000:
                raise ValueError("--blocks must be between 1 and 1000")
            args.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        elif not store_path.is_file():
            raise ValueError("no local chain; mine a block first")
        store = BlockStore(store_path)
        peer = store.restore()

        if args.command != "balance":
            transactions = []
            count = 1
            if args.command == "send":
                transactions.append(wallet.transfer(peer.tip, args.recipient, args.atoms))
            else:
                count = args.blocks
            for _ in range(count):
                print(json.dumps(mine_saved(peer, store, address, transactions=transactions)))
        print(json.dumps(account_summary(address, peer.tip)))
    except (OSError, ValueError, TypeError, sqlite3.Error) as exc:
        parser.exit(1, f"MAXSAVE lokal: {exc}\n")


if __name__ == "__main__":
    main()
