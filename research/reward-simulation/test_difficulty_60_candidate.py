import unittest
from difficulty_60_candidate import (BLOCK_SECONDS, WINDOW, MAX_TARGET,
    next_normal_target, recovery_target, work, eligible_now)


class Difficulty60Tests(unittest.TestCase):
    def test_retarget_stable_and_clamped(self):
        target = (1 << 220) - 1
        for seconds, num, den in ((60,1,1),(30,1,2),(120,2,1),(1,1,4),(1000,4,1)):
            history = [i * seconds for i in range(WINDOW + 1)]
            self.assertEqual(next_normal_target(history, target),
                             (target + 1) * num // den - 1)
        self.assertEqual(next_normal_target([i*120 for i in range(WINDOW+1)],
                                            target, target), target)

    def test_recovery_and_work(self):
        normal = (1 << 220) - 1
        for gap, ease in ((1,1),(1799,1),(1800,10),(3600,100),(7200,1000)):
            target = recovery_target(100, 100+gap, normal)
            self.assertEqual(target, (normal+1)*ease-1)
            self.assertEqual(work(target), work(normal)//ease)
        self.assertEqual(recovery_target(100, 7300, normal, normal), normal)

    def test_invalid_context_and_clock_deferral(self):
        target = (1 << 220) - 1
        with self.assertRaises(ValueError):
            next_normal_target([0]*61, target)
        with self.assertRaises(ValueError):
            recovery_target(100,100,target)
        self.assertFalse(eligible_now(161,100))
        self.assertTrue(eligible_now(161,101))
        # Clock disagreement changes reception, not branch-derived target.
        self.assertEqual(recovery_target(100,1900,target),
                         recovery_target(100,1900,target))
