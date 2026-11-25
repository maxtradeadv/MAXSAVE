from fractions import Fraction
import unittest
from annual_emission_candidate import PROBABILITIES
from annual_lottery_risk import best_of, expected_best, delayed_rare_only

class AnnualLotteryRiskTests(unittest.TestCase):
    def test_exact_distribution(self):
        self.assertEqual(best_of(1),tuple(Fraction(p,100) for p in PROBABILITIES))
        for n in (1,2,10,100):
            probs=best_of(n)
            self.assertEqual(sum(probs),1)
            self.assertEqual(probs[-1],1-Fraction(97,100)**n)
        self.assertGreater(expected_best(10),expected_best(1))

    def test_delayed_source_bias(self):
        for share in (Fraction(1,10),Fraction(3,10),Fraction(1,2)):
            publication, rare, ratio=delayed_rare_only(share)
            self.assertLess(publication,1)
            self.assertGreater(rare,Fraction(3,100))
            self.assertGreater(ratio,0)
        # A larger attacker can selectively publish more often.
        self.assertGreater(delayed_rare_only(Fraction(1,2))[1],
                           delayed_rare_only(Fraction(1,10))[1])
