"""Display index regression tests; no native miner or proof replay required."""
import unittest
from types import SimpleNamespace
from monitor_index import MonitorIndex

A="a"*64
B="b"*64
def entry(n,parent,height,issued,miner,stamp=None):
    return SimpleNamespace(block_id=bytes([n])*32,parent=bytes([parent])*32,
        height=height,timestamp=100+height*60 if stamp is None else stamp,
        state=SimpleNamespace(issued=issued,pending_miner=miner) if height else None)

class MonitorIndexTest(unittest.TestCase):
    def setUp(self):
        rows=[entry(0,0,0,0,None),entry(1,0,1,0,A),
              entry(2,1,2,100,B),entry(3,2,3,150,A)]
        self.chain=SimpleNamespace(entries={r.block_id:r for r in rows},
            anchor_id=rows[0].block_id,tip=rows[-1].block_id)
        self.index=MonitorIndex(SimpleNamespace(chain=self.chain))
        self.reads=0
        original=self.index.metadata
        def counted(ident):
            self.reads+=1
            return original(ident)
        self.index.metadata=counted

    def test_totals_and_no_repeat_reads(self):
        global_stats=self.index.snapshot(now=300)
        self.assertEqual((global_stats["blocks"],global_stats["reward_atoms"]),(4,"150"))
        self.assertEqual(self.reads,4)
        a=self.index.snapshot(A,now=300)
        b=self.index.snapshot(B,now=300)
        self.assertEqual((a["blocks"],a["reward_atoms"]),(2,"100"))
        self.assertEqual((b["blocks"],b["reward_atoms"]),(1,"50"))
        self.assertEqual(self.reads,4)
        for period in ("1h","3h","24h","7d","30d","all"):
            result=self.index.snapshot(A,period,now=300)
            self.assertLessEqual(len(result["points"]),72)
            self.assertEqual(result["points"][-1]["reward_atoms"],"100")
        self.assertEqual(self.reads,4)

    def test_append_and_reorg(self):
        self.index.snapshot(now=300)
        new=entry(4,3,4,175,B)
        self.chain.entries[new.block_id]=new
        self.chain.tip=new.block_id
        self.assertEqual(self.index.snapshot(A,now=400)["reward_atoms"],"125")
        self.assertEqual(self.reads,6)
        fork=entry(5,1,2,80,A)
        fork2=entry(6,5,3,90,B)
        fork3=entry(7,6,4,110,B)
        for r in (fork,fork2,fork3):self.chain.entries[r.block_id]=r
        self.chain.tip=fork3.block_id
        a=self.index.snapshot(A,now=400)
        b=self.index.snapshot(B,now=400)
        self.assertEqual((a["blocks"],a["reward_atoms"]),(2,"90"))
        self.assertEqual((b["blocks"],b["reward_atoms"]),(2,"20"))
        self.assertEqual(self.index.snapshot(now=400)["reward_atoms"],"110")
        self.assertEqual(self.reads,10)

    def test_unknown_wallet(self):
        r=self.index.snapshot("c"*64,now=300)
        self.assertEqual((r["blocks"],r["reward_atoms"]),(0,"0"))
        self.assertTrue(all(x["blocks"]==0 and x["reward_atoms"]=="0" for x in r["points"]))

if __name__=="__main__":unittest.main()
