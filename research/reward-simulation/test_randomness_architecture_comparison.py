import unittest

from randomness_architecture_comparison import (
    ARCHITECTURES, compare, expected_probabilities, tier_index,
)
from simulate import CLASSES


class RandomnessArchitectureTests(unittest.TestCase):
    def test_boundaries_assign_rolls_to_correct_tiers(self):
        for roll, expected in [(0.0, 0), (0.40, 1), (0.70, 2),
                               (0.90, 3), (0.97, 4), (0.999, 4)]:
            with self.subTest(roll=roll):
                self.assertEqual(tier_index(roll), expected)

    def test_analytical_probabilities(self):
        for actual, (_, probability, _) in zip(expected_probabilities(1), CLASSES):
            self.assertAlmostEqual(actual, probability)
        for draws in (2, 10, 100):
            probabilities = expected_probabilities(draws)
            self.assertAlmostEqual(sum(probabilities), 1.0)
            self.assertAlmostEqual(probabilities[-1], 1 - 0.97 ** draws)

    def test_same_seed_repeats_results(self):
        self.assertEqual(
            compare(trials=25, seed=7, candidate_counts=(1, 10)),
            compare(trials=25, seed=7, candidate_counts=(10, 1)),
        )

    def test_sampling_matches_theory_and_only_header_gains_from_selection(self):
        trials = 20_000
        header, delayed, fixed = ARCHITECTURES
        results = compare(trials=trials, candidate_counts=(1, 10, 100))
        for budget, architectures in results.items():
            for name, counts in architectures.items():
                with self.subTest(budget=budget, architecture=name):
                    self.assertEqual(sum(counts), trials)
                    draws = budget if name == header else 1
                    for count, expected in zip(counts, expected_probabilities(draws)):
                        self.assertAlmostEqual(count / trials, expected, delta=0.012)
            self.assertEqual(architectures[delayed], results[1][delayed])
            self.assertEqual(architectures[fixed], results[1][fixed])
        self.assertLess(results[1][header][-1], results[10][header][-1])
        self.assertLess(results[10][header][-1], results[100][header][-1])

    def test_invalid_budgets_and_trial_counts(self):
        for trials, budgets in [(0, (1,)), (1, ()), (1, (0, 1))]:
            with self.subTest(trials=trials, budgets=budgets):
                with self.assertRaises(ValueError):
                    compare(trials=trials, candidate_counts=budgets)


if __name__ == "__main__":
    unittest.main()
