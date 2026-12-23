"""Offline maintenance uses disposable journals and never starts a miner."""
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import prune_miner as prune


class StorageMaintenance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.journal = self.root / "v2.sqlite3"
        self.cache = self.root / "verified-proof-cache" / "proof-cache.sqlite3"
        self.cache.parent.mkdir()
        with closing(sqlite3.connect(str(self.journal))) as db, db:
            db.executescript("""
                CREATE TABLE lab_blocks(seq INTEGER PRIMARY KEY, raw);
                CREATE TABLE peer_outbox(block_id BLOB PRIMARY KEY);
                CREATE TABLE peer_delivery_ack(url TEXT,block_id BLOB,PRIMARY KEY(url,block_id));
                INSERT INTO lab_blocks VALUES(1,'replay');
                INSERT INTO peer_outbox VALUES(1);
                INSERT INTO peer_delivery_ack VALUES('active',1);
            """)
            db.executemany("INSERT INTO peer_delivery_ack VALUES('expired',?)",
                           ((i,) for i in range(2, 1005)))
        with closing(sqlite3.connect(str(self.cache))) as db, db:
            db.execute("PRAGMA auto_vacuum=NONE")
            db.execute("CREATE TABLE proofs(id BLOB PRIMARY KEY,digest BLOB,mac BLOB)")
            db.executemany("INSERT INTO proofs VALUES(?,zeroblob(32),zeroblob(32))",
                           ((i,) for i in range(11003)))

    def check_retained(self):
        with closing(sqlite3.connect(str(self.journal))) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(db.execute("SELECT * FROM lab_blocks").fetchall(), [(1, "replay")])
            self.assertEqual(db.execute("SELECT * FROM peer_outbox").fetchall(), [(1,)])
            self.assertEqual(db.execute("SELECT * FROM peer_delivery_ack").fetchall(), [("active", 1)])
        with closing(sqlite3.connect(str(self.cache))) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(db.execute("SELECT count(*),min(id),max(id) FROM proofs").fetchone(),
                             (10000, 1003, 11002))

    def test_periodic_samples_skip_busy_writer_and_keep_replay(self):
        rows, waits = [], []
        def record(line, flush):
            self.assertTrue(flush)
            rows.append(json.loads(line))
        with patch.object(prune, "maintain", side_effect=prune.WalletWriterBusy):
            prune.periodic(self.root, 24, 7, apply=True, wait=waits.append, emit=record)
        self.assertEqual(waits, [86400]*7)
        self.assertEqual([r["status"] for r in rows], ["busy"]*8)
        prune.periodic(self.root, 24, 7, apply=True, wait=waits.append, emit=record)
        self.assertEqual(rows[8]["removed_acks"], 1000)
        self.assertEqual(rows[9]["removed_acks"], 3)
        self.check_retained()

    def test_month_is_read_only_by_default(self):
        rows = []
        with patch.object(prune, "maintain") as maintain:
            prune.periodic(self.root, 24, 30, wait=lambda _: None,
                           emit=lambda line, flush: rows.append(json.loads(line)))
            maintain.assert_not_called()
        self.assertEqual(len(rows), 31)

    def test_schedule_and_report(self):
        cmd = [sys.executable, "-B", str(SCRIPTS / "prune_miner.py"), "--root", str(self.root),
               "--scheduled", "--report"]
        report = json.loads(subprocess.check_output(cmd))
        self.assertEqual(report["status"], "eligible")
        self.assertEqual(report["total_bytes"], self.journal.stat().st_size + self.cache.stat().st_size)
        self.assertEqual(report["old_proofs"], 1000)
        with prune.wallet_writer(self.root):
            busy = json.loads(subprocess.check_output(cmd + ["--apply"]))
            self.assertEqual(busy["status"], "busy")
            self.assertIsNone(busy["change_bytes"])
            self.assertIsNone(busy["reusable_bytes"])
        self.assertEqual(prune.maintain(self.root), (1003, 1003))
        for count in (1000, 3, 0):
            self.assertEqual(prune.maintain(self.root, apply=True, scheduled=True), (count, count))
        self.check_retained()

    def test_reusable_pages_and_compacted_footprint(self):
        cmd = [sys.executable, "-B", str(SCRIPTS / "prune_miner.py"), "--root", str(self.root),
               "--report", "--apply"]
        before = prune.footprint(self.root)["total_bytes"]
        removed = json.loads(subprocess.check_output(cmd))
        self.assertEqual(removed["before_bytes"], before)
        self.assertEqual(removed["change_bytes"], removed["total_bytes"] - before)
        self.assertGreater(removed["reusable_bytes"][self.cache.name], 0)
        self.check_retained()

        compacted = json.loads(subprocess.check_output(cmd + ["--compact"]))
        self.assertEqual(compacted["before_bytes"], removed["total_bytes"])
        self.assertLess(compacted["change_bytes"], 0)
        self.assertEqual(compacted["total_bytes"], prune.footprint(self.root)["total_bytes"])
        self.assertEqual(compacted["reusable_bytes"], {self.journal.name: 0, self.cache.name: 0})
        self.check_retained()

    def test_low_space_and_compaction_rejected(self):
        with patch.object(prune.shutil, "disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaisesRegex(ValueError, "insufficient"):
                prune.maintain(self.root, apply=True, scheduled=True)
        with self.assertRaisesRegex(ValueError, "compact"):
            prune.maintain(self.root, apply=True, compact=True, scheduled=True)
        self.assertEqual(prune.maintain(self.root), (1003, 1003))

    def test_interrupted_transactions(self):
        # Stop a real child at SQLite COMMIT, once per database. A tiny page
        # cache encourages dirty pages to spill before the process exits.
        child = """
import os, sqlite3, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import prune_miner
connect = sqlite3.connect
def instrument(path, *args, **kwargs):
    db = connect(path, *args, **kwargs)
    if sys.argv[3] in str(path):
        db.execute("PRAGMA cache_size=3")
        db.set_trace_callback(lambda sql: os._exit(73) if sql == "COMMIT" else None)
    return db
sqlite3.connect = instrument
prune_miner.maintain(Path(sys.argv[2]), apply=True, scheduled=True)
"""
        for target in ("v2.sqlite3", "proof-cache.sqlite3"):
            result = subprocess.run([sys.executable, "-B", "-c", child, str(SCRIPTS),
                                     str(self.root), target], timeout=30)
            self.assertEqual(result.returncode, 73)
            # Open read/write for SQLite hot journal recovery.
            for path, table, expected in [(self.journal, "peer_delivery_ack",
                                          1004 if target == "v2.sqlite3" else 4),
                                         (self.cache, "proofs", 11003)]:
                with closing(sqlite3.connect(str(path))) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM " + table).fetchone()[0], expected)
        self.assertEqual(prune.maintain(self.root, apply=True, scheduled=True), (3, 1000))
        self.assertEqual(prune.maintain(self.root, apply=True, scheduled=True), (0, 3))
        self.check_retained()

    def test_growth_samples_include_wal_without_opening_db(self):
        from storage_trend import summarize
        cmd = [sys.executable, "-B", str(SCRIPTS / "prune_miner.py"), "--root", str(self.root), "--sample"]
        first = json.loads(subprocess.check_output(cmd))
        wal = self.journal.with_name("v2.sqlite3-wal")
        wal.write_bytes(bytes(512))
        second = json.loads(subprocess.check_output(cmd))
        self.assertEqual(wal.stat().st_size, 512)
        second["timestamp"] = first["timestamp"] + 86400
        result = summarize(map(json.dumps, [first, second]))
        self.assertEqual(result["change_bytes"], 512)
        self.assertEqual(result["peak_sample_bytes"], first["total_bytes"] + 512)
        with self.assertRaises(ValueError):
            summarize(map(json.dumps, [second, first]))

    def test_periodic_busy_sql_and_audit_footprint(self):
        from storage_trend import summarize
        audit = self.root/"historical-audit"
        audit.mkdir()
        initial = prune.footprint(self.root)["total_bytes"]
        (audit/"audit.sqlite3").write_bytes(bytes(512))
        self.assertEqual(prune.footprint(self.root)["total_bytes"], initial+512)
        rows = []
        with closing(sqlite3.connect(self.journal)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            prune.periodic(self.root, 24, 7, apply=True, wait=lambda _: None,
                           emit=lambda line, **kw: rows.append(json.loads(line)))
        for i, row in enumerate(rows):
            row["timestamp"] = i*86400
        summary = summarize(map(json.dumps, rows))
        self.assertEqual(summary["busy_samples"], 8)
        self.assertEqual(summary["longest_gap_seconds"], 86400)
        self.assertEqual(prune.maintain(self.root), (1003, 1003))
