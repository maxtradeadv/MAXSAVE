"""MAXSAVE local mining and encrypted test wallet commands."""
import argparse
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import datetime
from getpass import getpass
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import NamedTemporaryFile
from time import sleep

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .block_store import BlockStore, BlockStoreBusy, is_sqlite_busy
from .checkpoint import load_checkpoint, save_checkpoint
from .ledger import TARGET_BLOCKS, _apply_transaction, discovery_tier
from .miner import DEFAULT_ATTEMPTS, NONCE_SPACE, mine_on_tip
from .network import (DISCOVERY_GENESIS_ID, NETWORKS, NETWORK_LABELS, PUBLIC_TESTNET,
                      PUBLIC_TESTNET_GENESIS, default_data_dir)
from .peer import local_host
from .signing import decode_hex
from .transfer_proof import inspect_block, transfer_receipt
from .wallet import FragmentedBalance, Wallet, balance_for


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
    pass


@contextmanager
def wallet_writer(directory, *, timeout=0, lock_name="wallet-writer.sqlite3"):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(directory / lock_name, timeout=timeout)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if is_sqlite_busy(exc):
                raise WalletWriterBusy("Direktori wallet sedang menyimpan blok atau transfer. Penulisan belum dimulai.") from exc
            raise
        yield


MINER_LOCK = "wallet-miner.sqlite3"


def prepare_mining_payment(peer, store, wallet, recipient, atoms):
    """Sign a payment and any self-consolidations from a validated snapshot."""
    tip = peer.tip
    cutoff = store.reward_cutoff()
    eligible_height = tip.height + 1
    if cutoff is not None:
        eligible_height = min(cutoff, eligible_height)
    transactions = []
    working = tip
    while True:
        try:
            final = wallet.transfer(working, recipient, atoms, reward_cutoff=eligible_height,
                                    genesis_id=peer.genesis_id)
        except FragmentedBalance as exc:
            consolidation = wallet.transfer(working, wallet.address, exc.limit,
                                            reward_cutoff=eligible_height, genesis_id=peer.genesis_id)
            if not transactions:
                working = replace(tip, state=replace(tip.state, coins=dict(tip.state.coins)))
            _apply_transaction(working.state.coins, consolidation, tip.height + 1, peer.genesis_id)
            transactions.append(consolidation)
        else:
            return json.dumps([*transactions, final], separators=(",", ":"))


def mine_saved(peer, store, address, *, transfer=None, reward_cutoff=None,
               attempts=DEFAULT_ATTEMPTS, tier=1):
    pending = store.pending()
    if transfer is not None and pending is not None:
        raise ValueError("Ada antrean dari versi lama. Tambang satu blok atau batalkan antrean.")
    transaction = transfer if transfer is not None else (json.loads(pending) if pending else None)
    queued = store.mining_payment(queued_only=True) if transaction is None else None
    mining_payment = None
    if queued is not None:
        package = json.loads(queued[0])
        index = queued[2]
        signed = package[index]
        state = peer.tip.state
        try:
            _apply_transaction(dict(state.coins) if state else {}, signed, peer.tip.height + 1,
                               peer.genesis_id)
        except ValueError:
            store.reject_mining_payment(queued[0], index, json.dumps({
                "state": "failed", "error": "Saldo atau input transfer berubah sebelum masuk blok.",
            }))
        else:
            transaction = signed
            mining_payment = (queued[0], index, index == len(package) - 1)

    height = peer.tip.height + 1

    def persist(block):
        settled = None
        receipt = None
        if mining_payment is not None:
            data, index, final_payment = mining_payment
            outcome = json.dumps({
                "state": "succeeded", "height": height,
                "block": block.header.block_id.hex(), "atoms": str(transaction[1][0][1]),
                "recipient": transaction[1][0][0], "submitted_at": queued[3],
            }) if final_payment else None
            if outcome is not None:
                receipt = (block.header.block_id.hex(), outcome)
            settled = (data, index, outcome)
        store.append(block, pending=pending, reward_cutoff=reward_cutoff,
                     mining_payment=settled, receipt=receipt)

    block = mine_on_tip(peer, address, tier=tier,
                        transactions=[transaction] if transaction else (), persist=persist,
                        attempts=attempts)
    if block is None:
        raise ValueError("local nonce window exhausted; previous blocks remain saved")
    result = {"height": peer.tip.height, "block": block.header.block_id.hex(),
              "nonce": block.header.nonce, "network": "local-test"}
    if peer.genesis_id == DISCOVERY_GENESIS_ID and 1 < peer.tip.height <= TARGET_BLOCKS + 1:
        name, _ = discovery_tier(block.header.block_id)
        paid = peer.tip.state.coins.get(f"{result['block']}:reward")
        result["settled_reward"] = {"tier": name, "atoms": paid.atoms if paid else 0,
                                    "address": paid.owner if paid else None}
    if transaction:
        recipient, atoms = transaction[1][0]
        result["confirmed_transfer"] = {"recipient": recipient, "atoms": str(atoms)}
    return result


