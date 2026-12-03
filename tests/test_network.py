from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from maxsave.block_store import BlockStore
from maxsave.checkpoint import load_checkpoint, save_checkpoint
from maxsave.ledger import Coin, _apply_transaction, spend_message
from maxsave.local import main
from maxsave.miner import mine_on_tip
from maxsave.network import TESTNET_GENESIS
from maxsave.peer import LocalPeer, local_host, send_block
from maxsave.wallet import Wallet


class NetworkIsolationTests(unittest.TestCase):
    def test_legacy_blocks_and_peer_frames_are_rejected(self):
        owner = Wallet.generate()
        local = LocalPeer()
        testnet = LocalPeer(genesis=TESTNET_GENESIS)
        legacy = mine_on_tip(local, owner.address)
        self.assertNotEqual(local.genesis_id, testnet.genesis_id)
        with self.assertRaisesRegex(ValueError, "unknown parent"):
            testnet.add(legacy)
        with testnet.listen() as port:
            self.assertFalse(send_block(port, legacy))
            self.assertFalse(send_block(port, legacy, genesis_id=testnet.genesis_id))
            source = LocalPeer(genesis=TESTNET_GENESIS)
            mine_on_tip(source, owner.address)
            self.assertEqual(source.send_active_branch(port), 1)
        self.assertEqual(testnet.tip, source.tip)

    def test_vpn_ranges_and_source_allowlist(self):
        with self.assertRaises(ValueError):
            local_host("100.64.0.2")
        self.assertEqual(local_host("100.64.0.2", vpn=True), "100.64.0.2")
        for address in ("8.8.8.8", "0.0.0.0", "100.128.0.1"):
            with self.subTest(address=address), self.assertRaises(ValueError):
                local_host(address, vpn=True)

        sender, receiver = (LocalPeer(genesis=TESTNET_GENESIS) for _ in range(2))
        mine_on_tip(sender, Wallet.generate().address)
        with self.assertRaisesRegex(ValueError, "wajib"):
            with receiver.listen(vpn=True):
                self.fail("must require an allowed sender")
        with receiver.listen(vpn=True, allowed_source="127.0.0.2") as port:
            with self.assertRaises((OSError, ValueError)):
                sender.send_active_branch(port, vpn=True)
        self.assertEqual(receiver.tip.height, 0)
        with receiver.listen(vpn=True, allowed_source="127.0.0.1") as port:
            self.assertEqual(sender.send_active_branch(port, vpn=True), 1)
        self.assertEqual(receiver.tip, sender.tip)

    def test_same_spend_signing_bytes_bind_to_network(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        secret = Ed25519PrivateKey.generate()
        owner = Wallet(secret).address
        outputs = [[owner, 1]]
        inputs = {"coin": Coin(owner, 1, 0)}
        signature = secret.sign(spend_message("coin", outputs)).hex()
        testnet = LocalPeer(genesis=TESTNET_GENESIS)
        with self.assertRaisesRegex(ValueError, "invalid spend signature"):
            _apply_transaction(inputs, ["coin", outputs, signature], 1, testnet.genesis_id)
        self.assertIn("coin", inputs)
        signed = secret.sign(spend_message("coin", outputs, testnet.genesis_id)).hex()
        _apply_transaction(inputs, ["coin", outputs, signed], 1, testnet.genesis_id)
        self.assertNotIn("coin", inputs)

    def test_store_and_checkpoint_cannot_cross_networks(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            store = BlockStore(path / "blocks.sqlite3")
            source = store.restore()
            mine_on_tip(source, Wallet.generate().address, persist=store.append)
            with self.assertRaisesRegex(ValueError, "different MAXSAVE network"):
                BlockStore(store.path, genesis=TESTNET_GENESIS)
            bundle = path / "local.msv"
            save_checkpoint(source, bundle)
            with self.assertRaisesRegex(ValueError, "checkpoint marker"):
                load_checkpoint(bundle, genesis=TESTNET_GENESIS)
            self.assertEqual(store.restore().tip, source.tip)

    def test_isolated_cli_mining_and_signed_transfer(self):
        with TemporaryDirectory() as directory:
            def run(*args):
                stdout = StringIO()
                with redirect_stdout(stdout):
                    main(["--network", "testnet", "--data-dir", directory, *args])
                return stdout.getvalue().splitlines()

            password = Wallet.generate().address
            recipient = Wallet.generate().address
            with patch("maxsave.local.getpass", return_value=password):
                run("wallet-create")
                run("mine", "--blocks", "4")
                run("send", recipient, "1")
            summary = json.loads(run("balance", recipient)[0])
            self.assertEqual(summary["network"], "isolated-testnet")
            self.assertEqual(summary["spendable_next_block_atoms"], 1)


if __name__ == "__main__":
    unittest.main()
