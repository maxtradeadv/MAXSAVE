"""Verify portable testnet fixture data through the normal block validator."""
import json
from pathlib import Path
import unittest

from maxsave.core import Block
from maxsave.ledger import Coin
from maxsave.network import TESTNET_GENESIS
from maxsave.peer import LocalPeer


class ProtocolVectorTests(unittest.TestCase):
    def test_isolated_testnet_v1(self):
        path = Path(__file__).with_name("fixtures") / "isolated-testnet-v1.json"
        vector = json.loads(path.read_text(encoding="utf-8"))
        peer = LocalPeer(genesis=TESTNET_GENESIS)
        self.assertEqual(peer.genesis_id.hex(), vector["genesis"])
        for item in vector["blocks"]:
            wire = bytes.fromhex(item["wire"])
            block = Block.decode(wire)
            self.assertEqual(block.encode(), wire)
            self.assertEqual(block.header.block_id.hex(), item["id"])
            peer.add(block)
            self.assertEqual(peer.tip.height, item["height"])
            self.assertEqual(peer.tip.block, block)
        self.assertEqual(peer.tip.total_work, vector["total_work"])
        self.assertEqual(peer.tip.state.issued, vector["issued_atoms"])
        self.assertEqual(list(peer.tip.state.coins.values()),
                         [Coin(vector["reward_owner"], vector["issued_atoms"],
                               vector["unlock_height"])])
