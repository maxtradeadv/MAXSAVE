"""Isolated MAXSAVE wallet security receiver and two-node internet test."""

import argparse
from base64 import b64encode
from getpass import getpass
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import time
from urllib.error import HTTPError

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "engine-v2")]

from maxsave.ledger import encode_payload, spend_message
from maxsave.local import wallet_writer
from maxsave.online_wallet import ensure_native
from maxsave.public_mempool import fetch_packages, validated_packages
from online_node import Verifier
from peer_service import Handler, PeerService
from peer_v2 import PeerClient, peer_url
from pow_header_candidate import MAX_TARGET, ResearchHeader
from pow_journal import IndexedConsensusChain, ResearchJournal

from maxsave.hashed_address import ED25519, ML_DSA_65, encode_address
from migration import VERSION, apply_versioned_transaction, encode_unsigned
from spend_proof import signing_message


ACTIVATION_HEIGHT = 16
GENESIS_TIME = 1780000000
GENESIS = sha256(
    f"MAXSAVE-wallet-security-staging-v1:activation={ACTIVATION_HEIGHT}:anchor={GENESIS_TIME}:easy-pow".encode("ascii")
).digest()


class StagingChain(IndexedConsensusChain):
    def __init__(self, anchor_id, *args, **kwargs):
        if anchor_id != GENESIS:
            raise ValueError("wallet security staging genesis required")
        super().__init__(anchor_id, *args, **kwargs)

    def apply_transaction(self, coins, transaction, height):
        apply_versioned_transaction(coins, transaction, height, self.anchor_id, ACTIVATION_HEIGHT)


class StagingBrowserHandler(Handler):
    def do_GET(self):
        asset = self.server.browser_assets.get(urlsplit(self.path).path)
        if asset is None:
            super().do_GET()
            return
        self.reception_complete()
        content_type, data = asset
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)


class StagingPeerService(PeerService):
    def __init__(self, address, journal, genesis, *, browser_dir=None):
        self.browser_assets = {}
        if browser_dir is not None:
            self.browser_assets = {
                "/staging/": ("text/html; charset=utf-8", (browser_dir / "index.html").read_bytes()),
                "/staging/probe.js": ("text/javascript; charset=utf-8", (browser_dir / "probe.js").read_bytes()),
            }
        super().__init__(address, journal, genesis, handler_class=StagingBrowserHandler)

    def validate_package(self, parent, package):
        def apply_transaction(coins, transaction, height, genesis):
            if genesis != GENESIS:
                raise ValueError("wallet security staging genesis required")
            self.journal.chain.apply_transaction(coins, transaction, height)

        return validated_packages(
            parent, [package], self.genesis, "0" * 64,
            apply_transaction=apply_transaction,
        ) == package


def open_journal(path, verifier, *, check_same_thread=True):
    return ResearchJournal(
        path, GENESIS, GENESIS_TIME, MAX_TARGET, verifier, pow_limit=MAX_TARGET,
        max_entries=256, chain_type=StagingChain, check_same_thread=check_same_thread,
    )


def make_block(journal, miner, transactions=()):
    chain = journal.chain
    parent = chain.entries[chain.tip]
    target, _ = chain.context(parent.block_id)
    payload = encode_payload(miner, 0, list(transactions))
    header = ResearchHeader(parent.block_id, sha256(payload).digest(), target, parent.timestamp + 60, 0)
    return header, payload


def _require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _expect_rejection(peer, endpoint, header, payload, failure):
    body = {
        "genesis": GENESIS.hex(), "emission_version": 4,
        "data": b64encode(header.encode() + payload).decode("ascii"),
    }
    try:
        peer.request(endpoint, "blocks", body)
    except HTTPError as exc:
        if exc.code == 400:
            return
        raise
    raise RuntimeError(failure)


