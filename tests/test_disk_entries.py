import sqlite3,sys,unittest
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from disk_entries import DiskEntries
from pow_chain_candidate import ConsensusChain
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload

class DiskEntriesTest(unittest.TestCase):
    def test_branch_parity_and_eviction(self):
        anchor=sha256(b"disk-index-test").digest()
        target=(1<<255)-1
        backend=lambda key,raw:bytes(32) # isolated storage test only
        expected=ConsensusChain(anchor,1000,target,backend)
        actual=ConsensusChain(anchor,1000,target,backend)
        with sqlite3.connect(":memory:") as db:
            store=DiskEntries(db,cache_size=3)
            store[anchor]=actual.entries[anchor]
            actual.entries=store
            parent=anchor
            ids=[anchor]
            for i in range(24):
                payload=encode_payload("a"*64,0,[])
                raw=ResearchHeader(parent,sha256(payload).digest(),target,1060+60*i,i).encode()
                e=expected.accept(raw,payload,local_time=1060+60*i)
                f=actual.accept(raw,payload,local_time=1060+60*i)
                self.assertEqual(e,f)
                parent=e.block_id;ids.append(parent)
            parent=ids[8]
            for i in range(20):
                payload=encode_payload("b"*64,0,[])
                raw=ResearchHeader(parent,sha256(payload).digest(),target,1600+60*i,100+i).encode()
                e=expected.accept(raw,payload,local_time=1600+60*i)
                f=actual.accept(raw,payload,local_time=1600+60*i)
                self.assertEqual(e,f)
                parent=e.block_id
            self.assertEqual(actual.tip,expected.tip)
            self.assertEqual(actual.active_path(),expected.active_path())
            for key in expected.entries: self.assertEqual(store[key],expected.entries[key])
            self.assertLessEqual(len(store.cache),3)
