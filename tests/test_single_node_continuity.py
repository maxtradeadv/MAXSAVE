"""Verify offline recovery at the fixed local test target."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from maxsave.block_store import BlockStore
from maxsave.miner import mine_on_tip
from maxsave.network import TESTNET_GENESIS
from maxsave.peer import LocalPeer
from maxsave.wallet import Wallet


class SingleNodeContinuityTests(unittest.TestCase):
    def test_one_node_can_resume_from_its_block_history(self):
        original_wallet = Wallet.generate()
        new_miner = Wallet.generate()
        with TemporaryDirectory() as directory:
            store = BlockStore(Path(directory) / "last-node.sqlite3")
            original = LocalPeer()
            for tier in (0, 1, 0):
                block = mine_on_tip(original, original_wallet.address, tier)
                store.append(block)

            recovered = store.restore()
            self.assertEqual(recovered.tip, original.tip)
            previous_id = recovered.tip.block.header.block_id
            block = mine_on_tip(recovered, new_miner.address)
            self.assertEqual(block.header.parent, previous_id)
            self.assertEqual(recovered.tip.height, 4)
            self.assertEqual(recovered.tip.state.pending_miner, new_miner.address)
            self.assertEqual(recovered.tip.state.issued, original.tip.state.issued)

            store.append(block)
            self.assertEqual(store.restore().tip, recovered.tip)

    def test_surviving_node_can_bootstrap_new_peer_after_seed_stops(self):
        genesis = TESTNET_GENESIS
        seed = LocalPeer(genesis=genesis)
        miner = Wallet.generate()
        recipient = Wallet.generate()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            survivor_store = BlockStore(root / "survivor.sqlite3", genesis=genesis)
            newcomer_store = BlockStore(root / "newcomer.sqlite3", genesis=genesis)

            for _ in range(3):
                self.assertIsNotNone(mine_on_tip(seed, miner.address, tier=1))
            survivor = survivor_store.restore()
            with seed.listen():
                with survivor.listen(persist=survivor_store.append) as port:
                    self.assertEqual(seed.send_active_branch(port), 3)
            seed_tip = seed.tip
            del seed

            survivor = survivor_store.restore()
            self.assertEqual(survivor.tip, seed_tip)
            payment = miner.transfer(survivor.tip, recipient.address, 1,
                                     genesis_id=survivor.genesis_id)
            block = mine_on_tip(survivor, miner.address, transactions=[payment],
                                persist=survivor_store.append)
            self.assertIsNotNone(block)
            self.assertEqual(block.header.parent, seed_tip.block.header.block_id)

            # Restart the only remaining miner while all peer listeners are closed.
            before_restart = survivor.tip
            survivor = survivor_store.restore()
            self.assertEqual(survivor.tip, before_restart)
            for _ in range(3):
                self.assertIsNotNone(mine_on_tip(survivor, miner.address, tier=1,
                                                persist=survivor_store.append))
            self.assertEqual(survivor.tip.height, 7)

            newcomer = newcomer_store.restore()
            self.assertEqual(newcomer.tip.height, 0)
            with newcomer.listen(persist=newcomer_store.append) as port:
                self.assertEqual(survivor.send_active_branch(port), 7)
                self.assertEqual(survivor.send_active_branch(port), 0)
            restored = newcomer_store.restore()
            self.assertEqual(restored.tip, survivor.tip)
            self.assertEqual(recipient.balance(restored.tip).spendable_next_block, 1)


if __name__ == "__main__":
    unittest.main()
