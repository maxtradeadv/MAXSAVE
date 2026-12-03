import unittest

from maxsave.miner import mine_on_tip
from maxsave.peer import LocalPeer
from maxsave.wallet import Wallet


class SignedReorgTests(unittest.TestCase):
    def test_only_winning_branch_spend_survives(self):
        miner, alice, bob = (Wallet.generate() for _ in range(3))
        old, new = LocalPeer(), LocalPeer()
        for tier in (0, 1, 0):
            new.add(mine_on_tip(old, miner.address, tier))

        spend_old = miner.transfer(old.tip, alice.address, 1)
        spend_new = miner.transfer(new.tip, bob.address, 2)
        self.assertEqual(spend_old[0], spend_new[0])
        mine_on_tip(old, miner.address, transactions=[spend_old])
        mine_on_tip(new, miner.address, transactions=[spend_new])
        mine_on_tip(new, miner.address)

        with old.listen() as port:
            self.assertEqual(new.send_active_branch(port), 2)
        self.assertEqual(old.tip, new.tip)
        self.assertEqual(alice.balance(old.tip).spendable_next_block, 0)
        self.assertEqual(bob.balance(old.tip).spendable_next_block, 2)
        self.assertEqual(sum(coin.atoms for coin in old.tip.state.coins.values()),
                         old.tip.state.issued)
        with self.assertRaisesRegex(ValueError, "spent"):
            mine_on_tip(old, miner.address, transactions=[spend_old])


if __name__ == "__main__":
    unittest.main()
