import unittest

from single_miner_recovery import recovery_quantile
from staged_difficulty_recovery import FIXED, STAGED, quantile


class StagedRecoveryTests(unittest.TestCase):
    def test_fixed_schedule_matches_closed_form(self):
        for share in (1, .01, .0001):
            when, _ = quantile(share, .95, FIXED)
            self.assertAlmostEqual(when, recovery_quantile(share, .95, 1800, 1000))

    def test_staged_rule_recovers_at_lower_ease_for_moderate_drop(self):
        when, ease = quantile(.01, .95, STAGED)
        self.assertGreater(when, quantile(.01, .95, FIXED)[0])
        self.assertLess(when, 7200)
        self.assertEqual(ease, 100)

    def test_severe_drop_reaches_final_stage(self):
        when, ease = quantile(.0001, .95, STAGED)
        self.assertGreater(when, 7200)
        self.assertEqual(ease, 1000)

    def test_invalid_schedules(self):
        for stages in ((), ((0, 2),), ((0, 1), (0, 2)), ((0, 1), (5, .5))):
            with self.subTest(stages=stages), self.assertRaises(ValueError):
                quantile(.01, .95, stages)


if __name__ == "__main__":
    unittest.main()
