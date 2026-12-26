from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from time import time
import unittest
from unittest.mock import patch

from scripts.journal_copy import stage
from test_community_peer_network import journal, append


class JournalCopy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root/"v2.sqlite3"
        self.backup = self.root/"backup"

    def test_live_wal_restore_preserves_pending_and_replays(self):
        with journal(self.source) as src:
            src.db.execute("PRAGMA journal_mode=WAL")
            append(src, int(time()), enqueue=True)
            tip = src.chain.tip
            report = stage(self.source, self.backup)
            self.assertEqual(report["pending"], 1)
            append(src, int(time()))
        snap = self.backup/"snapshot.sqlite3"
        restored = self.root/"replay"
        self.assertEqual(stage(snap, restored, report["sha256"]), report)
        with journal(restored/"v2.sqlite3") as dst:
            self.assertEqual(dst.chain.tip, tip)
            self.assertTrue(dst.pending_delivery())
        with self.assertRaises(FileExistsError):
            stage(snap, self.root, report["sha256"])
        with journal(self.source) as src:
            self.assertNotEqual(src.chain.tip, tip)
        snap.write_bytes(snap.read_bytes()[:256])
        with self.assertRaises(ValueError):
            stage(snap, self.root/"bad", report["sha256"])
        self.assertFalse((self.root/"bad/v2.sqlite3").exists())

    def test_termination_before_publication_and_retry(self):
        with journal(self.source) as src:
            append(src, int(time()), enqueue=True)
        code = """
from scripts import journal_copy as jc
import sys, os
jc.os.link = lambda *args: os._exit(73)
jc.stage(jc.Path(sys.argv[1]), jc.Path(sys.argv[2]))
"""
        run = subprocess.run([sys.executable, "-B", "-c", code, str(self.source), str(self.backup)],
                             cwd=Path(__file__).resolve().parents[1], timeout=20)
        self.assertEqual(run.returncode, 73)
        self.assertFalse((self.backup/"snapshot.sqlite3").exists())
        self.assertEqual(stage(self.source, self.root/"retry")["pending"], 1)

    def test_missing_block_rejected(self):
        with journal(self.source) as src:
            append(src, int(time()), enqueue=True)
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("DELETE FROM lab_blocks")
        with self.assertRaises(ValueError):
            stage(self.source, self.backup)
        self.assertFalse((self.backup/"snapshot.sqlite3").exists())

    def test_replay_is_required_before_publication_and_preserves_restored_bytes(self):
        with journal(self.source) as src:
            tip = append(src, int(time()), enqueue=True).block_id.hex()
        native = self.root / "fixture-engine"
        native.touch()
        snapshot = self.backup / "snapshot.sqlite3"
        report = stage(self.source, self.backup)
        with patch("randomx_native_session.NativeSession") as session:
            session.return_value.return_value = bytes(32)
            restored = self.root / "restored"
            verified = stage(snapshot, restored, report["sha256"], native=native, expected_tip=tip)
            self.assertEqual(verified, dict(report, verified_height=1, verified_tip=tip))
            self.assertEqual((restored / "v2.sqlite3").read_bytes(), snapshot.read_bytes())
            session.return_value.assert_called_once()
            session.return_value.close.assert_called_once()
            wrong = self.root / "wrong-tip"
            with self.assertRaisesRegex(ValueError, "expected tip"):
                stage(snapshot, wrong, report["sha256"], native=native, expected_tip="0"*64)
            self.assertFalse((wrong / "v2.sqlite3").exists())
            # A matching file digest and intact SQLite structure are insufficient.
            with closing(sqlite3.connect(snapshot)) as db, db:
                db.execute("UPDATE lab_blocks SET payload=?", (b"invalid",))
            damaged = self.root / "wrong-payload"
            with self.assertRaisesRegex(ValueError, "payload mismatch"):
                stage(snapshot, damaged, sha256(snapshot.read_bytes()).hexdigest(), native=native)
            self.assertFalse((damaged / "v2.sqlite3").exists())
