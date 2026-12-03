"""Verify that rejected ledger changes leave persistent balances unchanged."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from maxsave.block_store import BlockStore
from maxsave.ledger import encode_payload
from maxsave.miner import mine_on_tip, search
from maxsave.network import TESTNET_GENESIS
from maxsave.wallet import Wallet


class BalanceIntegrityTests(unittest.TestCase):
    def test_invalid_spend_does_not_change_persistent_state(self):
        owner, recipient, other = Wallet.generate(), Wallet.generate(), Wallet.generate()
        with TemporaryDirectory() as directory:
            store = BlockStore(Path(directory) / "testnet.sqlite3", genesis=TESTNET_GENESIS)
            peer = store.restore()
            for _ in range(3):
                self.assertIsNotNone(mine_on_tip(peer, owner.address, tier=1, persist=store.append))
            prior = peer.tip
            inputs, outputs, signature = owner.transfer(
                prior, recipient.address, 1, genesis_id=peer.genesis_id,
            )
            wrong_recipient = [[other.address, outputs[0][1]], *outputs[1:]]
            inflated_outputs = [[recipient.address, outputs[0][1] + 1], *outputs[1:]]
            for changed_outputs, reason in ((wrong_recipient, "invalid spend signature"),
                                            (inflated_outputs, "outputs must equal")):
                with self.subTest(reason=reason):
                    payload = encode_payload(other.address, 0, [[inputs, changed_outputs, signature]])
                    rejected = search(prior.block.header.block_id, payload)
                    self.assertIsNotNone(rejected)
                    with self.assertRaisesRegex(ValueError, reason):
                        store.import_branch([rejected])
                    self.assertEqual(store.restore().tip, prior)

            accepted = mine_on_tip(peer, owner.address,
                                   transactions=[[inputs, outputs, signature]],
                                   persist=store.append)
            self.assertIsNotNone(accepted)
            restored = store.restore()
            self.assertEqual(restored.tip, peer.tip)
            self.assertEqual(recipient.balance(restored.tip).spendable_next_block, 1)
            self.assertEqual(other.balance(restored.tip).spendable_next_block, 0)