def exercise(endpoint, verifier, *, migration_key=None):
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

    endpoint = peer_url(endpoint)
    peer = PeerClient([endpoint], GENESIS, timeout=30)
    remote = peer.request(endpoint, "status")
    _require(
        remote.get("genesis") == GENESIS.hex() and remote.get("database_ok") is True
        and remote.get("journal_sequence") == 0 and remote.get("local_tip") == GENESIS.hex(),
        "expected an empty wallet security staging receiver",
    )

    def relay_packages():
        return fetch_packages(lambda path: peer.request(endpoint, path), GENESIS)

    legacy_key = Ed25519PrivateKey.generate()
    legacy_address = legacy_key.public_key().public_bytes_raw().hex()
    miner = Ed25519PrivateKey.generate().public_key().public_bytes_raw().hex()
    pq_key = migration_key if migration_key is not None else MLDSA65PrivateKey.generate()
    pq_public = pq_key.public_key().public_bytes_raw()
    migrated = encode_address(ML_DSA_65, pq_public)
    receiver_public = MLDSA65PrivateKey.generate().public_key().public_bytes_raw()
    recipient = encode_address(ML_DSA_65, receiver_public)

    with TemporaryDirectory(prefix="maxsave-wallet-security-") as temporary:
        root = Path(temporary)
        with open_journal(root / "sender.sqlite3", verifier) as journal:
            def publish(header, payload):
                entry = journal.accept(header.encode(), payload, local_time=header.timestamp)
                _require(peer.publish(header.encode(), payload) == 1,
                         f"receiver did not accept staging block {entry.height}")
                return entry

            def tip():
                return journal.chain.entries[journal.chain.tip]

            for _ in range(ACTIVATION_HEIGHT - 2):
                publish(*make_block(journal, legacy_address))

            # Spend one matured reward using the historic signature and output rules.
            eligible = [(coin.atoms, coin_id) for coin_id, coin in tip().state.coins.items()
                        if coin.owner == legacy_address and coin.unlock_height <= tip().height + 1
                        and coin.atoms > 1]
            _require(bool(eligible), "staging run generated no matured legacy output")
            amount, input_id = max(eligible)

            def migrate_from(source):
                outputs = [[migrated, amount]]
                authorization = legacy_key.sign(signing_message(GENESIS, ED25519, encode_unsigned(source, outputs)))
                return [VERSION, [source, outputs, authorization.hex()]]

            early_migration = migrate_from(input_id)
            _require(peer.publish_package([early_migration]) == 0,
                     "mempool accepted the migration before activation")
            header, payload = make_block(journal, miner, [early_migration])
            _expect_rejection(peer, endpoint, header, payload,
                              "receiver accepted a version 2 transaction before activation")
            _require(peer.request(endpoint, "status").get("local_height") == ACTIVATION_HEIGHT - 2,
                     "receiver tip changed after pre-activation rejection")

            outputs = [[legacy_address, amount]]
            signature = legacy_key.sign(spend_message(input_id, outputs, GENESIS)).hex()
            legacy_entry = publish(*make_block(journal, miner, [[input_id, outputs, signature]]))
            legacy_output, = set(legacy_entry.state.coins) - {
                coin_id for coin_id in legacy_entry.state.coins if coin_id.endswith(":reward")
            }

            migration = migrate_from(legacy_output)
            _require(peer.publish_package([migration]) == 1, "relay rejected the activation-height migration")
            _require([migration] in relay_packages(), "migration missing from the relay mempool")
            activation = publish(*make_block(journal, miner, [migration]))
            _require([migration] not in relay_packages(), "relay retained the confirmed migration")
            pq_output, = (coin_id for coin_id, coin in activation.state.coins.items() if coin.owner == migrated)
            atoms_sent = amount // 2
            outputs = [[recipient, atoms_sent], [migrated, amount - atoms_sent]]
            unsigned = encode_unsigned(pq_output, outputs)
            signature = pq_key.sign(signing_message(GENESIS, ML_DSA_65, unsigned))
            witness = [b64encode(value).decode("ascii") for value in (pq_public, signature)]
            corrupt = bytes([signature[0] ^ 1]) + signature[1:]
            invalid_payment = [VERSION, [pq_output, outputs, [witness[0], b64encode(corrupt).decode("ascii")]]]
            invalid_header, invalid_payload = make_block(journal, miner, [invalid_payment])
            _expect_rejection(peer, endpoint, invalid_header, invalid_payload,
                              "receiver accepted an altered ML-DSA-65 signature")
            _require(peer.request(endpoint, "status").get("local_height") == ACTIVATION_HEIGHT,
                     "receiver tip changed after rejecting an altered signature")
            payment = [VERSION, [pq_output, outputs, witness]]
            _require(peer.publish_package([invalid_payment]) == 0, "relay accepted an altered signature")
            _require(peer.publish_package([payment]) == 1, "relay rejected the ML-DSA-65 payment")
            queued = relay_packages()
            _require([payment] in queued, "ML-DSA-65 payment missing from the relay mempool")
            received = next(package for package in queued if package == [payment])
            final = publish(*make_block(journal, miner, received))
            _require([payment] not in relay_packages(), "relay retained the confirmed payment")

        # Reopen the sender journal and compare it with a separate empty receiver.
        with open_journal(root / "sender.sqlite3", verifier) as sender:
            _require(sender.chain.entries[sender.chain.tip] == final, "sender journal replay differed")
        with open_journal(root / "fresh.sqlite3", verifier) as fresh:
            _require(peer.sync(fresh, int(time.time()), max_pages=8) == 1, "fresh peer sync incomplete")
            _require(fresh.chain.entries[fresh.chain.tip] == final, "receiver state differed after fresh replay")
            paid = sum(coin.atoms for coin in final.state.coins.values() if coin.owner == recipient)
            _require(paid == atoms_sent, "recipient balance mismatch")

    return {
        "result": "PASS",
        "genesis": GENESIS.hex(),
        "pre_activation_rejected_at": ACTIVATION_HEIGHT - 1,
        "migration_height": ACTIVATION_HEIGHT,
        "migrated_address": migrated,
        "altered_signature_rejected": True,
        "staging_mempool": "PASS",
        "verified_height": final.height,
        "tip": final.block_id.hex(),
        "recipient_atoms": str(paid),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", type=Path, help="Path to a verified native RandomX engine")
    commands = parser.add_subparsers(dest="command", required=True)
    server = commands.add_parser("serve", help="Serve a dedicated staging journal on loopback")
    server.add_argument("--data-dir", type=Path, required=True)
    server.add_argument("--port", type=int, default=18447)
    server.add_argument("--browser-dir", type=Path, help="Serve built Safari probe assets at /staging/")
    runner = commands.add_parser("exercise", help="Send the migration test to a fresh staging peer")
    runner.add_argument("endpoint")
    wallets = runner.add_mutually_exclusive_group()
    wallets.add_argument("--wallet-dir", type=Path, help="Unlock a staging wallet for the migration")
    wallets.add_argument("--prepared-wallet-dir", type=Path, help="Use a disposable wallet from the desktop preparation CLI")
    args = parser.parse_args()
    if args.command == "serve":
        # Detect platform/backend incompatibility before accepting blocks.
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey
        MLDSA65PrivateKey.generate()

    with Verifier(args.native or ensure_native()) as verifier:
        if args.command == "serve":
            args.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            with wallet_writer(args.data_dir), open_journal(
                args.data_dir / "wallet-security-staging.sqlite3", verifier,
            ) as journal:
                with StagingPeerService(
                    ("127.0.0.1", args.port), journal, GENESIS, browser_dir=args.browser_dir,
                ) as peer:
                    print(f"Wallet security staging · {GENESIS.hex()} · {peer.server_address}", flush=True)
                    try:
                        peer.serve_forever()
                    except KeyboardInterrupt:
                        pass
        else:
            migration_key = None
            wallet_directory = args.prepared_wallet_dir or args.wallet_dir
            if wallet_directory is not None:
                if args.prepared_wallet_dir is not None:
                    from maxsave.pq_wallet import open_wallet
                else:
                    from staging_wallet import open_wallet
                try:
                    migration_key = open_wallet(
                        wallet_directory, getpass("Kata sandi wallet uji: ").encode("utf-8"),
                    )
                except (OSError, ValueError) as exc:
                    parser.exit(1, f"Wallet staging: {exc}\n")
            print(json.dumps(exercise(args.endpoint, verifier, migration_key=migration_key), sort_keys=True))


if __name__ == "__main__":
    main()
