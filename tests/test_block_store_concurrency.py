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

    def test_miner_can_commit_during_an_open_read_transaction(self):
        with TemporaryDirectory() as directory:
            store = BlockStore(Path(directory) / "blocks.sqlite3", genesis=TESTNET_GENESIS)
            store.enable_concurrent_reads()
            miner = store.restore()
            address = Wallet.generate().address
            mine_on_tip(miner, address, persist=store.append)

            with closing(sqlite3.connect(store.path)) as reader:
                reader.execute("BEGIN")
                self.assertEqual(reader.execute("SELECT COUNT(*) FROM blocks").fetchone(), (1,))
                latest = mine_on_tip(miner, address, persist=store.append)
                self.assertIsNotNone(latest)
                self.assertEqual(reader.execute("SELECT COUNT(*) FROM blocks").fetchone(), (1,))

            self.assertEqual(store.restore().tip.block, latest)
