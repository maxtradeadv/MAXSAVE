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

    def test_independent_seeded_replay_matches_analytic_model(self):
        import random
        from annual_emission_candidate import schedule
        tiers = schedule()[0].tiers
        mean = sum(p*t for p,t in zip(PROBABILITIES,tiers))/100
        for share in (Fraction(1,10),Fraction(3,10),Fraction(1,2)):
            rng = random.Random(20261125)
            owner = False
            published = payouts = rare = reward = found = 0
            trials = 200000
            for _ in range(trials):
                attacker = rng.random() < float(share)
                bucket = rng.randrange(100)
                tier = next(i for i,end in enumerate((5,51,81,97,100)) if bucket < end)
                found += attacker
                if owner and attacker and tier != 4:
                    continue
                published += 1
                if owner:
                    payouts += 1
                    rare += tier == 4
                    reward += tiers[tier]
                owner = attacker
            a,b,c = delayed_rare_only(share)
            self.assertAlmostEqual(published/trials,float(a),delta=.006)
            self.assertAlmostEqual(rare/payouts,float(b),delta=.008)
            self.assertAlmostEqual(reward/found/mean,float(c),delta=.025)
