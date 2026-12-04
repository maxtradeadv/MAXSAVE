from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from maxsave.block_store import BlockStore
from maxsave.local import main
from maxsave.miner import mine_on_tip
from maxsave.network import TESTNET_GENESIS
from maxsave.transfer_proof import inspect_block, recent_wallet_outputs, transfer_receipt
from maxsave.wallet import Wallet


class TransferProofTests(unittest.TestCase):
    def test_independent_stores_report_the_same_transfer_output(self):
        owner, payee = Wallet.generate(), Wallet.generate()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root / name for name in ("sender", "receiver")]
            for path in paths:
                path.mkdir()
            left, right = [BlockStore(path / "blocks.sqlite3", genesis=TESTNET_GENESIS)
                           for path in paths]
            sender, receiver = left.restore(), right.restore()
            for _ in range(3):
                mine_on_tip(sender, owner.address, tier=1, persist=left.append)
            transaction = owner.transfer(sender.tip, payee.address, 1_000_000,
                                         genesis_id=sender.genesis_id)
            block = mine_on_tip(sender, owner.address, transactions=[transaction], persist=left.append)
            block_id = block.header.block_id.hex()

            with self.assertRaisesRegex(ValueError, "belum ada"):
                transfer_receipt(receiver, block_id, payee.address, 1_000_000)
            with receiver.listen(persist=right.append) as port:
                self.assertEqual(sender.send_active_branch(port), 4)

            receipts = []
            for path in paths:
                output = StringIO()
                with redirect_stdout(output):
                    main(["--network", "testnet", "--data-dir", str(path), "chain-proof",
                          block_id, payee.address, "1000000"])
                receipts.append(json.loads(output.getvalue()))
            self.assertEqual(inspect_block(sender, block_id), inspect_block(receiver, block_id))
            inspected = StringIO()
            with redirect_stdout(inspected):
                main(["--network", "testnet", "--data-dir", str(paths[1]),
                      "chain-proof", block_id])
            view = json.loads(inspected.getvalue())
            self.assertEqual(view["outputs"][0], {
                "output": receipts[0]["outputs"][0], "recipient": payee.address,
                "atoms": 1_000_000, "msv": "0.01000000",
            })
            self.assertEqual(view["outputs"][1]["recipient"], owner.address)
            self.assertEqual(receipts[0], receipts[1])
            self.assertEqual(receipts[0]["height"], 4)
            self.assertEqual(receipts[0]["confirmations"], 1)
            self.assertEqual(len(receipts[0]["outputs"]), 1)
            self.assertEqual(recent_wallet_outputs(receiver, payee.address),
                             [{"height": 4, "block": block_id, "atoms": "1000000",
                               "senders": [owner.address]}])
            self.assertEqual(recent_wallet_outputs(receiver, Wallet.generate().address), [])
            self.assertEqual(payee.balance(receiver.tip).spendable_next_block, 1_000_000)
            with self.assertRaisesRegex(ValueError, "tidak cocok"):
                transfer_receipt(receiver, block_id, payee.address, 1_000_001)


if __name__ == "__main__":
    unittest.main()
