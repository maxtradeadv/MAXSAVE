"""Public testnet rules must also hold when miners replay accepted blocks."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from maxsave.block_store import BlockStore
from maxsave.ledger import Coin, LedgerChain, MATURITY, encode_payload
from maxsave.local import account_summary, main
from maxsave.miner import search
from maxsave.network import (NETWORKS, PUBLIC_TESTNET, PUBLIC_TESTNET_GENESIS,
                             PUBLIC_TESTNET_GENESIS_ID, PUBLIC_TESTNET_REWARD_ATOMS,
                             PUBLIC_TESTNET_TARGET, default_data_dir)


class PublicNetworkTests(unittest.TestCase):
    address = "11" * 32

    def mine(self, parent, tier=0, transactions=()):
        block = search(parent, encode_payload(self.address, tier, transactions),
                       target=PUBLIC_TESTNET_TARGET, attempts=1 << 20)
        self.assertIsNotNone(block)
        return block

    def test_rewards_and_network_isolation_survive_replay(self):
        for network, genesis in NETWORKS.items():
            self.assertNotEqual(genesis.header.block_id, PUBLIC_TESTNET_GENESIS_ID)
            self.assertNotEqual(default_data_dir(network), default_data_dir(PUBLIC_TESTNET))

        with TemporaryDirectory() as directory:
            path = Path(directory) / "blocks.sqlite3"
            store = BlockStore(path, genesis=PUBLIC_TESTNET_GENESIS)
            peer = store.restore()
            first_id = peer.add(self.mine(peer.genesis_id), persist=store.append)
            first_reward = Coin(self.address, PUBLIC_TESTNET_REWARD_ATOMS, 1 + MATURITY)
            self.assertEqual(peer.tip.state.coins[f"{first_id.hex()}:reward"], first_reward)
            peer.add(self.mine(first_id), persist=store.append)

            replayed = store.restore()
            self.assertEqual(replayed.tip, peer.tip)
            self.assertEqual(replayed.tip.state.issued, 2 * PUBLIC_TESTNET_REWARD_ATOMS)
            summary = account_summary(self.address, replayed.tip, network=PUBLIC_TESTNET)
            self.assertEqual(summary["immature_atoms"], PUBLIC_TESTNET_REWARD_ATOMS)
            self.assertEqual(summary["mature_next_block_atoms"], PUBLIC_TESTNET_REWARD_ATOMS)
            self.assertNotIn("spendable_next_block_atoms", summary)
            with self.assertRaisesRegex(ValueError, "different MAXSAVE network"):
                BlockStore(path, genesis=NETWORKS["discovery"])

    def test_rejects_wrong_difficulty_transfers_tier_and_overflow(self):
        chain = LedgerChain(genesis=PUBLIC_TESTNET_GENESIS)
        easy_block = search(chain.tip_id, encode_payload(self.address, 0, []))
        self.assertIsNotNone(easy_block)
        with self.assertRaisesRegex(ValueError, "unexpected target"):
            chain.add(easy_block)

        for options in ({"tier": 1}, {"transactions": [[]]}):
            with self.subTest(options=options):
                block = self.mine(chain.tip_id, **options)
                with self.assertRaisesRegex(ValueError, "zero reserved tier and no transfers"):
                    chain.add(block)
        self.assertEqual(chain.tip.height, 0)

        with patch("maxsave.ledger.PUBLIC_TESTNET_MAX_BLOCKS", 1):
            chain.add(self.mine(chain.tip_id))
            with self.assertRaisesRegex(ValueError, "height limit reached"):
                chain.add(self.mine(chain.tip_id))
            self.assertEqual(chain.tip.height, 1)

    def test_legacy_mining_cannot_write_public_testnet(self):
        with TemporaryDirectory() as directory:
            with patch("sys.stderr"), self.assertRaises(SystemExit) as error:
                main(["--network", PUBLIC_TESTNET, "--data-dir", directory, "mine", self.address])
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(list(Path(directory).iterdir()), [])
