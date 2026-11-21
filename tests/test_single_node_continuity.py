"""Verify offline recovery at the fixed local test target."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from maxsave.block_store import BlockStore
from maxsave.miner import mine_on_tip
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


if __name__ == "__main__":
    unittest.main()
