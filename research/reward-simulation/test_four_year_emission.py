from fractions import Fraction
import unittest

from capped_issuance import MAX_SUPPLY, TARGET_BLOCKS
from four_year_emission import Era, schedule


class FourYearEmissionTests(unittest.TestCase):
    def test_budget_and_boundaries_are_exact(self):
        for ratio in ((1, 2), (3, 4), (1, 1)):
            with self.subTest(ratio=ratio):
                eras = schedule(*ratio)
                self.assertEqual(len(eras), 25)
                self.assertEqual((eras[-2].end_year, eras[-1].end_year), (96, 99))
                self.assertEqual(eras[0].start_height, 0)
                self.assertEqual(eras[-1].end_height, TARGET_BLOCKS)
                self.assertEqual(sum(era.budget_atoms for era in eras), MAX_SUPPLY)
                for first, second in zip(eras, eras[1:]):
                    self.assertEqual(first.end_height, second.start_height)

    def test_halving_rate_and_final_era(self):
        first, second, *_, final = schedule()
        initial_rate = Fraction(first.budget_atoms, first.blocks)
        second_rate = Fraction(second.budget_atoms, second.blocks)
        final_rate = Fraction(final.budget_atoms, final.blocks)
        self.assertLess(abs(second_rate - initial_rate / 2), 1)
        self.assertLess(abs(final_rate - initial_rate / (1 << 24)), 1)
        self.assertGreater(final_rate, 0)

    def test_remainder_distribution_and_exclusive_start(self):
        era = Era(4, 10, 13, 5)
        self.assertEqual([era.scheduled_atoms(height) for height in (11, 12, 13)],
                         [1, 2, 2])
        for height in (10, 14):
            with self.assertRaises(ValueError):
                era.scheduled_atoms(height)


if __name__ == "__main__":
    unittest.main()
