"""Balance snapshots must not hold up an independently committing miner."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from maxsave.block_store import BlockStore
from maxsave.miner import mine_on_tip
from maxsave.network import TESTNET_GENESIS
from maxsave.peer import LocalPeer
from maxsave.wallet import Wallet


class BlockStoreConcurrencyTests(unittest.TestCase):
    def test_restore_releases_read_lock_before_validating_snapshot(self):
        with TemporaryDirectory() as directory:
            store = BlockStore(Path(directory) / "blocks.sqlite3", genesis=TESTNET_GENESIS)
            miner = store.restore()
            address = Wallet.generate().address
            for _ in range(2):
                self.assertIsNotNone(mine_on_tip(miner, address, persist=store.append))
            expected_snapshot = miner.tip
            new_block = mine_on_tip(miner, address)
            self.assertIsNotNone(new_block)

            original_add = LocalPeer.add
            committed = False

            def add_block(peer, block):
                nonlocal committed
                if not committed:
                    with closing(sqlite3.connect(store.path, timeout=0)) as writer, writer:
                        writer.execute("INSERT INTO blocks(data) VALUES (?)", (new_block.encode(),))
                    committed = True
                return original_add(peer, block)

            with patch.object(LocalPeer, "add", add_block):
                self.assertEqual(store.restore().tip, expected_snapshot)
            self.assertTrue(committed)
            self.assertEqual(store.restore().tip, miner.tip)

    def test_cached_restore_only_replays_new_blocks_and_discards_writable_snapshot(self):
        with TemporaryDirectory() as directory:
            store = BlockStore(Path(directory) / "blocks.sqlite3", genesis=TESTNET_GENESIS)
            address = Wallet.generate().address
            miner = store.restore()
            self.assertIsNotNone(mine_on_tip(miner, address, persist=store.append))
            self.assertEqual(store.restore_cached().tip, miner.tip)
            self.assertIsNotNone(mine_on_tip(miner, address, persist=store.append))

            original_add = LocalPeer.add
            replayed = []

            def add_block(peer, block):
                replayed.append(block)
                return original_add(peer, block)

            with patch.object(LocalPeer, "add", add_block):
                self.assertEqual(store.restore_cached().tip, miner.tip)
                self.assertEqual(replayed, [miner.tip.block])

            writable = store.restore_cached(for_write=True)
            self.assertIsNotNone(mine_on_tip(writable, address))
            self.assertEqual(store.restore_cached().tip, miner.tip)

            with closing(sqlite3.connect(store.path)) as connection, connection:
                connection.execute("DELETE FROM blocks WHERE sequence = 2")
            self.assertEqual(store.restore_cached().tip.height, 1)

    def test_cached_restore_revalidates_when_an_earlier_row_changes(self):
        with TemporaryDirectory() as directory:
            store = BlockStore(Path(directory) / "blocks.sqlite3", genesis=TESTNET_GENESIS)
            miner = store.restore()
            address = Wallet.generate().address
            for _ in range(3):
                self.assertIsNotNone(mine_on_tip(miner, address, persist=store.append))
            self.assertEqual(store.restore_cached().tip, miner.tip)

            with closing(sqlite3.connect(store.path)) as connection, connection:
                connection.execute("UPDATE blocks SET data = ? WHERE sequence = 1", (b"invalid",))
            with self.assertRaises(ValueError):
                store.restore_cached()
