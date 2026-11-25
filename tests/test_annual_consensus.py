import unittest
from unittest.mock import patch
from maxsave.annual_emission import CAP,COMMITMENTS,BOUNDARIES,schedule,reward
from maxsave.ledger import LedgerChain,encode_payload,discovery_tier,annual_settlement
from maxsave.network import DISCOVERY_GENESIS
from maxsave.miner import search

class AnnualConsensusTests(unittest.TestCase):
    def test_schedule(self):
        rows=schedule(CAP)
        self.assertEqual(sum(x.budget for x in rows),CAP)
        self.assertEqual(rows[0].tiers,(0,253128235,506256471,759384706,1518769413))
        self.assertEqual(COMMITMENTS,52068970)
        self.assertEqual([reward(CAP,100,b,0)[0] for b in (0,4,5,50,51,80,81,96,97,99)],
                         ["Empty","Empty","Dust","Dust","Small","Small","Large","Large","Unique Nugget","Unique Nugget"])
        self.assertEqual(reward(CAP,COMMITMENTS+1,99,0)[2],0)
        self.assertLessEqual(reward(CAP,1,99,0)[2],rows[0].budget//rows[0].end)
    def test_preserve_history_and_activate(self):
        chain=LedgerChain(genesis=DISCOVERY_GENESIS)
        owner="11"*32
        with patch("maxsave.ledger.ANNUAL_ACTIVATION_HEIGHT",3):
            for height in range(1,9):
                previous=chain.tip
                block=search(chain.tip_id,encode_payload(owner,0,[]))
                chain.add(block)
                if height==3:
                    self.assertEqual(chain.tip.state.annual_base_issued,chain.tip.state.issued)
                if height>1:
                    name,paid=annual_settlement(previous.state,previous.height,block.header.block_id)
                    self.assertEqual(chain.tip.state.issued-previous.state.issued,paid)
                    if height<=3:
                        self.assertEqual(name,discovery_tier(block.header.block_id)[0])
                self.assertLessEqual(chain.tip.state.issued,CAP)
