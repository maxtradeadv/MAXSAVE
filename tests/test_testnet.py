from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from maxsave.checkpoint import load_checkpoint, save_checkpoint
from maxsave.miner import mine_on_tip
from maxsave.peer import LocalPeer
from maxsave.testnet import run
from maxsave.wallet import Wallet


class LocalTestnetTests(unittest.TestCase):
    def test_partition_rejoin_replay_and_wallet_transfer(self):
        with TemporaryDirectory() as directory:
            self.assertEqual(run(Path(directory) / "checkpoint"), (4, 1))

    def test_checkpoint_rejects_corruption_and_trailing_bytes(self):
        peer = LocalPeer()
        mine_on_tip(peer, Wallet.generate().address)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint"
            save_checkpoint(peer, path)
            data = path.read_bytes()
            corrupted = data[:-1] + bytes([data[-1] ^ 1])
            for invalid in (data[:-1], corrupted, data + b"x", b"x" + data[1:]):
                with self.subTest(length=len(invalid)):
                    path.write_bytes(invalid)
                    with self.assertRaises(ValueError):
                        load_checkpoint(path)
            save_checkpoint(peer, path)
            self.assertEqual(load_checkpoint(path).tip, peer.tip)


    def test_failed_checkpoint_replace_preserves_previous_file(self):
        peer = LocalPeer()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint"
            save_checkpoint(peer, path)
            old = path.read_bytes()
            mine_on_tip(peer, Wallet.generate().address)
            with patch.object(Path, "replace", side_effect=OSError("replace failed")):
                with self.assertRaisesRegex(OSError, "replace failed"):
                    save_checkpoint(peer, path)
            self.assertEqual(path.read_bytes(), old)
            self.assertEqual(list(path.parent.iterdir()), [path])


if __name__ == "__main__":
    unittest.main()
