import unittest

from reward_withholding_simulation import RARE, Result, evaluate, simulate


class RewardWithholdingTests(unittest.TestCase):
    def test_immediate_rare_only_discards_own_non_rare_block(self):
        result = evaluate([(True, 3), (True, RARE), (False, 3)], withhold=True)
        self.assertEqual(result, Result(3, 2, 2, 2, 1, 1, 1000))

    def test_delayed_rejection_keeps_previous_owner(self):
        discoveries = [(True, 0), (True, 3), (False, RARE),
                       (True, 3), (False, 3)]
        result = evaluate(discoveries, delayed=True, withhold=True)
        self.assertEqual(result, Result(5, 3, 4, 3, 1, 1, 1100))

    def test_delayed_start_and_end_have_no_extra_payouts(self):
        result = evaluate([(True, RARE)], delayed=True)
        self.assertEqual(result, Result(1, 1, 1, 0, 0, 0, 0))

    def test_repeatability(self):
        self.assertEqual(simulate(0.3, delayed=True, withhold=True, trials=100),
                         simulate(0.3, delayed=True, withhold=True, trials=100))

    def test_stationary_predictions(self):
        share = 0.30
        for delayed in (False, True):
            for withhold in (False, True):
                with self.subTest(delayed=delayed, withhold=withhold):
                    publication, reward, rare, attacker_rare = simulate(
                        share, delayed=delayed, withhold=withhold,
                    ).metrics()
                    exposure = share if delayed else 1.0
                    lost = exposure if withhold else 0.0
                    expected_publication = 1 - share * lost * 0.97
                    self.assertAlmostEqual(publication, expected_publication, delta=0.005)
                    self.assertAlmostEqual(reward, 3.96 - lost * 0.96, delta=0.20)
                    self.assertAlmostEqual(rare, 0.03 / expected_publication, delta=0.003)
                    self.assertAlmostEqual(attacker_rare, share, delta=0.02)


if __name__ == "__main__":
    unittest.main()