def send_saved(peer, store, wallet, recipient, atoms):
    cutoff = store.reward_cutoff()
    eligible_height = peer.tip.height + 1
    if cutoff is not None:
        eligible_height = min(cutoff, eligible_height)
    if store.pending() is not None:
        raise ValueError("Ada antrean dari versi lama. Tambang satu blok atau batalkan antrean.")
    if store.mining_payment(queued_only=True) is not None:
        raise ValueError("Masih ada transfer dalam antrean miner.")

    blocks = []
    while True:
        try:
            transaction = wallet.transfer(peer.tip, recipient, atoms, reward_cutoff=eligible_height,
                                          genesis_id=peer.genesis_id)
        except FragmentedBalance as exc:
            consolidation = wallet.transfer(peer.tip, wallet.address, exc.limit,
                                            reward_cutoff=eligible_height, genesis_id=peer.genesis_id)
            block = mine_on_tip(peer, wallet.address, tier=0 if blocks else 1,
                                transactions=[consolidation],
                                attempts=NONCE_SPACE)
            if block is None:
                raise ValueError("Pencarian blok penggabungan saldo habis.")
            blocks.append(block)
        else:
            break

    final = mine_on_tip(peer, wallet.address, tier=0 if blocks else 1,
                        transactions=[transaction],
                        attempts=NONCE_SPACE)
    if final is None:
        raise ValueError("Pencarian blok transfer habis.")
    blocks.append(final)
    store.append_batch(blocks, reward_cutoff=eligible_height)
    return {"height": peer.tip.height, "block": final.header.block_id.hex(),
            "nonce": final.header.nonce, "network": "local-test",
            "confirmed_transfer": {"recipient": recipient, "atoms": str(atoms)}}


def pending_summary(store):
    pending = store.pending()
    if pending is None:
        return None
    recipient, atoms = json.loads(pending)[1][0]
    return {"recipient": recipient, "atoms": str(atoms)}


def account_summary(address, tip, *, reward_cutoff=None, network="local-test"):
    funds = balance_for(address, tip, reward_cutoff=reward_cutoff)
    mature_key = "mature_next_block_atoms" if network == PUBLIC_TESTNET else "spendable_next_block_atoms"
    return {"height": tip.height, "address": address,
            mature_key: funds.spendable_next_block,
            "immature_atoms": funds.immature, "network": network}


MINER_LOGO = r"""
             *  *  *  *  *  *
         *                      *
      *      @  @  @  @  @      *
    *     @                 @     *
   *    @         <>          @    *
  *    @                       @    *
  *   @     | \         / |     @   *
  *   @     |  \       /  |     @   *
  *   @   • |   \     /   | •   @   *
  *   @     |    \   /    |     @   *
  *   @     |     \/      |     @   *
  *    @    |             |    @    *
   *    @         ==          @    *
    *     @                 @     *
      *      @  @  @  @  @      *
         *                      *
             *  *  *  *  *  *
"""

MINER_INTRO = """MAXSAVE · MSV
Koin untuk semua.

- Apa itu MAXSAVE? Proyek blockchain dengan penambangan CPU.
- Filosofi. Koin adalah anugerah. Komputer biasa pun bisa ikut.
  Rancangannya tanpa premine atau hak istimewa pendiri.
- Ikrar 2,5%. Sisihkan 2,5% dari nilai MSV untuk membantu orang
  miskin dan terlantar. Pemilik menyalurkannya sendiri.
"""

def _format_msv(atoms):
    whole, decimals = divmod(atoms, 100_000_000)
    return f"{whole}.{decimals:08d}"


