"""Authenticated checkpoint migration regression, isolated from production."""
import importlib.util
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from hashlib import sha256
from contextlib import closing
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"engine-v2"))
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload
spec=importlib.util.spec_from_file_location("monitor_migrate",ROOT/"research/mobile-miner/migrate-monitor-checkpoint.py")
migration=importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)

class MonitorUpgradeTest(unittest.TestCase):
    def test_upgrade_and_tamper(self):
        genesis=sha256(b"monitor-upgrade-lab").digest()
        target=(1<<255)-1
        now=int(time.time())
        secret=b"s"*32
        old=b"a"*32
        new=b"b"*32
        calls=[]
        def proof(k,r):
            calls.append(r)
            return bytes(32)
        with tempfile.TemporaryDirectory() as tmp, patch.object(migration,"GENESIS",genesis):
            path=Path(tmp)/"j"
            def journal(rules):
                return ResearchJournal(path,genesis,now-100,target,proof,pow_limit=target,
                    disk_index=True,checkpoint=(secret,rules))
            with journal(old) as db:
                for nonce in (1,2,3):
                    parent=db.chain.entries[db.chain.tip]
                    payload=encode_payload("a"*64,0,[])
                    raw=ResearchHeader(parent.block_id,sha256(payload).digest(),
                        db.chain.context(parent.block_id)[0],parent.timestamp+1,nonce).encode()
                    tip=db.accept(raw,payload,local_time=now)
                    if nonce==2:db.save_checkpoint()
            with closing(sqlite3.connect(path)) as db:
                before=db.execute("SELECT * FROM branch_checkpoint").fetchone()
                self.assertEqual(migration.migrate(db,secret,old,new),2)
                self.assertEqual(db.execute("SELECT * FROM branch_checkpoint").fetchone(),before)
                with self.assertRaisesRegex(ValueError,"authentication"):
                    migration.migrate(db,secret,b"x"*32,new,apply=True)
                with db:db.execute("UPDATE saved_verified_entries SET work='999' WHERE height=1")
                with self.assertRaisesRegex(ValueError,"authentication"):
                    migration.migrate(db,secret,old,new,apply=True)
                self.assertEqual(db.execute("SELECT * FROM branch_checkpoint").fetchone(),before)
            # Restore the original authenticated tables using independent replay.
            with journal(old) as db:
                self.assertEqual(db.restored_sequence,0)
                db.save_checkpoint()
            with closing(sqlite3.connect(path)) as db:
                with db:
                    self.assertEqual(migration.migrate(db,secret,old,new,apply=True),3)
            calls.clear()
            with journal(new) as db:
                self.assertEqual(db.restored_sequence,3)
                self.assertEqual(calls,[])
                self.assertEqual(db.chain.entries[db.chain.tip],tip)

    def test_v2_fingerprint_scope(self):
        from chainstate_store import rules_fingerprint
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/"engine-v2").mkdir()
            (root/"maxsave").mkdir()
            validator=root/"engine-v2/pow_chain_candidate.py"
            display=root/"engine-v2/monitor_index.py"
            test=root/"engine-v2/test_monitor_index.py"
            mixed=root/"engine-v2/peer_service.py"
            native=root/"native"
            for file in (validator,display,test,mixed,native,root/"maxsave/online-wallet-upgrade.mjs"):
                file.write_bytes(b"original")
            v1=rules_fingerprint(native,root=root,legacy=True)
            v2=rules_fingerprint(native,root=root)
            self.assertNotEqual(v1,v2)
            display.write_bytes(b"display update")
            test.write_bytes(b"new tests")
            self.assertEqual(rules_fingerprint(native,root=root),v2)
            self.assertNotEqual(rules_fingerprint(native,root=root,legacy=True),v1)
            for file in (validator,mixed,native,root/"maxsave/online-wallet-upgrade.mjs"):
                file.write_bytes(b"changed")
                self.assertNotEqual(rules_fingerprint(native,root=root),v2)
                file.write_bytes(b"original")
                self.assertEqual(rules_fingerprint(native,root=root),v2)
            extra=root/"maxsave/new_validation.py"
            extra.write_bytes(b"new code")
            self.assertNotEqual(rules_fingerprint(native,root=root),v2)
