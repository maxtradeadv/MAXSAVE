from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import archive_guard as guard
from test_rolling_audit import frames, LinearAudit, oracle
from history_audit import AuditStore
from chainstate_store import runtime_checkpoint
import ledger_snapshot


class GuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = frames()[:120]

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root, self.folder, self.public = (base/n for n in ("archive","private","public"))
        self.folder.mkdir()
        self.public.mkdir()
        self.native = guard.ROOT/"AGENTS.md"
        self.auth = runtime_checkpoint(self.root/"chainstate", self.native, True)
        self.directory = self.root/"archive-audit"
        self.directory.mkdir()
        self.path = self.folder/guard.FILE
        self.save(60)

    def save(self, height):
        chain = LinearAudit(oracle)
        with closing(AuditStore(self.directory,*self.auth)) as store:
            for frame in self.rows[:height]:
                chain.accept(frame[:120],frame[120:],local_time=2**32)
                if chain.head.height%60 == 0:
                    store.save(chain,candidate=True)
            return store.db.execute("SELECT data FROM last_receipt").fetchone()[0]

    def call(self, action):
        return guard.operate(self.root,self.native,self.folder,action,
                             self.public if action=="export" else None)

    def height(self):
        with closing(sqlite3.connect(str(self.path))) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            self.assertEqual(db.execute("SELECT count(*) FROM checkpoint").fetchone()[0],1)
            return guard.load(db,*self.auth)[0].head.height

    def test_replication_rejects_rollback_and_keeps_last_public_state(self):
        self.call("init")
        def tick():
            return guard.replicate_once(self.root,self.native,self.folder,self.public,1)
        self.assertEqual(tick(),60)
        self.save(120)
        self.assertEqual(tick(),120)
        path = self.public/ledger_snapshot.FILE
        before = path.read_bytes()
        self.assertEqual(tick(),120)
        self.save(60)
        with self.assertRaisesRegex(ValueError,"rollback"):
            tick()
        self.assertEqual(path.read_bytes(),before)

    def test_progress_and_rollback(self):
        self.assertEqual(self.call("init"),60)
        with self.assertRaises(FileExistsError):
            self.call("init")
        self.assertEqual(self.call("update"),60)
        self.save(120)
        self.assertEqual(self.call("update"),120)
        self.save(60)
        with self.assertRaisesRegex(ValueError,"rollback"):
            self.call("update")
        self.assertEqual(self.height(),120)

    def test_public_replica_has_only_authenticated_public_bytes(self):
        record = self.save(120)
        self.call("init")
        self.save(60)
        self.assertEqual(self.call("export"),120)
        self.assertEqual(list(self.public.iterdir()),[self.public/ledger_snapshot.FILE])
        data = (self.public/ledger_snapshot.FILE).read_bytes()
        self.assertEqual(data[:ledger_snapshot.HEADER.size],record[32:])
        self.assertNotIn(record[:32],data)
        self.assertNotIn(self.auth[0],data)
        class Local:
            def request(_, url, path):
                return ledger_snapshot.serve(self.public,path.split("?")[1])
        chain = ledger_snapshot.fetch(Local(),"local",*self.auth,record,oracle)
        self.assertEqual(chain.head.height,120)

    def test_fail_closed_on_missing_or_corrupt_replica(self):
        with self.assertRaisesRegex(ValueError,"missing"):
            self.call("watch")
        self.call("init")
        with closing(sqlite3.connect(str(self.path))) as db, db:
            db.execute("UPDATE checkpoint SET data=zeroblob(50)")
        for action in ("update","export"):
            with self.assertRaises(ValueError):
                self.call(action)
        self.assertFalse(list(self.public.iterdir()))

    def test_failed_initialization_does_not_install_empty_guard(self):
        (self.directory/"mismatch").touch()
        with self.assertRaises(ValueError):
            self.call("init")
        self.assertFalse(self.path.exists())
        (self.directory/"mismatch").unlink()
        with self.assertRaisesRegex(ValueError,"separate"):
            guard.operate(self.root,self.native,self.directory,"init")

    def test_interrupted_publication_retains_previous_export(self):
        self.call("init")
        self.call("export")
        path = self.public/ledger_snapshot.FILE
        old = path.read_bytes()
        self.save(120)
        self.call("update")
        with patch("archive_io.os.replace",side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.call("export")
        self.assertEqual(path.read_bytes(),old)
        self.assertEqual(self.call("export"),120)

    def test_crash_before_and_after_guard_commit(self):
        self.call("init")
        self.save(120)
        code = """
from scripts import archive_guard as g
import os, sys
from pathlib import Path
real = g.load
def stop_on_readback(db,*args):
    result = real(db,*args)
    if result[0].head.height == 120:
        os._exit(71)
    return result
if sys.argv[4] == "before":
    g.load = stop_on_readback
g.operate(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),"update")
os._exit(72)
"""
        for when, status, height in (("before",71,60),("after",72,120)):
            result = subprocess.run([sys.executable,"-B","-c",code,str(self.root),
                                     str(self.native),str(self.folder),when], cwd=guard.ROOT,timeout=30)
            self.assertEqual(result.returncode,status)
            self.assertEqual(self.height(),height)

    def test_mirror_two_segments_and_reject_unlinked_tip(self):
        from importlib.util import find_spec
        from pow_header_candidate import ResearchHeader
        if not find_spec("zstandard"):
            self.skipTest("optional zstandard")
        src = self.root/"public-rolling"/"archive"
        self.save(120)
        self.call("init")
        with patch.object(guard.archive,"SEGMENT",60):
            for end in (60,120):
                rows = self.rows[end-60:end]
                parent = ResearchHeader.decode(rows[0][:120]).parent
                tip = ResearchHeader.decode(rows[-1][:120]).block_id
                guard.archive.archive(src,end,parent,tip,rows)
            for _ in range(2):
                guard.operate(self.root,self.native,self.folder,"export",self.public,2)
            for end in (60,120):
                dest = self.public/"archive"
                meta = guard.archive.offer(dest,end)
                obj = guard.archive.object_path(dest,meta["digest"])
                self.assertEqual(list(guard.archive.frames(obj,meta)),self.rows[end-60:end])
            path = guard.archive.index_path(src,120)
            path.write_text(path.read_text().replace(tip.hex(),"0"*64))
            with self.assertRaisesRegex(ValueError,"authenticated tip"):
                guard.operate(self.root,self.native,self.folder,"export",self.public,2)

    def test_staging_bridge_rejects_missing_links(self):
        chain = LinearAudit(oracle)
        with closing(sqlite3.connect(str(self.directory/"audit.sqlite3"))) as db:
            db.execute("CREATE TABLE spool(height INTEGER PRIMARY KEY,frame BLOB)")
            for i,frame in enumerate(self.rows,1):
                chain.accept(frame[:120],frame[120:],local_time=2**32)
                db.execute("INSERT INTO spool VALUES(?,?)",(i,frame))
            db.commit()
            correct = chain.ancestor_header(chain.tip,60).block_id
            chain.window.clear()
            self.assertEqual(guard.segment_tip(self.root,chain,60),correct)
            with db:
                db.execute("DELETE FROM spool WHERE height=90")
            with self.assertRaises(ValueError):
                guard.segment_tip(self.root,chain,60)

    def test_quarantine_blocks_existing_guard_export(self):
        self.call("init")
        (self.directory/"mismatch").touch()
        with self.assertRaisesRegex(ValueError,"quarantined"):
            self.call("export")
        self.assertFalse(list(self.public.iterdir()))


class StorageSampleTests(unittest.TestCase):
    def test_nested_files_and_sqlite_sidecars(self):
        from scripts.verify_archive_guard import storage_sample
        with TemporaryDirectory() as tmp:
            root, guard_dir, replica = [Path(tmp)/name for name in ("root", "guard", "public")]
            for folder in (root, guard_dir, replica):
                folder.mkdir()
            (root/"db").write_bytes(b"abcd")
            (root/"db-wal").write_bytes(b"xy")
            (replica/"nested").mkdir()
            (replica/"nested"/"file").write_bytes(b"abc")
            self.assertEqual(storage_sample(60, root, guard_dir, replica),
                             dict(height=60, local_bytes=6, guard_bytes=0, replica_bytes=3))
