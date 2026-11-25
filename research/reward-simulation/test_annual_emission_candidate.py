from collections import Counter
import unittest
from capped_issuance import MAX_SUPPLY, ATOMS_PER_MSV
from annual_emission_candidate import (schedule, expected_atoms, tier_for_bucket,
    replay, AnnualEra, TARGET_BLOCKS, PROBABILITIES)


class AnnualEmissionTests(unittest.TestCase):
    def test_exact_budget_and_schedule(self):
        rows = schedule()
        self.assertEqual(len(rows), 99)
        self.assertEqual(TARGET_BLOCKS, 52_068_970)
        self.assertEqual(sum(e.blocks for e in rows), TARGET_BLOCKS)
        self.assertEqual(sum(e.budget for e in rows), MAX_SUPPLY)
        self.assertEqual(rows[0].tiers, (0, 253128235, 506256471, 759384706, 1518769413))
        self.assertEqual(rows[-1].tiers, (0, 34953929, 69907859, 104861789, 209723578))
        for a, b in zip(rows, rows[1:]):
            self.assertEqual(a.end, b.start)
            self.assertTrue(all(x > y for x, y in zip(a.tiers[1:], b.tiers[1:])))
            for x, y in zip(a.tiers[1:], b.tiers[1:]):
                self.assertLess(abs(50*y - 49*x), 50)
        expected = sum(expected_atoms(e) * e.blocks for e in rows)
        self.assertLessEqual(expected, MAX_SUPPLY)
        self.assertLess(MAX_SUPPLY - expected, ATOMS_PER_MSV)

    def test_bucket_distribution(self):
        counts = Counter(tier_for_bucket(i) for i in range(100))
        self.assertEqual(tuple(counts[i] for i in range(5)), PROBABILITIES)
        for x in (-1, 100, True, 1.5):
            with self.assertRaises(ValueError):
                tier_for_bucket(x)

    def test_delayed_boundary_carry_and_final_settlement(self):
        eras = (AnnualEra(1, 0, 2, 10, (0, 2, 4, 6, 12)),
                AnnualEra(2, 2, 4, 8, (0, 1, 2, 3, 6)))
        self.assertEqual(list(replay([4, 0, 4, 4, 4, 4], eras)), [0, 0, 10, 4, 4, 0])
        self.assertEqual(list(replay([4, 0, 0, 4, 4, 4], eras)), [0, 0, 0, 6, 6, 0])
        self.assertEqual(sum(replay([0]*6, eras)), 0)
