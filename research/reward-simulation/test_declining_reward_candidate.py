import unittest
from capped_issuance import MAX_SUPPLY, TARGET_BLOCKS, ATOMS_PER_MSV
from emission_feasibility import expected_reward
from declining_reward_candidate import candidate, expected_total, NUGGET


class DecliningRewardTests(unittest.TestCase):
    def test_candidate_order_and_decline(self):
        rows = candidate()
        self.assertEqual(len(rows), 25)
        self.assertEqual(sum(e.budget_atoms for e, _ in rows), MAX_SUPPLY)
        self.assertEqual(sum(e.blocks for e, _ in rows), TARGET_BLOCKS)
        for e, tiers in rows:
            self.assertEqual(tiers[0], 0)
            self.assertEqual(tiers[-1], NUGGET)
            self.assertTrue(all(a < b for a, b in zip(tiers, tiers[1:])))
            self.assertLessEqual(expected_reward(tiers) * e.blocks, e.budget_atoms)
        for (_, a), (_, b) in zip(rows, rows[1:]):
            self.assertTrue(all(x > y for x, y in zip(a[1:4], b[1:4])))
            self.assertGreater(expected_reward(a), expected_reward(b))
        self.assertGreater(MAX_SUPPLY, expected_total(rows))
        self.assertLess(MAX_SUPPLY - expected_total(rows), ATOMS_PER_MSV)

    def test_infeasible_reductions(self):
        for ratio in ((1, 2), (3, 4), (99, 100)):
            with self.subTest(ratio=ratio), self.assertRaises(ValueError):
                candidate(*ratio)
