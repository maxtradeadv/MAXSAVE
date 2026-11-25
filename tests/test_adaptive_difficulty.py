import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from difficulty_60_candidate import adaptive_target
from pow_chain_candidate import ConsensusChain,ONLINE_ANCHOR,ADAPTIVE_ACTIVATION_HEIGHT,CALENDAR_ACTIVATION
from pow_header_candidate import ResearchHeader,MAX_TARGET
from maxsave.ledger import encode_payload
from hashlib import sha256

class AdaptiveDifficultyTests(unittest.TestCase):
    def test_bounds(self):
        old=(1<<242)-1
        self.assertEqual(adaptive_target(list(range(0,601,60)),old),old)
        self.assertEqual(adaptive_target(list(range(0,11)),old),(old+1)//2-1)
        self.assertEqual(adaptive_target(list(range(0,1801,180)),old),(old+1)*10//9-1)
    def test_single_long_pause(self):
        old=(1<<242)-1
        times=list(range(0,600,60))+[100000]
        self.assertEqual(adaptive_target(times,old),old)
    def test_annual_pacing(self):
        old=(1<<242)-1
        times=list(range(0,601,60))
        self.assertLess(adaptive_target(times,old,desired=120),old)
    def test_activation(self):
        old=(1<<242)-1
        anchor_time=CALENDAR_ACTIVATION-10000
        chain=ConsensusChain(ONLINE_ANCHOR,anchor_time,old,lambda key,raw:bytes(32))
        payload=encode_payload("11"*32,0,[])
        for i in range(1,ADAPTIVE_ACTIVATION_HEIGHT+1):
            target,key=chain.context(chain.tip)
            h=ResearchHeader(chain.tip,sha256(payload).digest(),target,anchor_time+i*60,0)
            chain.accept(h.encode(),payload,local_time=h.timestamp)
        parent=chain.entries[chain.tip]
        self.assertEqual(chain.context(chain.tip)[0],parent.target)
        for i in range(81,91):
            target,key=chain.context(chain.tip)
            h=ResearchHeader(chain.tip,sha256(payload).digest(),target,parent.timestamp+(i-80)*5,0)
            chain.accept(h.encode(),payload,local_time=h.timestamp)
        self.assertEqual(chain.context(chain.tip)[0],(chain.entries[chain.tip].target+1)//2-1)
