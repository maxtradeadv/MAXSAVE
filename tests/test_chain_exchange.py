from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from maxsave.block_store import BlockStore
from maxsave.local import create_wallet, main
from maxsave.miner import mine_on_tip
from maxsave.peer import LocalPeer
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
