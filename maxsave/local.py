"""MAXSAVE local mining and encrypted test wallet commands."""
import argparse
from contextlib import ExitStack, closing, contextmanager
from getpass import getpass
from hashlib import sha256
import json
import os
from pathlib import Path
from random import uniform
import sqlite3
from tempfile import NamedTemporaryFile
from time import sleep

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .block_store import BlockStore, BlockStoreBusy
from .checkpoint import load_checkpoint, save_checkpoint
from .lan_sync import relay_peer
from .ledger import validate_pending
from .core import MAX_PAYLOAD
from .miner import DEFAULT_ATTEMPTS, NONCE_SPACE, mine_on_tip
from .network import NETWORKS, default_data_dir
from .peer import StaleMiningJob, local_host
from .signing import decode_hex
from .transfer_proof import inspect_block, transfer_receipt
from .wallet import Wallet, balance_for


def _encrypt_key(key, password):
    if not password:
        raise ValueError("wallet password must not be empty")
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.BestAvailableEncryption(password))


def _write_private(path, data, *, replace=False):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            if replace:
                temporary.replace(path)
            else:
                # Publish without replacing an existing wallet.
                os.link(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def create_wallet(path, password):
    key = Ed25519PrivateKey.generate()
    _write_private(path, _encrypt_key(key, password))
    return Wallet(key)


def _decrypt_key(data, password):
    key = serialization.load_pem_private_key(data, password)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("expected an Ed25519 wallet")
    return key


def open_wallet(path, password):
    return Wallet(_decrypt_key(path.read_bytes(), password))


def _write_address(wallet_path, metadata):
    _write_private(wallet_path.with_name("wallet-public.json"),
                   json.dumps(metadata).encode(), replace=True)


def _save_address(wallet_path, address):
    _write_address(wallet_path, {
        "address": address, "wallet_sha256": sha256(wallet_path.read_bytes()).hexdigest(),
    })


def change_wallet_password(path, current, replacement):
    if not replacement or current == replacement:
        raise ValueError("Kata sandi baru harus terisi dan berbeda.")
    previous = path.read_bytes()
    try:
        key = _decrypt_key(previous, current)
    except (ValueError, TypeError) as exc:
        raise ValueError("Wallet tidak bisa dibuka. Periksa kata sandi lama.") from exc
    wallet = Wallet(key)
    updated = _encrypt_key(key, replacement)
    # The metadata recognizes either encrypted file if replacement is interrupted.
    _write_address(path, {"address": wallet.address,
                          "wallet_sha256": sha256(updated).hexdigest(),
                          "previous_wallet_sha256": sha256(previous).hexdigest()})
    _write_private(path, updated, replace=True)
    return wallet


def _default_address(wallet_path):
    if not wallet_path.is_file():
        raise ValueError("buat wallet dahulu dengan wallet-create")
    try:
        metadata = json.loads(wallet_path.with_name("wallet-public.json").read_text(encoding="utf-8"))
        address = metadata["address"]
        decode_hex(address, 32)
        fingerprint = sha256(wallet_path.read_bytes()).hexdigest()
        if fingerprint in (metadata.get("wallet_sha256"), metadata.get("previous_wallet_sha256")):
            return address
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        pass
    raise ValueError("jalankan wallet-open sekali untuk memperbarui alamat otomatis")


class WalletWriterBusy(ValueError):
    """Another process holds the chain writer lock."""


@contextmanager
def wallet_writer(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(directory / "wallet-writer.sqlite3", timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc).lower():
                raise WalletWriterBusy("Direktori wallet sedang dipakai. Hentikan miner dengan Ctrl+C sebelum menulis.") from exc
            raise
        yield


def transaction_bytes(transaction):
    data = json.dumps(transaction, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    if len(data) > MAX_PAYLOAD - 128:
        raise ValueError("Transfer terlalu besar.")
    return data


def enqueue_transfer(peer, store, wallet, recipient, atoms):
    tip = peer.tip
    cutoff = store.reward_cutoff()
    transaction = wallet.transfer(tip, recipient, atoms, reward_cutoff=cutoff,
                                  genesis_id=peer.genesis_id)
    store.queue_transaction(transaction_bytes(transaction), owner=wallet.address)
    return {"recipient": recipient, "atoms": str(atoms), "queued": True}


def receive_transaction(peer, store, data):
    transaction = json.loads(data)
    if transaction_bytes(transaction) != data:
        raise ValueError("Format transfer tidak valid.")
    validate_pending(transaction, peer.tip, peer.genesis_id)
    store.queue_transaction(data)


def valid_queued_transactions(peer, store, tip):
    valid, invalid = [], []
    for data in store.queued_transactions():
        try:
            transaction = json.loads(data)
            validate_pending(transaction, tip, peer.genesis_id)
        except ValueError:
            invalid.append(data)
        else:
            valid.append((data, transaction))
    if invalid and peer.tip == tip:
        store.discard_transactions(invalid)
    return valid


def mine_saved(peer, store, address, *, transfer=None, reward_cutoff=None, attempts=DEFAULT_ATTEMPTS):
    pending = store.pending()
    if transfer is not None and pending is not None:
        raise ValueError("Ada antrean dari versi lama. Tambang satu blok atau batalkan antrean.")
    transaction = transfer if transfer is not None else (json.loads(pending) if pending else None)

    tip = peer.tip
    queued = None
    if transaction is None:
        candidates = valid_queued_transactions(peer, store, tip)
        if candidates:
            queued, transaction = candidates[0]

    def persist(block):
        store.append(block, pending=pending, queued=queued, reward_cutoff=reward_cutoff)

    block = mine_on_tip(peer, address, tier=1,
                        transactions=[transaction] if transaction else (), persist=persist,
                        attempts=attempts, parent=tip.block.header.block_id)
    if block is None:
        raise ValueError("local nonce window exhausted; previous blocks remain saved")
    result = {"height": tip.height + 1, "block": block.header.block_id.hex(),
              "nonce": block.header.nonce, "network": "local-test"}
    if transaction:
        recipient, atoms = transaction[1][0]
        result["confirmed_transfer"] = {"recipient": recipient, "atoms": str(atoms)}
    return result


def send_saved(peer, store, wallet, recipient, atoms):
    if store.queued_transactions(wallet.address):
        raise ValueError("Wallet masih memiliki transfer menunggu blok.")
    cutoff = store.reward_cutoff()
    eligible_height = peer.tip.height + 1
    if cutoff is not None:
        eligible_height = min(cutoff, eligible_height)
    transaction = wallet.transfer(peer.tip, recipient, atoms, reward_cutoff=eligible_height,
                                  genesis_id=peer.genesis_id)
    return mine_saved(peer, store, wallet.address, transfer=transaction,
                      reward_cutoff=eligible_height)


def pending_summary(store, owner=None):
    pending = store.pending()
    if pending is None and owner is not None:
        queued = store.queued_transactions(owner)
        if queued:
            recipient, atoms = json.loads(queued[0])[1][0]
            return {"recipient": recipient, "atoms": str(atoms), "relayed": True}
    if pending is None:
        return None
    recipient, atoms = json.loads(pending)[1][0]
    return {"recipient": recipient, "atoms": str(atoms)}


def account_summary(address, tip, *, reward_cutoff=None, network="local-test"):
    funds = balance_for(address, tip, reward_cutoff=reward_cutoff)
    return {"height": tip.height, "address": address,
            "spendable_next_block_atoms": funds.spendable_next_block,
            "immature_atoms": funds.immature, "network": network}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--network", choices=NETWORKS, default="local")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("wallet-create")
    commands.add_parser("wallet-open")
    commands.add_parser("wallet-password")
    mine = commands.add_parser("mine")
    mine.add_argument("address", nargs="?")
    mine.add_argument("--blocks", type=int, default=1)
    continuous = commands.add_parser("mine-cpu", help="mine continuously until Ctrl+C")
    continuous.add_argument("address", nargs="?", help="alamat publik penerima reward")
    continuous.add_argument("--bind", help="IPv4 LAN perangkat ini")
    continuous.add_argument("--peer", action="append", help="IPv4 LAN miner lain; dapat diulang")
    continuous.add_argument("--peer-port", type=int, default=18765, help="port blok kedua miner")
    balance = commands.add_parser("balance")
    balance.add_argument("address", nargs="?")
    send = commands.add_parser("send")
    send.add_argument("recipient")
    send.add_argument("atoms", type=int)
    commands.add_parser("transfer-cancel")
    for command in ("chain-export", "chain-import"):
        commands.add_parser(command).add_argument("file", type=Path)
    push = commands.add_parser("chain-push", help="send missing test blocks to a local peer")
    push.add_argument("host")
    push.add_argument("port", type=int)
    proof = commands.add_parser("chain-proof", help="verify a transfer in the active test chain")
    proof.add_argument("block")
    proof.add_argument("recipient", nargs="?")
    proof.add_argument("atoms", type=int, nargs="?")
    args = parser.parse_args(argv)
    bind, remotes = None, []
    if args.command == "mine-cpu" and (args.bind is not None or args.peer is not None):
        if args.network != "testnet" or not args.bind or not args.peer:
            parser.error("Mining bersama memerlukan --network testnet, --bind, dan --peer.")
        if not 1 <= args.peer_port <= 65535:
            parser.error("--peer-port harus antara 1 dan 65535.")
        try:
            bind = local_host(args.bind)
            remotes = list(dict.fromkeys(local_host(remote) for remote in args.peer))
        except ValueError as exc:
            parser.error(str(exc))
        if bind in remotes:
            parser.error("--bind dan --peer harus menunjuk ke perangkat yang berbeda.")
    genesis = NETWORKS[args.network]
    args.data_dir = args.data_dir or default_data_dir(args.network)
    network = "local-test" if args.network == "local" else "isolated-testnet"

    try:
        wallet_path = args.data_dir / "wallet.pem"
        store_path = args.data_dir / "blocks.sqlite3"
        if args.command == "transfer-cancel":
            if store_path.is_file():
                with wallet_writer(args.data_dir):
                    BlockStore(store_path, genesis=genesis).clear_pending()
            return
        if args.command == "chain-proof":
            if not store_path.is_file():
                raise ValueError("Rantai lokal belum tersedia.")
            peer = BlockStore(store_path, genesis=genesis).restore()
            if (args.recipient is None) != (args.atoms is None):
                raise ValueError("Isi hash saja, atau isi hash, alamat penerima, dan jumlah atom.")
            if args.recipient is None:
                result = inspect_block(peer, args.block)
            else:
                result = transfer_receipt(peer, args.block, args.recipient, args.atoms)
            print(json.dumps({"network": network, **result}))
            return
        if args.command == "chain-push":
            host = local_host(args.host)
            if not 1 <= args.port <= 65535:
                raise ValueError("Port tujuan harus 1 sampai 65535.")
            if not store_path.is_file():
                raise ValueError("Rantai lokal belum tersedia.")
            peer = BlockStore(store_path, genesis=genesis).restore()
            sent = peer.send_active_branch(args.port, host=host)
            print(json.dumps({"height": peer.tip.height, "blocks_sent": sent,
                              "network": network}))
            return
        if args.command == "chain-export":
            if not store_path.is_file():
                raise ValueError("Rantai lokal belum tersedia.")
            peer = BlockStore(store_path, genesis=genesis).restore()
            save_checkpoint(peer, args.file, replace=False)
            print(json.dumps({"height": peer.tip.height, "network": network}))
            return
        if args.command == "chain-import":
            imported = load_checkpoint(args.file, genesis=genesis)
            args.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            with wallet_writer(args.data_dir):
                peer, added = BlockStore(store_path, genesis=genesis).import_branch(imported.active_blocks())
            print(json.dumps({"height": peer.tip.height, "blocks_added": added,
                              "imported_tip_active": imported.tip == peer.tip,
                              "network": network}))
            return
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
        if args.command == "wallet-password":
            current = getpass("Kata sandi lama: ")
            replacement = getpass("Kata sandi baru: ")
            if replacement != getpass("Ulangi kata sandi baru: "):
                raise ValueError("Kedua kata sandi baru berbeda.")
            wallet = change_wallet_password(wallet_path, current.encode(), replacement.encode())
            print(wallet.address)
            return
        if args.command in ("wallet-open", "send"):
            wallet = open_wallet(wallet_path, getpass("Kata sandi wallet: ").encode())
            if args.command == "wallet-open":
                _save_address(wallet_path, wallet.address)
                print(wallet.address)
                return
        address = wallet.address if args.command == "send" else (getattr(args, "address", None) or _default_address(wallet_path))
        decode_hex(address, 32)
        if args.command == "balance":
            if not store_path.is_file():
                raise ValueError("no local chain; mine a block first")
            store = BlockStore(store_path, genesis=genesis)
            peer = store.restore()
            print(json.dumps(account_summary(address, peer.tip, reward_cutoff=store.reward_cutoff(),
                                             network=network)))
            return

        with ExitStack() as writer:
            try:
                writer.enter_context(wallet_writer(args.data_dir))
            except WalletWriterBusy:
                if args.command != "send":
                    raise
                store = BlockStore(store_path, genesis=genesis)
                result = enqueue_transfer(store.restore(), store, wallet, args.recipient, args.atoms)
                print(json.dumps({**result, "network": network}))
                return
            store = BlockStore(store_path, genesis=genesis)
            peer = store.restore()
            if args.command == "mine-cpu":
                store.enable_concurrent_reads()
                with ExitStack() as session:
                    if remotes:
                        session.enter_context(peer.listen(
                            args.peer_port, host=bind, allowed_source=remotes, persist=store.append,
                            receive_transaction=lambda data: receive_transaction(peer, store, data),
                        ))
                    for remote in remotes:
                        session.enter_context(relay_peer(lambda: peer, remote, args.peer_port,
                                                         source=bind, interval=0.25,
                                                         transactions=store.queued_transactions,
                                                         report=lambda message: print(message, flush=True)))
                    print(f"Miner CPU · {network} · {address} · Ctrl+C untuk berhenti", flush=True)
                    waiting_for_store = False
                    while True:
                        try:
                            result = mine_saved(peer, store, address, attempts=NONCE_SPACE)
                        except StaleMiningJob:
                            continue
                        except BlockStoreBusy:
                            if not waiting_for_store:
                                print("Database blok terkunci sementara. Miner akan mencoba lagi.",
                                      flush=True)
                            waiting_for_store = True
                            sleep(1)
                            continue
                        waiting_for_store = False
                        print(json.dumps({**result, "network": network,
                                          "balance": account_summary(address, peer.tip, network=network)}),
                              flush=True)
                        # Stagger LAN miners to reduce simultaneous submissions.
                        sleep(uniform(0.8, 1.2) if remotes else 1)
            if args.command == "send":
                print(json.dumps({**send_saved(peer, store, wallet, args.recipient, args.atoms),
                                  "network": network}))
            elif args.command == "mine":
                if not 1 <= args.blocks <= 1000:
                    raise ValueError("--blocks must be between 1 and 1000")
                for _ in range(args.blocks):
                    print(json.dumps({**mine_saved(peer, store, address), "network": network}))
            print(json.dumps(account_summary(address, peer.tip, reward_cutoff=store.reward_cutoff(),
                                             network=network)))
    except KeyboardInterrupt:
        print("\nMAXSAVE dihentikan.", flush=True)
    except (OSError, ValueError, TypeError, sqlite3.Error) as exc:
        parser.exit(1, f"MAXSAVE lokal: {exc}\n")


if __name__ == "__main__":
    main()
