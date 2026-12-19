import sys,unittest,tempfile,time
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload

class CheckpointTest(unittest.TestCase):
    def test_restore_suffix_and_tamper_fallback(self):
        genesis=sha256(b"checkpoint-lab").digest()
        target=(1<<255)-1
        now=int(time.time())
        calls=[]
        def proof(k,r):
            calls.append(r)
            return bytes(32)
        with tempfile.TemporaryDirectory() as tmp:
            def journal():
                return ResearchJournal(Path(tmp)/"j",genesis,now-100,target,proof,pow_limit=target,disk_index=True,checkpoint=(b"s"*32,b"r"*32))
            def mine(db,nonce):
                parent=db.chain.entries[db.chain.tip]
                payload=encode_payload("a"*64,0,[])
                h=ResearchHeader(parent.block_id,sha256(payload).digest(),db.chain.context(parent.block_id)[0],parent.timestamp+1,nonce)
                return db.accept(h.encode(),payload,local_time=now)
            with journal() as db:
                mine(db,1)
                mine(db,2)
                db.save_checkpoint()
                tip=mine(db,3)
            calls.clear()
            with journal() as db:
                self.assertEqual(db.restored_sequence,2)
                self.assertEqual(len(calls),1)
                self.assertEqual(db.chain.entries[db.chain.tip],tip)
                with db.db:db.db.execute("UPDATE saved_verified_entries SET work='999' WHERE height=1")
            calls.clear()
            with journal() as db:
                self.assertEqual(db.restored_sequence,0)
                self.assertEqual(len(calls),3)
                self.assertEqual(db.chain.entries[db.chain.tip],tip)

    def test_periodic_and_clean_exit_checkpoint(self):
        genesis=sha256(b"periodic-checkpoint-lab").digest()
        target=(1<<255)-1
        now=int(time.time())
        with tempfile.TemporaryDirectory() as tmp:
            def journal():
                return ResearchJournal(Path(tmp)/"j",genesis,now-100,target,lambda k,r:bytes(32),pow_limit=target,disk_index=True,checkpoint=(b"s"*32,b"r"*32),checkpoint_interval=2)
            with journal() as db:
                for nonce in (1,2,3):
                    parent=db.chain.entries[db.chain.tip]
                    payload=encode_payload("a"*64,0,[])
                    raw=ResearchHeader(parent.block_id,sha256(payload).digest(),db.chain.context(parent.block_id)[0],parent.timestamp+1,nonce).encode()
                    db.accept(raw,payload,local_time=now)
                self.assertEqual(db.last_checkpoint_sequence,2)
            with journal() as db:
                self.assertEqual(db.restored_sequence,3)
                # A clean shutdown at 3 must not push the next boundary to 5.
                parent=db.chain.entries[db.chain.tip]
                raw=ResearchHeader(parent.block_id,sha256(payload).digest(),db.chain.context(parent.block_id)[0],parent.timestamp+1,4).encode()
                db.accept(raw,payload,local_time=now)
                self.assertEqual(db.last_checkpoint_sequence,4)
