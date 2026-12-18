"""Display index regression tests; no native miner or proof replay required."""
import unittest
import sqlite3
from contextlib import closing
import tempfile
from pathlib import Path
from types import SimpleNamespace
from monitor_index import MonitorIndex

A="a"*64
B="b"*64
def entry(n,parent,height,issued,miner,stamp=None):
    return SimpleNamespace(block_id=bytes([n])*32,parent=bytes([parent])*32,
        height=height,timestamp=100+height*60 if stamp is None else stamp,
        state=SimpleNamespace(issued=issued,pending_miner=miner) if height else None)

class MonitorIndexTest(unittest.TestCase):
    def test_pow_windows(self):
        self.chain._header_entry=self.chain.entries.__getitem__
        for row in self.chain.entries.values():
            row.cumulative_work=row.height*120
        samples=self.index.pow_samples(340)
        self.assertEqual(samples["all"]["hashrate_hs"],1.5)
        samples=self.index.pow_samples(86400+160)
        self.assertEqual(samples["24h"]["blocks"],2)
        self.assertEqual(samples["24h"]["hashrate_hs"],240/86400)
        self.assertEqual(samples["30d"]["blocks"],3)
        samples=self.index.pow_samples(2592000+220)
        self.assertIsNone(samples["30d"]["hashrate_hs"])
        self.assertEqual(samples["all"]["blocks"],3)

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

    def test_persistent_restart_and_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            db=sqlite3.connect(str(Path(folder)/"chain.sqlite3"))
            try:
                journal=SimpleNamespace(chain=self.chain,db=db)
                first=MonitorIndex(journal)
                expected=first.snapshot(A,now=300)
                second=MonitorIndex(journal)
                self.assertEqual(second.tip,self.chain.tip)
                self.assertEqual(second.snapshot(A,now=300),expected)
                original=second.metadata
                calls=[]
                def counted(ident):
                    calls.append(ident)
                    return original(ident)
                second.metadata=counted
                self.assertEqual(second.snapshot(B,now=300)["reward_atoms"],"50")
                self.assertEqual(calls,[])
                new=entry(4,3,4,175,B)
                self.chain.entries[new.block_id]=new
                self.chain.tip=new.block_id
                self.assertEqual(second.snapshot(A,now=400)["reward_atoms"],"125")
                self.assertEqual(len(calls),2)
                third=MonitorIndex(journal)
                self.assertEqual(third.snapshot(A,now=400)["reward_atoms"],"125")
                with closing(sqlite3.connect(third.cache_path)) as cache:
                    with cache:
                        cache.execute("UPDATE monitor_rows SET issued=999 WHERE height=2")
                recovered=MonitorIndex(journal)
                self.assertIsNone(recovered.tip)
                self.assertEqual(recovered.snapshot(A,now=400)["reward_atoms"],"125")
                self.assertEqual(MonitorIndex(journal).tip,self.chain.tip)
            finally:db.close()

if __name__=="__main__":unittest.main()
