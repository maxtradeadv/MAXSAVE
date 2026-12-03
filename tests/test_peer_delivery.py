import sys,unittest,tempfile,time
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_v2 import PeerClient
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload

class DeliveryTest(unittest.TestCase):
    def test_ack_is_per_peer_and_survives_restart(self):
        now=int(time.time())
        genesis=sha256(b"delivery-lab").digest()
        target=(1<<255)-1
        a="https://a.example/api/v2/"
        b="https://b.example/api/v2/"
        calls=[]
        available={a}
        def request(url,path,body=None):
            calls.append(url)
            if url not in available:raise OSError("offline")
            return {"cached":True,"id":header.block_id.hex()}
        peer=PeerClient([a,b],genesis)
        peer.request=request
        payload=encode_payload("a"*64,0,[])
        header=ResearchHeader(genesis,sha256(payload).digest(),target,now-1,1)
        with tempfile.TemporaryDirectory() as tmp:
            def journal():
                return ResearchJournal(Path(tmp)/"j.sqlite",genesis,now-10,target,lambda k,r:bytes(32),pow_limit=target)
            with journal() as db:
                db.accept(header.encode(),payload,local_time=now,enqueue=True)
                peer.flush_deliveries(db)
                self.assertEqual(calls,[a,b])
                self.assertEqual(len(db.pending_delivery()),1)
                self.assertEqual(db.pending_peer_delivery(a),[])
            calls.clear()
            available.add(b)
            with journal() as db:
                peer.flush_deliveries(db)
                self.assertEqual(calls,[b])
                self.assertEqual(db.pending_delivery(),[])

if __name__=="__main__":unittest.main()
