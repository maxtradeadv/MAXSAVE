from fractions import Fraction
import unittest
from emission_feasibility import expected_reward, era_feasible, TIERS
from capped_issuance import ATOMS_PER_MSV, MAX_SUPPLY, TARGET_BLOCKS
from four_year_emission import schedule


class EmissionFeasibilityTests(unittest.TestCase):
    def test_existing_lottery_mean(self):
        self.assertEqual(expected_reward(), Fraction(3802648677, 10))
        self.assertLess(expected_reward() * TARGET_BLOCKS, MAX_SUPPLY)
        self.assertLess(MAX_SUPPLY - expected_reward() * TARGET_BLOCKS, ATOMS_PER_MSV)

    def test_geometric_curves_exceed_capacity(self):
        for ratio in ((1, 2), (3, 4)):
            first = schedule(*ratio)[0]
            self.assertGreater(first.budget_atoms, first.blocks * TIERS[-1])
            self.assertFalse(era_feasible(*ratio))
        self.assertTrue(era_feasible(1, 1))
