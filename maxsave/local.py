"""MAXSAVE local mining and encrypted test wallet commands."""
import argparse
from getpass import getpass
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path.home() / ".maxsave-local")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("wallet-create")
    commands.add_parser("wallet-open")
    mine = commands.add_parser("mine")
    mine.add_argument("address")
    mine.add_argument("--blocks", type=int, default=1)
    balance = commands.add_parser("balance")
    balance.add_argument("address")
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
            print(create_wallet(wallet_path, password.encode()).address)
            return
        if args.command in ("wallet-open", "send"):
            wallet = open_wallet(wallet_path, getpass("Kata sandi wallet: ").encode())
            if args.command == "wallet-open":
                print(wallet.address)
                return
        address = wallet.address if args.command == "send" else args.address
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
                block = mine_on_tip(peer, address, tier=1, transactions=transactions,
                                    persist=store.append)
                if block is None:
                    raise ValueError("local nonce window exhausted; previous blocks remain saved")
                print(json.dumps({"height": peer.tip.height, "block": block.header.block_id.hex(),
                                  "nonce": block.header.nonce, "network": "local-test"}))
        funds = balance_for(address, peer.tip)
        print(json.dumps({"height": peer.tip.height, "address": address,
                          "spendable_next_block_atoms": funds.spendable_next_block,
                          "immature_atoms": funds.immature, "network": "local-test"}))
    except (OSError, ValueError, TypeError, sqlite3.Error) as exc:
        parser.exit(1, f"MAXSAVE lokal: {exc}\n")


if __name__ == "__main__":
    main()
