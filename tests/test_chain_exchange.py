from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from maxsave.block_store import BlockStore
from maxsave.local import create_wallet, main
from maxsave.miner import mine_on_tip
from maxsave.peer import LocalPeer, local_host
from maxsave.wallet import Wallet


def exchange(data, command, path):
    output = StringIO()
    with redirect_stdout(output):
        main(["--data-dir", str(data), command, str(path)])
    return json.loads(output.getvalue())


class ChainExchangeTests(unittest.TestCase):
    def test_second_wallet_sees_transfer_after_import(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            sender_dir, receiver_dir = root / "iMac", root / "MacBook"
            sender_dir.mkdir()
            receiver_dir.mkdir()
            source_wallet = Wallet.generate()
            receiver_path = receiver_dir / "wallet.pem"
            receiver = create_wallet(receiver_path, Wallet.generate().address.encode())
            original_key = receiver_path.read_bytes()
            sender = LocalPeer()
            sender_store = BlockStore(sender_dir / "blocks.sqlite3")
            for _ in range(3):
                mine_on_tip(sender, source_wallet.address, tier=1, persist=sender_store.append)
            spend = source_wallet.transfer(sender.tip, receiver.address, 1)
            mine_on_tip(sender, source_wallet.address, transactions=[spend],
                        persist=sender_store.append)
            bundle = root / "blocks.msv"
            self.assertEqual(exchange(sender_dir, "chain-export", bundle)["height"], 4)
            self.assertEqual(exchange(receiver_dir, "chain-import", bundle)["blocks_added"], 4)
            self.assertEqual(exchange(receiver_dir, "chain-import", bundle)["blocks_added"], 0)
            restored = BlockStore(receiver_dir / "blocks.sqlite3").restore()
            self.assertEqual(restored.tip, sender.tip)
            self.assertEqual(receiver.balance(restored.tip).spendable_next_block, 1)
            self.assertEqual(receiver_path.read_bytes(), original_key)
            original_bundle = bundle.read_bytes()
            with redirect_stdout(StringIO()), self.assertRaises(SystemExit):
                exchange(sender_dir, "chain-export", bundle)
            self.assertEqual(bundle.read_bytes(), original_bundle)

    def test_push_moves_only_missing_blocks_and_confirms_recipient_balance(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            sender, receiver = LocalPeer(), LocalPeer()
            owner, payee = Wallet.generate(), Wallet.generate()
            store = BlockStore(path / "blocks.sqlite3")
            for _ in range(3):
                mine_on_tip(sender, owner.address, tier=1, persist=store.append)
            with receiver.listen() as port:
                output = StringIO()
                with redirect_stdout(output):
                    main(["--data-dir", directory, "chain-push", "127.0.0.1", str(port)])
                self.assertEqual(json.loads(output.getvalue())["blocks_sent"], 3)
                spend = owner.transfer(sender.tip, payee.address, 1)
                mine_on_tip(sender, owner.address, transactions=[spend], persist=store.append)
                self.assertEqual(sender.send_active_branch(port, host="127.0.0.1"), 1)
                self.assertEqual(sender.send_active_branch(port, host="127.0.0.1"), 0)
            self.assertEqual(receiver.tip, sender.tip)
            self.assertEqual(payee.balance(receiver.tip).spendable_next_block, 1)

    def test_local_target_requires_an_explicit_private_ipv4_address(self):
        for valid in ("127.0.0.1", "192.168.1.20", "172.31.0.42", "10.1.2.3"):
            self.assertEqual(local_host(valid), valid)
        for invalid in ("0.0.0.0", "8.8.8.8", "172.32.0.1", "::1", "example.com"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                local_host(invalid)

    def test_import_batch_rolls_back_if_later_block_has_no_parent(self):
        miner = Wallet.generate()
        left, right = LocalPeer(), LocalPeer()
        valid = mine_on_tip(left, miner.address)
        mine_on_tip(right, Wallet.generate().address)
        orphan = mine_on_tip(right, miner.address)
        with TemporaryDirectory() as directory:
            store = BlockStore(Path(directory) / "blocks.sqlite3")
            with self.assertRaisesRegex(ValueError, "unknown parent"):
                store.import_branch((valid, orphan))
            self.assertEqual(store.restore().tip.height, 0)


if __name__ == "__main__":
    unittest.main()
