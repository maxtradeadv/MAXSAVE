import sys,tempfile,unittest
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload

class DeliveryTest(unittest.TestCase):
    def test_outbox_survives_reopen_and_retries(self):
        g=sha256(b"outbox-lab").digest()
        target=(1<<255)-1
        with tempfile.TemporaryDirectory() as d:
            def journal():return ResearchJournal(Path(d)/"test.sqlite",g,1000,target,lambda k,r:bytes(32),pow_limit=target)
            payload=encode_payload("a"*64,0,[])
            raw=ResearchHeader(g,sha256(payload).digest(),target,1060,1).encode()
            with journal() as db:
                entry=db.accept(raw,payload,local_time=1060,enqueue=True)
                self.assertEqual(db.pending_delivery(),[(entry.block_id,raw,payload)])
            with journal() as db:
                self.assertEqual(db.pending_delivery(),[(entry.block_id,raw,payload)])
                db.acknowledge_delivery(entry.block_id)
                self.assertEqual(db.pending_delivery(),[])
            with journal() as db:self.assertEqual(db.pending_delivery(),[])
