"""Real journal transitions with a deterministic test proof backend."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from test_rolling_audit import frames, LinearAudit, oracle
from test_rolling_exchange import Peer
from history_audit import AuditStore, audit
from rolling_state import encode
from peer_service import PeerService
from peer_v2 import PeerClient
import ledger_snapshot as snapshots


class LedgerSnapshotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = frames()[:125]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.public = self.root/"public"
        self.peer = Peer(self.public)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE lab_blocks(block_id BLOB PRIMARY KEY,raw BLOB,payload BLOB)")
        self.client = AuditStore(self.root,b"a"*32,b"v"*32)
        self.addCleanup(self.client.close)
        self.chain = LinearAudit(oracle)
        directory = self.root/"publisher"
        directory.mkdir()
        with closing(AuditStore(directory,b"b"*32,b"v"*32,publish_dir=self.public)) as store:
            for height,frame in enumerate(self.frames,1):
                entry=self.chain.accept(frame[:120],frame[120:],local_time=2**32)
                self.db.execute("INSERT INTO lab_blocks VALUES (?,?,?)",(entry.block_id,frame[:120],frame[120:]))
                if height%60==0:
                    store.save(self.chain,candidate=True)
                    self.client.save(self.chain,candidate=True)
        self.client.db.execute("UPDATE slots SET data=zeroblob(50)")
        self.client.db.commit()

    def test_discover_only_after_local_receipt_check(self):
        calls = []
        def discover():
            calls.append(1)
            return self.peer
        with patch.object(self.client, "secret", b"x"*32), self.assertRaises(ValueError):
            self.client.recover_snapshot(None, oracle, discover=discover)
        self.assertFalse(calls)
        restored = self.client.recover_snapshot(None, oracle, discover=discover)
        self.assertEqual(restored.head.height,120)
        self.assertEqual(calls,[1])
        with self.assertRaisesRegex(ValueError,"local audit state"):
            self.client.recover_snapshot(None, oracle, discover=discover)
        self.assertEqual(calls,[1])

    def test_restore_over_http_then_audit_only_suffix(self):
        with PeerService(("127.0.0.1",0),None,self.chain.anchor_id) as service:
            service.rolling_dir=self.public
            thread=threading.Thread(target=service.serve_forever,daemon=True)
            thread.start()
            try:
                url="http://127.0.0.1:%d/api/v2/"%service.server_port
                client=PeerClient([url],self.chain.anchor_id)
                with patch.object(snapshots,"CHUNK",4096):
                    recovered=self.client.recover_snapshot(client,oracle)
            finally:
                service.shutdown()
                thread.join()
        self.assertEqual(recovered.head.height,120)
        self.assertEqual(len(list(self.public.iterdir())),1)
        calls=[]
        target=(self.chain.tip,125,sha256(encode(self.chain,self.chain.tip)).digest())
        audit(self.db,self.client,lambda *args:calls.append(1) or oracle(),target,threading.Event(),print)
        self.assertEqual(len(calls),5)
        self.assertEqual(self.client.load(oracle).head,self.chain.head)
        with self.assertRaisesRegex(ValueError,"normal resume"):
            self.client.recover_snapshot(self.peer,oracle)
        self.assertFalse(self.peer.calls)

    def test_no_first_use_trust_or_foreign_receipt(self):
        self.client.secret=b"x"*32
        with self.assertRaisesRegex(ValueError,"invalid local"):
            self.client.recover_snapshot(self.peer,oracle)
        self.client.secret=b"a"*32
        self.client.rules=b"x"*32
        with self.assertRaisesRegex(ValueError,"invalid local"):
            self.client.recover_snapshot(self.peer,oracle)
        self.client.reset()
        with self.assertRaisesRegex(ValueError,"no local"):
            self.client.recover_snapshot(self.peer,oracle)
        self.assertFalse(self.peer.calls)

    def test_corrupt_and_truncated_payload_never_parsed_or_saved(self):
        path=self.public/snapshots.FILE
        original=path.read_bytes()
        with patch.object(LinearAudit,"from_verified",side_effect=AssertionError("parsed remote data")):
            for bad in (original[:-1],original[:-1]+bytes([original[-1]^1]),original[:20]):
                path.write_bytes(bad)
                with self.assertRaisesRegex(ValueError,"no peer"):
                    self.client.recover_snapshot(self.peer,oracle)
        self.assertEqual(self.client.db.execute("SELECT data FROM slots WHERE name='candidate'").fetchone()[0],bytes(50))

    def test_bad_peer_then_honest_peer(self):
        class Mixed(Peer):
            urls=["bad","ok"]
            def request(self,url,path):
                if url=="bad":
                    return {"offset":False,"data":"AA=="}
                return super().request(url,path)
        self.assertEqual(self.client.recover_snapshot(Mixed(self.public),oracle).head.height,120)

    def test_reject_unknown_ranges_or_stale_digest(self):
        for query in ("","offset=0&digest="+"0"*64,"offset=-1&digest="+"f"*64,
                      "offset=1&offset=0&digest=x","offset=0&digest=../wallet"):
            with self.assertRaises(ValueError):
                snapshots.serve(self.public,query)

    def test_snapshot_rotation_during_transfer_keeps_local_slots_intact(self):
        path = self.public/snapshots.FILE
        original = path.read_bytes()
        calls = []
        class RotatingPeer(Peer):
            def request(self, url, resource):
                page = super().request(url, resource)
                calls.append(resource)
                if len(calls)==1:
                    # The next request must reject the changed digest.
                    changed = bytearray(original)
                    changed[snapshots.HEADER.size-1] ^= 1
                    path.write_bytes(changed)
                return page
        with patch.object(snapshots,"CHUNK",4096):
            with self.assertRaisesRegex(ValueError,"no peer"):
                self.client.recover_snapshot(RotatingPeer(self.public),oracle)
        self.assertEqual(len(calls),1)
        self.assertEqual(self.client.db.execute("SELECT data FROM slots WHERE name='candidate'").fetchone()[0],bytes(50))
        path.write_bytes(original)
        self.assertEqual(self.client.recover_snapshot(self.peer,oracle).head.height,120)

    def test_restore_command_respects_quarantine_and_missing_key(self):
        from types import SimpleNamespace
        from archive_node import run
        args = SimpleNamespace(root=self.root,action="restore-audit",peer=["peer"])
        directory = self.root/"historical-audit"
        directory.mkdir()
        (directory/"audit.sqlite3").touch()
        marker=directory/"mismatch"
        marker.write_text("conflicting ledger")
        with patch("archive_node.clients",side_effect=AssertionError("unexpected network")):
            with self.assertRaisesRegex(ValueError,"quarantined"):
                run(args,oracle)
            self.assertEqual(marker.read_text(),"conflicting ledger")
            marker.unlink()
            with self.assertRaisesRegex(ValueError,"missing local chainstate key"):
                run(args,oracle)
            self.assertFalse((self.root/"chainstate").exists())
