import unittest

from capped_issuance import MAX_SUPPLY, TARGET_BLOCKS
from four_year_emission import schedule
from repeated_recovery import CYCLES, NORMAL_WORK, POLICIES, scheduled_issuance, simulate


class RepeatedRecoveryTests(unittest.TestCase):
    def test_no_hashpower_cannot_produce_blocks(self):
        result = simulate(((9000, 0),), POLICIES[3][1], 2, 6)
        self.assertEqual((result.blocks, result.work, result.longest_gap), (0, 0, 9000))

    def test_constant_target_work_matches_block_count(self):
        _, stages, harden = POLICIES[0]
        result = simulate(CYCLES, stages, harden, 6)
        self.assertGreater(result.blocks, 0)
        self.assertEqual(result.work, result.blocks * NORMAL_WORK)

    def test_staged_policy_is_repeatable_and_earns_less_work_per_block(self):
        _, stages, harden = POLICIES[3]
        result = simulate(CYCLES, stages, harden, 6)
        self.assertEqual(result, simulate(CYCLES, stages, harden, 6))
        self.assertGreater(result.low_power_blocks, 0)
        self.assertLess(result.work, result.blocks * NORMAL_WORK)

    def test_scheduled_budget_crosses_era_boundaries_and_stops_at_cap(self):
        eras = schedule(3, 4)
        first, second = eras[:2]
        self.assertEqual(scheduled_issuance(first.end_height, eras), first.budget_atoms)
        self.assertEqual(scheduled_issuance(second.end_height, eras),
                         first.budget_atoms + second.budget_atoms)
        self.assertEqual(scheduled_issuance(TARGET_BLOCKS + 1, eras), MAX_SUPPLY)


if __name__ == "__main__":
    unittest.main()
