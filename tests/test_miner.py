import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from maxsave.core import GENESIS, MAX_TARGET
from maxsave.ledger import encode_payload
from maxsave.miner import NONCE_SPACE, mine_on_tip, search
from maxsave.peer import LocalPeer
from test_core import candidate
from test_ledger import owner, signed_spend


class MinerTests(unittest.TestCase):
    def test_nonce_window_success_and_exhaustion(self):
        root = GENESIS.header.block_id
        payload = b"window"
        self.assertEqual(search(root, payload, MAX_TARGET, start=NONCE_SPACE - 1,
                                attempts=1).header.nonce, NONCE_SPACE - 1)
        self.assertIsNone(search(root, payload, target=1, start=0, attempts=2))
        for start, attempts in ((-1, 1), (0, 0), (NONCE_SPACE - 1, 2), (True, 1)):
            with self.subTest(start=start, attempts=attempts), self.assertRaises(ValueError):
                search(root, payload, start=start, attempts=attempts)

    def test_stale_submission_does_not_change_tip(self):
        peer = LocalPeer()
        miner = owner(Ed25519PrivateKey.generate())
        root = peer.tip.block.header.block_id
        stale = candidate(root, encode_payload(miner, 1, []))
        current = mine_on_tip(peer, miner)
        with self.assertRaisesRegex(ValueError, "stale"):
            peer.add_on_tip(stale)
        self.assertEqual(peer.tip.block, current)

    def test_mine_relay_mature_and_spend(self):
        source, receiver = LocalPeer(), LocalPeer()
        key = Ed25519PrivateKey.generate()
        coin_owner = owner(key)
        payee = owner(Ed25519PrivateKey.generate())

        mine_on_tip(source, coin_owner)
        reward_source = mine_on_tip(source, coin_owner, tier=4)
        reward_id = f"{reward_source.header.block_id.hex()}:reward"
        coin = source.tip.state.coins[reward_id]
        spend = signed_spend(key, reward_id, [[payee, coin.atoms]])
        with self.assertRaisesRegex(ValueError, "immature"):
            mine_on_tip(source, coin_owner, transactions=[spend])

        with receiver.listen() as port:
            self.assertEqual(source.send_active_branch(port), 2)
            self.assertEqual(receiver.tip.state.coins[reward_id], coin)
            mine_on_tip(source, coin_owner)
            block = mine_on_tip(source, coin_owner, transactions=[spend])
            self.assertEqual(source.send_active_branch(port), 4)

        self.assertEqual(receiver.tip, source.tip)
        self.assertEqual(receiver.tip.block, block)
        self.assertEqual(receiver.tip.height, coin.unlock_height)
        self.assertNotIn(reward_id, receiver.tip.state.coins)
        self.assertEqual([out.owner for out in receiver.tip.state.coins.values()], [payee])


if __name__ == "__main__":
    unittest.main()
