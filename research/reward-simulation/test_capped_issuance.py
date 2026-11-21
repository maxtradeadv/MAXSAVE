from fractions import Fraction
import unittest

from capped_issuance import (
    ATOMS_PER_MSV, MAX_SUPPLY, TARGET_BLOCKS, calibrated_atoms, settle,
)
from reward_reorg_simulation import Payout, RewardLedger, example_branches
from reward_withholding_simulation import REWARD_TENTHS


class CappedIssuanceTests(unittest.TestCase):
    def test_floor_matches_exact_fraction(self):
        for raw_tenths in REWARD_TENTHS:
            expected = (Fraction(MAX_SUPPLY, TARGET_BLOCKS)
                        * Fraction(raw_tenths, 10) / Fraction(396, 100))
            atoms = calibrated_atoms(raw_tenths)
            self.assertLessEqual(atoms, expected)
            self.assertGreater(atoms + 1, expected)

    def test_cap_boundary_and_empty_tier(self):
        payouts = {
            "empty": Payout("a", "Alice", 0),
            "rare": Payout("b", "Bob", 1000),
            "dust": Payout("c", "Carol", 2),
        }
        for remaining in (0, 1, calibrated_atoms(1000)):
            with self.subTest(remaining=remaining):
                issued, paid = settle(payouts, MAX_SUPPLY - remaining)
                self.assertEqual(issued, MAX_SUPPLY)
                self.assertEqual([p.atoms for p in paid.values()], [0, remaining, 0])

    def test_invalid_opening_issuance(self):
        for opening in (-1, MAX_SUPPLY + 1, 1.5, True):
            with self.subTest(opening=opening), self.assertRaises(ValueError):
                settle({}, opening)

    def test_invalid_raw_reward(self):
        for raw in (-1, 0.5, True):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                settle({"invalid": Payout("bad", "Alice", raw)})

    def test_reorg_reallocates_cap_budget_and_matches_replay(self):
        old, new = example_branches()
        opening = MAX_SUPPLY - 10 * ATOMS_PER_MSV
        ledger = RewardLedger()
        ledger.activate(old)
        issued, paid = settle(ledger.payouts, opening)
        self.assertEqual(issued, MAX_SUPPLY)
        self.assertEqual(paid["root"].atoms, 10 * ATOMS_PER_MSV)

        ledger.activate(new)
        issued, paid = settle(ledger.payouts, opening)
        self.assertEqual(issued, MAX_SUPPLY)
        self.assertNotIn("old-1", paid)
        self.assertEqual(paid["root"].atoms, calibrated_atoms(2))
        self.assertEqual(paid["new-1"].atoms, 10 * ATOMS_PER_MSV - calibrated_atoms(2))

        replay = RewardLedger()
        replay.activate(new)
        self.assertEqual((issued, paid), settle(replay.payouts, opening))
        ledger.activate(old)
        self.assertEqual(settle(ledger.payouts, opening)[1]["root"].atoms, 10 * ATOMS_PER_MSV)

    def test_unresolved_tip_does_not_issue(self):
        old, _ = example_branches()
        ledger = RewardLedger()
        ledger.activate(old[:1])
        self.assertEqual(settle(ledger.payouts), (0, {}))


if __name__ == "__main__":
    unittest.main()
