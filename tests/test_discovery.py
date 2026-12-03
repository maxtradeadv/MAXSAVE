"""Validate the Discovery profile independently of existing trial balances."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from maxsave.block_store import BlockStore
from maxsave.core import Entry
from maxsave.ledger import CAP, TARGET_BLOCKS, Coin, LedgerChain, LedgerState, encode_payload
from maxsave.local import mine_saved
from maxsave.miner import mine_on_tip, search
from maxsave.network import DISCOVERY_GENESIS, TESTNET_GENESIS, default_data_dir
from maxsave.peer import LocalPeer


class DiscoveryTests(unittest.TestCase):
    address = "11" * 32  # Public fixture bytes only.
    amounts = {"Empty": 0, "Dust": 574_449_559, "Small": 690_000_000,
               "Large": 699_000_000, "Unique Nugget": 700_000_000}

    def test_discovery_miner_emits_all_tiers_and_replay_validates_rewards(self):
        with TemporaryDirectory() as directory:
            store = BlockStore(Path(directory) / "blocks.sqlite3", genesis=DISCOVERY_GENESIS)
            peer = store.restore()
            self.assertNotIn("settled_reward", mine_saved(peer, store, self.address))
            self.assertEqual(peer.tip.state.issued, 0)

            seen = {}
            for _ in range(150):
                result = mine_saved(peer, store, self.address)
                payout = result["settled_reward"]
                seen[payout["tier"]] = payout["atoms"]
                if payout["atoms"]:
                    self.assertEqual(peer.tip.state.coins[f"{result['block']}:reward"],
                                     Coin(self.address, payout["atoms"], result["height"] + 2))
            self.assertEqual(seen, self.amounts)
            self.assertEqual(store.restore().tip, peer.tip)

    def test_discovery_rejects_caller_tier_and_preserves_existing_testnet(self):
        self.assertNotEqual(default_data_dir("testnet"), default_data_dir("discovery"))
        with TemporaryDirectory() as directory:
            store = BlockStore(Path(directory) / "old.sqlite3", genesis=TESTNET_GENESIS)
            legacy = store.restore()
            for _ in range(4):
                self.assertIsNotNone(mine_on_tip(legacy, self.address, tier=1, persist=store.append))
            old_tip = legacy.tip
            with self.assertRaisesRegex(ValueError, "different MAXSAVE network"):
                BlockStore(store.path, genesis=DISCOVERY_GENESIS)
            self.assertEqual(store.restore().tip, old_tip)
            self.assertEqual(old_tip.state.issued, 57_615_888)

            peer = LocalPeer(genesis=DISCOVERY_GENESIS)
            block = search(peer.genesis_id, encode_payload(self.address, 4, []))
            self.assertIsNotNone(block)
            with self.assertRaisesRegex(ValueError, "reserved tier field"):
                peer.add(block)
            self.assertEqual(peer.tip.height, 0)

    def test_last_commitment_settles_and_cap_still_applies(self):
        chain = LedgerChain(genesis=DISCOVERY_GENESIS)
        block = search(chain.tip_id, encode_payload(self.address, 0, []))
        self.assertIsNotNone(block)
        # Find a fixture source with a nonzero payout.
        from maxsave.ledger import discovery_tier

        while discovery_tier(block.header.block_id)[1] == 0:
            block = search(chain.tip_id, block.payload, start=block.header.nonce + 1)
            self.assertIsNotNone(block)
        state = LedgerState(CAP - 1, {}, self.address)
        final = chain._next_state(Entry(chain.tip.block, TARGET_BLOCKS, 0, state),
                                  block, block.header.block_id)
        self.assertEqual(final.issued, CAP)
        self.assertEqual(next(iter(final.coins.values())).atoms, 1)
        expired = chain._next_state(Entry(chain.tip.block, TARGET_BLOCKS + 1, 0, state),
                                    block, block.header.block_id)
        self.assertEqual(expired, state)
