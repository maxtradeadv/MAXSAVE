import unittest
import tempfile
from pathlib import Path
from hashlib import sha256
from pow_header_candidate import ResearchHeader,MAX_TARGET
from pow_journal import ResearchJournal

class JournalTests(unittest.TestCase):
    def test_replay_forks_and_identity(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"lab.sqlite"
            anchor=b"a"*32
            payload=b"test"
            def open_journal(target=MAX_TARGET):
                return ResearchJournal(path,anchor,100,target,lambda k,r:bytes(32),pow_limit=MAX_TARGET)
            with open_journal() as j:
                def add(parent,time,nonce):
                    h=ResearchHeader(parent,sha256(payload).digest(),MAX_TARGET,time,nonce)
                    return j.accept(h.encode(),payload,local_time=time)
                a=add(anchor,160,1)
                b=add(anchor,160,2)
                c=add(b.block_id,220,3)
                self.assertEqual(j.chain.tip,c.block_id)
                expected=j.chain.active_path()
            with open_journal() as j:
                self.assertEqual(j.chain.active_path(),expected)
                self.assertEqual(len(j.chain.entries),4)
                j.db.execute("UPDATE lab_blocks SET payload=? WHERE seq=1",(b"corrupt",))
                j.db.commit()
            with self.assertRaises(ValueError):
                open_journal(1)
            with self.assertRaises(ValueError):
                open_journal()
    def test_write_failure_rolls_back(self):
        with tempfile.TemporaryDirectory() as d:
            anchor=b"a"*32
            payload=b"test"
            with ResearchJournal(Path(d)/"lab.sqlite",anchor,100,MAX_TARGET,lambda k,r:bytes(32),pow_limit=MAX_TARGET) as j:
                j.db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON lab_blocks BEGIN SELECT RAISE(ABORT,'test'); END")
                h=ResearchHeader(anchor,sha256(payload).digest(),MAX_TARGET,160,0)
                with self.assertRaises(Exception):
                    j.accept(h.encode(),payload,local_time=160)
                self.assertEqual(j.chain.tip,anchor)
                self.assertEqual(len(j.chain.entries),1)
