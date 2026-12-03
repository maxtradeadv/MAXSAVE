import unittest

from recovery_clock import MAX_TARGET, block_work, eligible_now, recovery_target


class RecoveryClockTests(unittest.TestCase):
    def test_stage_boundaries_and_work(self):
        normal = (1 << 240) - 1
        for gap, multiplier in ((1799, 1), (1800, 10), (3599, 10),
                                (3600, 100), (7199, 100), (7200, 1000)):
            with self.subTest(gap=gap):
                target = recovery_target(100, 100 + gap, normal)
                self.assertEqual(target + 1, (normal + 1) * multiplier)
                self.assertEqual(block_work(target), block_work(normal) // multiplier)
        with self.assertRaises(ValueError):
            recovery_target(100, 100, normal)

    def test_clock_disagreement_is_temporary_and_target_is_unchanged(self):
        candidate = 7300
        normal = (1 << 240) - 1
        target = recovery_target(100, candidate, normal)
        self.assertFalse(eligible_now(candidate, 7239))
        self.assertTrue(eligible_now(candidate, 7240))
        self.assertTrue(eligible_now(candidate, 7300))
        self.assertEqual(recovery_target(100, candidate, normal), target)

    def test_earliest_clock_acceptance_and_max_target(self):
        self.assertFalse(eligible_now(1800, 1739))
        self.assertTrue(eligible_now(1800, 1740))
        self.assertEqual(recovery_target(0, 1800, MAX_TARGET), MAX_TARGET)

    def test_taller_low_work_suffix_does_not_outrank_normal_block(self):
        normal = (1 << 240) - 1
        recovery = recovery_target(0, 7200, normal)
        self.assertLess(999 * block_work(recovery), block_work(normal))


if __name__ == "__main__":
    unittest.main()
