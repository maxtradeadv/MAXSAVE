import sys
from pathlib import Path
import unittest
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from pow_chain_candidate import ConsensusChain
from pow_header_candidate import ResearchHeader,MAX_TARGET
from maxsave.ledger import encode_payload
from maxsave.annual_emission import CAP,calendar_budget

class V2Tests(unittest.TestCase):
    def test_branch_rewards(self):
        c=ConsensusChain(b"a"*32,100,MAX_TARGET,lambda key,raw:bytes(32))
        for i in range(1,20):
            payload=encode_payload("11"*32,0,[])
            target,key=c.context(c.tip)
            h=ResearchHeader(c.tip,sha256(payload).digest(),target,100+i*60,0)
            e=c.accept(h.encode(),payload,local_time=h.timestamp)
            self.assertLessEqual(e.state.issued,calendar_budget(CAP,c.emission_elapsed(c.entries[e.parent])))
        self.assertGreater(c.entries[c.tip].state.issued,0)
        payload=encode_payload("11"*32,4,[])
        h=ResearchHeader(c.tip,sha256(payload).digest(),MAX_TARGET,1300,0)
        with self.assertRaises(ValueError):c.accept(h.encode(),payload,local_time=1300)

    def test_legacy_history_and_activation(self):
        from pow_chain_candidate import ONLINE_ANCHOR,CALENDAR_ACTIVATION
        from maxsave.annual_emission import reward
        c=ConsensusChain(ONLINE_ANCHOR,CALENDAR_ACTIVATION-600,MAX_TARGET,lambda key,raw:bytes(32))
        payload=encode_payload("11"*32,0,[])
        for stamp in (CALENDAR_ACTIVATION-120,CALENDAR_ACTIVATION-60,CALENDAR_ACTIVATION,CALENDAR_ACTIVATION+60):
            parent=c.entries[c.tip]
            target,key=c.context(c.tip)
            h=ResearchHeader(c.tip,sha256(payload).digest(),target,stamp,0)
            expected=c.settled_reward(parent,h.block_id)[2]
            e=c.accept(h.encode(),payload,local_time=stamp)
            self.assertEqual(e.state.issued-(parent.state.issued if parent.state else 0),expected)
            if parent.state and parent.timestamp<CALENDAR_ACTIVATION:
                bucket=(int.from_bytes(sha256(b"MSV-V2-REWARD\x00"+h.block_id).digest(),"big")*100)>>256
                self.assertEqual(expected,reward(CAP,parent.height,bucket,parent.state.issued)[2])
        self.assertTrue(c.calendar_active(c.entries[c.tip]))
