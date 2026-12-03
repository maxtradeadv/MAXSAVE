import math
import unittest

from single_miner_recovery import blocks_to_match, eased_block_interval, recovery_quantile


class RecoveryTests(unittest.TestCase):
    def test_no_easing_matches_exponential(self):
        expected = -math.log(0.05) * 120 / 0.0001
        self.assertAlmostEqual(recovery_quantile(0.0001, 0.95, 1800, 1), expected)

    def test_wait_before_step_is_unchanged(self):
        self.assertEqual(recovery_quantile(1, 0.5, 1800, 1000),
                         recovery_quantile(1, 0.5, 0, 1))

    def test_hazard_reaches_quantile_after_step(self):
        share = 0.0001
        wait = recovery_quantile(share, 0.95, 1800, 1000)
        self.assertGreater(wait, 1800)
        self.assertAlmostEqual((1800 + (wait - 1800) * 1000) * share / 120,
                               -math.log(0.05))
        self.assertEqual(blocks_to_match(2, 1000), 2000)

    def test_eased_target_must_not_be_held_through_hashrate_recovery(self):
        self.assertEqual(eased_block_interval(0.0001, 1000), 1200)
        self.assertEqual(eased_block_interval(0.01, 1000), 12)
        self.assertEqual(eased_block_interval(1, 1000), 0.12)

    def test_invalid_inputs(self):
        for args in [(0, .95, 0, 1), (1, 1, 0, 1), (1, .95, -1, 1),
                     (1, .95, 0, 0), (1, .95, 0, math.inf)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                recovery_quantile(*args)


if __name__ == "__main__":
    unittest.main()
