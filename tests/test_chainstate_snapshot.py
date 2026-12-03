import sys,unittest
from pathlib import Path
from types import MappingProxyType
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from chainstate_snapshot import encode_snapshot,decode_snapshot
from pow_chain_candidate import Entry
from maxsave.ledger import Coin,LedgerState

class SnapshotTest(unittest.TestCase):
    def test_context_and_tamper(self):
        genesis=b"g"*32
        tip=b"t"*32
        rules=b"r"*32
        secret=b"s"*32
        state=LedgerState(7,MappingProxyType({"coin":Coin("a"*64,7,3)}),"b"*64)
        entry=Entry(tip,genesis,2,100,1,2,state)
        raw,mac=encode_snapshot(entry,genesis,rules,secret)
        kw=dict(genesis=genesis,tip=tip,rules=rules,secret=secret,height=2)
        self.assertEqual(decode_snapshot(raw,mac,**kw),state)
        with self.assertRaises(ValueError):decode_snapshot(raw+b" ",mac,**kw)
        for key,value in (("tip",b"x"*32),("rules",b"x"*32),("secret",b"x"*32),("genesis",b"x"*32),("height",3)):
            with self.assertRaises(ValueError):decode_snapshot(raw,mac,**dict(kw,**{key:value}))

if __name__=="__main__":unittest.main()
