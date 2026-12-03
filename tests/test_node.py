from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
from queue import Queue
import signal
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from maxsave.block_store import BlockStore
from maxsave.checkpoint import load_checkpoint
from maxsave.miner import mine_on_tip
from maxsave.peer import LocalPeer, send_block
from maxsave.wallet import Wallet


def node_command(path, mode="--checkpoint"):
    return [sys.executable, "-B", "-m", "maxsave.node", mode, str(path)]


@contextmanager
def starting_node(path, mode="--checkpoint"):
    child = subprocess.Popen(node_command(path, mode), stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
    ready = Queue()
    reader = Thread(target=lambda: ready.put(child.stdout.readline()), daemon=True)
    reader.start()
    try:
        yield child, json.loads(ready.get(timeout=10))
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)
        reader.join(timeout=10)
        child.stdout.close()
        child.stderr.close()


class NodeProcessTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "graceful POSIX signal delivery")
    def test_restarts_and_accepts_blocks_from_live_peer(self):
        miner = Wallet.generate()
        peer = LocalPeer()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint"
            with starting_node(path) as (node, ready):
                self.assertEqual((ready["event"], ready["height"]), ("ready", 0))
                mine_on_tip(peer, miner.address)
                mine_on_tip(peer, miner.address, tier=1)
                self.assertEqual(peer.send_active_branch(ready["port"]), 2)
                node.send_signal(signal.SIGTERM)
                output, errors = node.communicate(timeout=10)
                self.assertEqual(node.returncode, 0, errors)
                self.assertEqual(json.loads(output)["height"], 2)

            self.assertEqual(load_checkpoint(path).tip, peer.tip)
            mine_on_tip(peer, miner.address)
            with starting_node(path) as (node, ready):
                self.assertEqual((ready["event"], ready["height"]), ("ready", 2))
                self.assertEqual(ready["tip"], peer.active_blocks()[1].header.block_id.hex())
                self.assertEqual(peer.send_active_branch(ready["port"]), 1)
                node.send_signal(signal.SIGINT)
                output, errors = node.communicate(timeout=10)
                self.assertEqual(node.returncode, 0, errors)
                self.assertEqual(json.loads(output)["height"], 3)

            self.assertEqual(load_checkpoint(path).tip, peer.tip)

    def test_two_processes_recover_acknowledged_blocks_and_side_branch(self):
        miner, other = Wallet.generate(), Wallet.generate()
        common, fork = LocalPeer(), LocalPeer()
        first = mine_on_tip(common, miner.address)
        fork.add(first)
        old_tip = mine_on_tip(common, miner.address, tier=4)
        side = mine_on_tip(fork, other.address, tier=1)
        extension = mine_on_tip(fork, other.address)
        with TemporaryDirectory() as directory:
            first_path = Path(directory) / "first"
            second_path = Path(directory) / "second"
            with starting_node(first_path) as (node, ready), starting_node(second_path) as (_, live):
                for listener in (ready, live):
                    port = listener["port"]
                    for block in (first, old_tip, side):
                        self.assertTrue(send_block(port, block))
                node.kill()
                node.wait(timeout=10)
                self.assertTrue(send_block(live["port"], extension))

                with starting_node(first_path) as (_, restored):
                    self.assertEqual(restored["tip"], old_tip.header.block_id.hex())
                    # Only send the child. Its side-branch parent must have survived.
                    self.assertTrue(send_block(restored["port"], extension))
                    self.assertEqual(load_checkpoint(first_path).tip, fork.tip)
                    self.assertEqual(load_checkpoint(second_path).tip, fork.tip)

    def test_sqlite_process_restart_preserves_side_branch_and_incremental_sync(self):
        wallet = Wallet.generate()
        source, fork = LocalPeer(), LocalPeer()
        root = mine_on_tip(source, wallet.address)
        fork.add(root)
        mine_on_tip(source, wallet.address, tier=4)
        side = mine_on_tip(fork, wallet.address, tier=1)
        mine_on_tip(fork, wallet.address)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "blocks.sqlite3"
            with starting_node(path, "--store") as (node, ready):
                self.assertEqual(source.send_active_branch(ready["port"]), 2)
                self.assertTrue(send_block(ready["port"], side))
                node.kill()
                node.wait(timeout=10)
            with starting_node(path, "--store") as (_, ready):
                self.assertEqual(ready["tip"], source.tip.block.header.block_id.hex())
                self.assertEqual(fork.send_active_branch(ready["port"]), 1)
                self.assertEqual(fork.send_active_branch(ready["port"]), 0)
                restored = BlockStore(path).restore()
                self.assertEqual(restored.tip, fork.tip)
                self.assertEqual(len(restored.accepted_blocks()), 4)

    def test_sqlite_write_failure_leaves_block_retryable(self):
        peer = LocalPeer()
        block = mine_on_tip(peer, Wallet.generate().address)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "blocks.sqlite3"
            with starting_node(path, "--store") as (_, ready):
                with closing(sqlite3.connect(path)) as connection, connection:
                    connection.execute("""
                        CREATE TRIGGER reject_insert BEFORE INSERT ON blocks
                        BEGIN SELECT RAISE(ABORT, 'test failure'); END
                    """)
                self.assertFalse(send_block(ready["port"], block))
                self.assertEqual(BlockStore(path).restore().tip.height, 0)
                with closing(sqlite3.connect(path)) as connection, connection:
                    connection.execute("DROP TRIGGER reject_insert")
                self.assertTrue(send_block(ready["port"], block))
                self.assertEqual(BlockStore(path).restore().tip, peer.tip)

    def test_failed_checkpoint_rejects_block_and_retry_succeeds(self):
        peer = LocalPeer()
        block = mine_on_tip(peer, Wallet.generate().address)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "missing" / "checkpoint"
            with starting_node(path) as (_, ready):
                self.assertFalse(send_block(ready["port"], block))
                path.parent.mkdir()
                self.assertTrue(send_block(ready["port"], block))
                self.assertEqual(load_checkpoint(path).tip, peer.tip)

    def test_corrupt_checkpoint_prevents_startup_and_is_preserved(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint"
            path.write_bytes(b"broken")
            result = subprocess.run(node_command(path), capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn("Cannot load checkpoint", result.stderr)
            self.assertEqual(path.read_bytes(), b"broken")


if __name__ == "__main__":
    unittest.main()
