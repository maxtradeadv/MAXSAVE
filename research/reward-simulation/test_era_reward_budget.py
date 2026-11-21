import unittest

from era_reward_budget import settle_branch
from four_year_emission import Era, schedule


class EraRewardBudgetTests(unittest.TestCase):
    def setUp(self):
        self.eras = (Era(4, 0, 2, 10), Era(8, 2, 4, 8))

    def test_rare_rewards_cannot_draw_future_height_budget(self):
        paid = settle_branch((0, 4, 4, 4, 4, 4), self.eras)
        self.assertEqual([entry.atoms for entry in paid], [5, 5, 4, 4])
        self.assertEqual(sum(entry.atoms for entry in paid), 18)

    def test_final_source_of_era_uses_commitment_era(self):
        paid = settle_branch((0, 0, 4, 4), self.eras)
        self.assertEqual([entry.atoms for entry in paid], [0, 10, 4])
        self.assertEqual(paid[1].source_height, 3)
        self.assertEqual(paid[1].era_end_year, 4)
        self.assertEqual(paid[2].era_end_year, 8)

    def test_unused_era_budget_does_not_roll_over(self):
        paid = settle_branch((0, 0, 0, 4, 0), self.eras)
        self.assertEqual([entry.atoms for entry in paid], [0, 0, 4, 0])
        self.assertEqual(paid[1].unlocked_unspent, 10)

    def test_reorg_replays_new_source_and_removes_orphaned_payouts(self):
        old = settle_branch((0, 0, 4, 4), self.eras)
        new = settle_branch((0, 0, 0, 4), self.eras)
        self.assertEqual(old[:1], new[:1])
        self.assertEqual([entry.atoms for entry in old], [0, 10, 4])
        self.assertEqual([entry.atoms for entry in new], [0, 0, 4])

    def test_real_schedule_prefix_conserves_unlocked_atoms(self):
        first = schedule(3, 4)[0]
        paid = settle_branch((0, 4, 0, 4, 1, 4), (first,))
        total = 0
        for entry in paid:
            total += entry.atoms
            unlocked = entry.commitment_height * first.budget_atoms // first.blocks
            self.assertEqual(total + entry.unlocked_unspent, unlocked)

    def test_invalid_tier_is_rejected(self):
        for tier in (True, -1, 5):
            with self.subTest(tier=tier), self.assertRaises(ValueError):
                settle_branch((0, tier), self.eras)


if __name__ == "__main__":
    unittest.main()
