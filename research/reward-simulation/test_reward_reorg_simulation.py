from dataclasses import replace
import random
import unittest

from reward_reorg_simulation import Block, Payout, RewardLedger, example_branches
from reward_withholding_simulation import REWARD_TENTHS


class RewardReorgTests(unittest.TestCase):
    def test_reorg_replaces_shared_commitment_source_and_removes_orphan(self):
        old, new = example_branches()
        ledger = RewardLedger()
        ledger.activate(old)
        self.assertEqual(ledger.balances, {"Alice": 1000, "Bob": 100})
        ledger.activate(new)
        self.assertEqual(ledger.payouts, {
            "root": Payout("new-1", "Alice", 2),
            "new-1": Payout("new-2", "Carol", 1000),
        })
        self.assertEqual(ledger.balances, {"Alice": 2, "Carol": 1000})
        self.assertEqual(ledger.pending, new[-1])

    def test_switch_back_and_repeat_tip_without_double_payment(self):
        old, new = example_branches()
        ledger = RewardLedger()
        ledger.activate(old)
        expected = ledger.payouts
        for branch in (new, old, old):
            ledger.activate(branch)
        self.assertEqual(ledger.payouts, expected)
        self.assertEqual(ledger.balances, {"Alice": 1000, "Bob": 100})

    def test_truncate_and_clear(self):
        old, _ = example_branches()
        ledger = RewardLedger()
        ledger.activate(old)
        ledger.activate(old[:1])
        self.assertEqual(ledger.payouts, {})
        self.assertEqual(ledger.pending, old[0])
        ledger.activate(())
        self.assertEqual(ledger.balances, {})
        self.assertIsNone(ledger.pending)

    def test_zero_payout_is_recorded_once(self):
        old, _ = example_branches()
        branch = (old[0], replace(old[1], source_tier=0))
        ledger = RewardLedger()
        ledger.activate(branch)
        ledger.activate(branch)
        self.assertEqual(ledger.payouts, {"root": Payout("old-1", "Alice", 0)})
        self.assertEqual(ledger.balances, {})

    def test_invalid_branch_leaves_state_unchanged(self):
        old, new = example_branches()
        ledger = RewardLedger()
        ledger.activate(old)
        ledger.activate(new)
        expected = ledger.payouts
        for invalid in (
            (new[0], replace(old[1], miner="changed")),
            (new[0], replace(new[1], parent_id="missing")),
            (new[0], Block("root", "root", "Frank", 0)),
            (new[0], Block("bad", "root", "Frank", 5)),
            (new[0], Block("bad", "root", "Frank", 1.5)),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ledger.activate(invalid)
            self.assertEqual(ledger.payouts, expected)
            self.assertEqual(ledger.pending, new[-1])

    def test_seeded_branch_switches_match_clean_replay(self):
        rng = random.Random(20261121)
        ledger = RewardLedger()
        paths = [()]
        for case in range(200):
            previous = rng.choice(paths)
            branch = previous[:rng.randrange(len(previous) + 1)]
            for offset in range(rng.randrange(5)):
                parent = branch[-1].block_id if branch else None
                block = Block(f"{case}-{offset}", parent, rng.choice("ABC"), rng.randrange(5))
                branch += (block,)
            paths.append(branch)
            ledger.activate(branch)
            expected = {
                block.block_id: Payout(child.block_id, block.miner, REWARD_TENTHS[child.source_tier])
                for block, child in zip(branch, branch[1:])
            }
            self.assertEqual(ledger.payouts, expected)
            self.assertEqual(ledger.pending, branch[-1] if branch else None)


if __name__ == "__main__":
    unittest.main()
