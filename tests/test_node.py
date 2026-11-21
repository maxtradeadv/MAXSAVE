from contextlib import contextmanager
import json
import os
from pathlib import Path
from queue import Queue
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from maxsave.checkpoint import load_checkpoint
from maxsave.miner import mine_on_tip
from maxsave.peer import LocalPeer
from maxsave.wallet import Wallet


def node_command(path):
    return [sys.executable, "-B", "-m", "maxsave.node", "--checkpoint", str(path)]


@contextmanager
def starting_node(path):
    child = subprocess.Popen(node_command(path), stdout=subprocess.PIPE,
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
                self.assertEqual(peer.send_active_branch(ready["port"]), 3)
                node.send_signal(signal.SIGINT)
                output, errors = node.communicate(timeout=10)
                self.assertEqual(node.returncode, 0, errors)
                self.assertEqual(json.loads(output)["height"], 3)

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
