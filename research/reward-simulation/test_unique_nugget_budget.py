from fractions import Fraction
import unittest

from capped_issuance import ATOMS_PER_MSV, MAX_SUPPLY, TARGET_BLOCKS
from four_year_emission import schedule
from unique_nugget_budget import NUGGET_ATOMS, OLD_PROBABILITY, allocate


class NuggetBudgetTests(unittest.TestCase):
    def test_old_rate_leaves_too_little_for_other_tiers_in_late_eras(self):
        self.assertEqual(OLD_PROBABILITY * TARGET_BLOCKS * NUGGET_ATOMS,
                         78_103_455 * ATOMS_PER_MSV)
        for ratio in ((3, 4), (1, 2)):
            last = schedule(*ratio)[-1]
            self.assertGreater(last.blocks * OLD_PROBABILITY * NUGGET_ATOMS, last.budget_atoms)

    def test_preserves_every_era_budget_with_whole_prizes(self):
        for ratio in ((3, 4), (1, 2)):
            eras = schedule(*ratio)
            allocations = [allocate(era) for era in eras]
            for era, budget in zip(eras, allocations):
                prize_atoms = budget.awards * NUGGET_ATOMS
                self.assertLessEqual(prize_atoms, Fraction(era.budget_atoms, 4))
                self.assertGreater(prize_atoms + NUGGET_ATOMS, Fraction(era.budget_atoms, 4))
                self.assertEqual(prize_atoms + budget.other_atoms, era.budget_atoms)
            self.assertEqual(sum(item.other_atoms + item.awards * NUGGET_ATOMS
                                 for item in allocations), MAX_SUPPLY)
        self.assertEqual(allocate(schedule(1, 2)[-1]).awards, 0)
