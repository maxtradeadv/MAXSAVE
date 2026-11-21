import unittest

from era_carryover_comparison import measure
from era_reward_budget import settle_branch
from four_year_emission import Era


class EraCarryoverTests(unittest.TestCase):
    def test_carry_is_capped_and_can_fund_a_later_jackpot(self):
        eras = (Era(4, 0, 2, 100), Era(8, 2, 4, 40))
        tiers = (0, 0, 0, 4, 4)
        paid = settle_branch(tiers, eras, carry_bps=5000)
        self.assertEqual([row.atoms for row in paid], [0, 0, 40, 20])
        self.assertEqual([row.carried_atoms for row in paid], [0, 0, 20, 0])
        self.assertEqual(measure(tiers, eras, 5000).unissued_atoms, 80)
        self.assertEqual(measure(tiers, eras, 0).unissued_atoms, 100)

    def test_carry_cannot_create_value_during_replay(self):
        eras = (Era(4, 0, 1, 100), Era(8, 1, 2, 100), Era(12, 2, 3, 100))
        previous = settle_branch((0, 0, 0, 4), eras, carry_bps=10000)
        replay = settle_branch((0, 4, 0, 4), eras, carry_bps=10000)
        self.assertEqual(previous[-1].atoms, 200)
        self.assertEqual(replay[0].atoms + replay[-1].atoms, 300)
        self.assertEqual(replay[-1].unlocked_unspent, 0)

    def test_boundary_metric_uses_commitment_height(self):
        eras = (Era(4, 0, 2, 100), Era(8, 2, 4, 40))
        tiers = (0, 0, 4, 4, 4)
        result = measure(tiers, eras, 5000, boundary_window=1)
        self.assertEqual(result.boundary_atoms, 20)

    def test_invalid_carry(self):
        with self.assertRaises(ValueError):
            settle_branch((), (), carry_bps=-1)


if __name__ == "__main__":
    unittest.main()
