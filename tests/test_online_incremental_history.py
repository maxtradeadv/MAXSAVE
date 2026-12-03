import sys,tempfile,time,unittest
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload
from maxsave.online_history import IncrementalHistory,incoming_history
from maxsave.online_payments import Basket

class IncrementalHistoryTest(unittest.TestCase):
    def test_no_payload_reads_on_same_tip_and_suffix_only(self):
        genesis=sha256(b"history-lab").digest()
        target=(1<<255)-1
        now=int(time.time())
        with tempfile.TemporaryDirectory() as tmp:
            with ResearchJournal(Path(tmp)/"j",genesis,now-100,target,lambda k,r:bytes(32),pow_limit=target) as db:
                def mine(parent,nonce):
                    p=db.chain.entries[parent]
                    payload=encode_payload("a"*64,0,[])
                    h=ResearchHeader(parent,sha256(payload).digest(),db.chain.context(parent)[0],p.timestamp+1,nonce)
                    return db.accept(h.encode(),payload,local_time=now).block_id
                one=mine(genesis,1)
                two=mine(one,2)
                cache=IncrementalHistory()
                basket=Basket(Path(tmp)/"payments")
                def refresh():
                    cache.refresh("a"*64,db.chain,db,genesis)
                    basket.reconcile("a"*64,db.chain,db,genesis)
                refresh()
                queries=[]
                db.db.set_trace_callback(queries.append)
                refresh()
                self.assertEqual([x for x in queries if "SELECT payload FROM lab_blocks" in x],[])
                three=mine(two,3)
                queries.clear()
                refresh()
                self.assertEqual(len([x for x in queries if "SELECT payload FROM lab_blocks" in x]),2)
                side=mine(one,4)
                side=mine(side,5)
                side=mine(side,6)
                self.assertEqual(db.chain.tip,side)
                queries.clear()
                refresh()
                self.assertEqual(cache.rows,incoming_history("a"*64,db.chain,db,genesis))
                self.assertEqual(basket._receipt_tip,side)
