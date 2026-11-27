import sys,unittest,tempfile,time
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from chainstate_store import ChainstateStore
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload

class StoreTest(unittest.TestCase):
    def test_atomic_snapshot_reopen_and_corruption(self):
        now=int(time.time())
        genesis=sha256(b"snapshot-store-lab").digest()
        target=(1<<255)-1
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            with ResearchJournal(path/"journal",genesis,now-10,target,lambda k,r:bytes(32),pow_limit=target) as journal:
                payload=encode_payload("a"*64,0,[])
                raw=ResearchHeader(genesis,sha256(payload).digest(),target,now-1,1).encode()
                entry=journal.accept(raw,payload,local_time=now)
                kw=dict(genesis=genesis,tip=entry.block_id,height=entry.height)
                with ChainstateStore(path/"state",b"r"*32) as store:
                    store.save(journal)
                    store.db.execute("CREATE TRIGGER reject_replace BEFORE INSERT ON snapshot BEGIN SELECT RAISE(ABORT,'test interruption'); END")
                    import sqlite3
                    with self.assertRaises(sqlite3.Error):store.save(journal)
                    self.assertEqual(store.load(**kw),entry.state)
                with ChainstateStore(path/"state",b"x"*32) as store:
                    self.assertIsNone(store.load(**kw))
                with ChainstateStore(path/"state",b"r"*32) as store:
                    self.assertEqual(store.load(**kw),entry.state)
                    with store.db:store.db.execute("UPDATE snapshot SET mac=zeroblob(32)")
                    self.assertIsNone(store.load(**kw))

    def test_binding_rejects_altered_side_branch(self):
        now=int(time.time())
        genesis=sha256(b"bound-state-lab").digest()
        target=(1<<255)-1
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            with ResearchJournal(path/"journal",genesis,now-10,target,lambda k,r:bytes(32),pow_limit=target) as journal:
                payload=encode_payload("a"*64,0,[])
                for nonce in (1,2):
                    raw=ResearchHeader(genesis,sha256(payload).digest(),target,now-1,nonce).encode()
                    journal.accept(raw,payload,local_time=now)
                with ChainstateStore(path/"state",b"r"*32) as store:
                    store.save_bound(journal)
                    self.assertEqual(store.load_bound(journal),journal.chain.entries[journal.chain.tip].state)
                    with journal.db:journal.db.execute("UPDATE lab_blocks SET payload=? WHERE block_id!=?",(b"tampered",journal.chain.tip))
                    self.assertIsNone(store.load_bound(journal))

if __name__=="__main__":unittest.main()
