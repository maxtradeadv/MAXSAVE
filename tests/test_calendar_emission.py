import unittest
from maxsave.annual_emission import (CAP, YEAR_SECONDS, HORIZON_SECONDS,
    calendar_budget, calendar_reward, annual_progress, schedule)

class CalendarEmissionTests(unittest.TestCase):
    def test_boundaries_and_cap(self):
        self.assertEqual(calendar_budget(CAP,0),0)
        self.assertEqual(calendar_budget(CAP,HORIZON_SECONDS),CAP)
        for year in range(1,100):
            era=schedule(CAP)[year-1]
            self.assertEqual(calendar_budget(CAP,year*YEAR_SECONDS),era.before+era.budget)
            self.assertLessEqual(calendar_budget(CAP,year*YEAR_SECONDS-1),era.before+era.budget)
        self.assertEqual(calendar_reward(CAP,HORIZON_SECONDS,99,0)[2],0)
    def test_fast_mining_cannot_unlock_future_budget(self):
        issued=0
        for second in range(1,3601):
            _,_,paid=calendar_reward(CAP,second,99,issued)
            issued+=paid
            self.assertLessEqual(issued,calendar_budget(CAP,second))
        self.assertEqual(issued,calendar_budget(CAP,3600))
    def test_pause_and_carry(self):
        elapsed=YEAR_SECONDS+60
        _,nominal,paid=calendar_reward(CAP,elapsed,99,0)
        self.assertEqual(paid,nominal)
        self.assertEqual(nominal,schedule(CAP)[1].tiers[-1])
    def test_annual_pacing(self):
        data=annual_progress(CAP,3600,0,100)
        self.assertEqual(data["year"],1)
        self.assertEqual(data["target_blocks_to_year_end"],YEAR_SECONDS//60-100)
        self.assertEqual(data["remaining_to_year_end_atoms"],schedule(CAP)[0].budget)

    def test_budget_scaling_never_increases_nominal(self):
        elapsed=YEAR_SECONDS//2
        issued=calendar_budget(CAP,elapsed)
        for height in (0,100,500000,1000000):
            for bucket in (0,5,51,81,97):
                _,nominal,paid=calendar_reward(CAP,elapsed+60,bucket,issued,height=height)
                self.assertLessEqual(paid,nominal)
                self.assertLessEqual(issued+paid,calendar_budget(CAP,elapsed+60))
