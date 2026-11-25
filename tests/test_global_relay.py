from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from maxsave.block_store import BlockStore
from maxsave.global_relay import handle, request, GENESIS
from maxsave.network import DISCOVERY_GENESIS
from maxsave.miner import mine_on_tip
from maxsave.wallet import Wallet


class RelayProtocolTests(unittest.TestCase):
    def test_bounded_catchup_and_duplicate(self):
        with TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            a.mkdir()
            b.mkdir()
            left, right = [BlockStore(p / "blocks.sqlite3", genesis=DISCOVERY_GENESIS)
                           for p in (a, b)]
            peer = left.restore()
            address = Wallet.generate().address
            for _ in range(10):
                mine_on_tip(peer, address, tier=0, persist=left.append)
            for expected in (8, 2):
                frames = list(handle(left, request(right.restore())))
                self.assertEqual(len(frames), expected)
                for frame in frames:
                    list(handle(right, frame))
                    list(handle(right, frame))
            self.assertEqual(right.restore().tip, left.restore().tip)
            self.assertEqual(list(handle(left, request(right.restore()))), [])
            with self.assertRaises(ValueError):
                list(handle(right, json.dumps({"genesis":"0"*64,"type":"want","locator":[GENESIS]})))
            with self.assertRaises(ValueError):
                list(handle(right, json.dumps({"genesis":GENESIS,"type":"block","data":"AAAA"})))
            self.assertEqual(right.restore().tip, left.restore().tip)
