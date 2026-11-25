"""Stress invariants for annual reward replay; no randomness security claim."""
import random
import unittest
from annual_emission_candidate import AnnualEra, replay


class AnnualBudgetStressTests(unittest.TestCase):
    def test_all_prefixes_and_reorg(self):
        eras = (AnnualEra(1,0,100,435,(0,2,5,7,15)),
                AnnualEra(2,100,200,426,(0,2,4,7,14)),
                AnnualEra(3,200,300,417,(0,2,4,6,13)))
        rng = random.Random(20261125)
        for _ in range(40):
            tiers = rng.choices(range(5), weights=(5,46,30,16,3), k=320)
            paid = list(replay(tiers, eras))
            unlocked = issued = 0
            for source, amount in enumerate(paid,1):
                height = source-1
                if 1 <= height <= 300:
                    era = eras[(height-1)//100]
                    unlocked += era.unlock(height)
                    self.assertLessEqual(amount, era.tiers[tiers[source-1]])
                else:
                    self.assertEqual(amount,0)
                issued += amount
                self.assertLessEqual(issued,unlocked)
            fork = rng.randrange(1,301)
            replacement = tiers[:fork] + rng.choices(range(5),k=320-fork)
            self.assertEqual(list(replay(replacement,eras))[:fork],paid[:fork])
        # Even maximum-tier requests cannot exceed allocated budget.
        self.assertLessEqual(sum(replay([4]*320,eras)),1278)