def _mining_line(result, balance, *, color=False):
    found = "DITEMUKAN"
    reward = result.get("settled_reward")
    tier = reward["tier"] if reward is not None else "-"
    amount = _format_msv(reward["atoms"]) if reward is not None else "-"
    tier_label = f"{tier:<13}"
    if color:
        found = "\033[32mDITEMUKAN\033[0m"
        if tier == "Unique Nugget":
            tier_label = f"\033[1;33m{tier_label}\033[0m"
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return (f"{timestamp} | {found} | {result['height']:>7} | {result['block'][:12]} | {result['nonce']:>10} | "
            f"{tier_label} {amount:>10} | {_format_msv(balance['spendable_next_block_atoms'])} MSV")


def _mine_continuously(store, address, network, output_format):
    terminal = sys.stdout.isatty()
    table = output_format == "table" or (output_format == "auto" and terminal)
    color = (terminal and "NO_COLOR" not in os.environ and os.getenv("TERM") != "dumb"
             and (os.name != "nt" or "WT_SESSION" in os.environ))

    if table:
        logo = MINER_LOGO.strip("\n")
        print(f"\033[1;33m{logo}\033[0m" if color else logo)
        print(MINER_INTRO)
    print(f"Miner CPU · {network} · {address} · Dibuat oleh Satoshi Sakurata · Ctrl+C untuk berhenti",
          flush=True)
    if table:
        print("Tanggal dan jam     | Status    |   Tinggi | Hash blok    | "
              "Hash gagal | Tier          Reward (MSV) | Saldo tersedia", flush=True)
    # Replay the cold history before taking the directory writer lock.
    while True:
        try:
            store.restore_cached()
            break
        except sqlite3.OperationalError as exc:
            if not is_sqlite_busy(exc):
                raise
            sleep(1)
    while True:
        try:
            with wallet_writer(store.path.parent):
                peer = store.restore_cached(for_write=True)
                result = mine_saved(peer, store, address, attempts=NONCE_SPACE)
        except (WalletWriterBusy, BlockStoreBusy, sqlite3.OperationalError) as exc:
            if isinstance(exc, sqlite3.OperationalError) and not is_sqlite_busy(exc):
                raise
            # Re-read the saved tip and the payment queue before the next attempt.
            sleep(1)
            continue
        balance = account_summary(address, peer.tip, network=network)
        # Current continuous searches start at zero and stop at the first valid nonce.
        line = _mining_line(result, balance, color=color) if table else json.dumps(
            {**result, "network": network, "balance": balance,
             "failed_hashes": result["nonce"], "hash_attempts": result["nonce"] + 1}
        )
        print(line, flush=True)
        # Pace the easy test chain so a demo does not rapidly fill its store.
        sleep(1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--network", choices=(*NETWORKS, PUBLIC_TESTNET), default="local")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("wallet-create")
    commands.add_parser("wallet-open")
    commands.add_parser("wallet-password")
    mine = commands.add_parser("mine")
    mine.add_argument("address", nargs="?")
    mine.add_argument("--blocks", type=int, default=1)
    continuous = commands.add_parser("mine-cpu", help="mine continuously until Ctrl+C")
    continuous.add_argument("address", nargs="?", help="alamat publik penerima reward")
    continuous.add_argument("--format", choices=("auto", "table", "json"), default="auto",
                            help="format tampilan miner")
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
    args.data_dir = args.data_dir or default_data_dir(args.network)
    if args.network == PUBLIC_TESTNET:
        if args.command not in ("wallet-create", "wallet-open", "wallet-password", "balance",
                                "chain-proof", "chain-export"):
            parser.error("Gunakan maxsave.public_miner untuk menambang di testnet publik. "
                         "Transfer dan sinkronisasi jaringan privat tidak tersedia di profil ini.")
        genesis, network = PUBLIC_TESTNET_GENESIS, PUBLIC_TESTNET
    else:
        genesis, network = NETWORKS[args.network], NETWORK_LABELS[args.network]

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

        if args.command == "mine-cpu":
            args.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            with wallet_writer(args.data_dir, lock_name=MINER_LOCK):
                while True:
                    try:
                        store = BlockStore(store_path, genesis=genesis)
                        break
                    except sqlite3.OperationalError as exc:
                        if not is_sqlite_busy(exc):
                            raise
                        sleep(1)
                _mine_continuously(store, address, network, args.format)
            return

        with wallet_writer(args.data_dir, timeout=5):
            store = BlockStore(store_path, genesis=genesis)
            peer = store.restore()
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
