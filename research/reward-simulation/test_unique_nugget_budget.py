from fractions import Fraction
import unittest

from capped_issuance import ATOMS_PER_MSV, MAX_SUPPLY, TARGET_BLOCKS
from four_year_emission import schedule
from unique_nugget_budget import (
    NUGGET_ATOMS, OLD_PROBABILITY, TIERS, allocate, historical_mean_atoms,
)


class NuggetBudgetTests(unittest.TestCase):
    def test_scales_each_historical_raw_tier_to_seven_percent(self):
        historical_tenths = (0, 2, 10, 100, 1000)
        self.assertEqual(tuple(atoms * 1000 for _, atoms in TIERS),
                         tuple(raw * 7 * ATOMS_PER_MSV for raw in historical_tenths))
        self.assertEqual(NUGGET_ATOMS, 7 * ATOMS_PER_MSV)
        self.assertEqual(historical_mean_atoms(), 27_720_000)

    def test_old_rate_leaves_too_little_for_other_tiers_in_late_eras(self):
        self.assertEqual(OLD_PROBABILITY * TARGET_BLOCKS * NUGGET_ATOMS,
                         546_724_185 * (ATOMS_PER_MSV // 100))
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
        self.assertEqual(allocate(schedule(3, 4)[-1]).awards, 665)


    def test_realized_rate_cannot_exceed_one_prize_per_block(self):
        budget = allocate(schedule(1, 2)[0])
        self.assertGreater(budget.awards, budget.blocks)
        self.assertEqual(budget.max_award_rate, 1)
