"""Accelerate the production maintenance schedule over disposable SQLite journals."""
from contextlib import closing, ExitStack
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import journal_copy, prune_miner, storage_trend
from test_community_peer_network import journal


class StorageDurability(unittest.TestCase):
    def test_week_and_month(self):
        for days in (7, 30):
            with self.subTest(days=days), tempfile.TemporaryDirectory() as directory:
                result = self.simulate(Path(directory), days)
                print(json.dumps(dict(simulated_days=days, **result)), flush=True)

    def simulate(self, root, days):
        journal_path = root / "v2.sqlite3"
        proof_path = root / "verified-proof-cache" / "proof-cache.sqlite3"
        proof_path.parent.mkdir()
        with journal(journal_path):
            pass
        with closing(sqlite3.connect(proof_path)) as db, db:
            db.execute("CREATE TABLE proofs(id BLOB PRIMARY KEY, digest BLOB NOT NULL, mac BLOB NOT NULL)")
            db.executemany("INSERT INTO proofs VALUES(?,zeroblob(32),zeroblob(32))",
                           ((i.to_bytes(32, "big"),) for i in range(10_000)))

        block_id = bytes(32)
        with closing(sqlite3.connect(journal_path)) as db, db:
            db.execute("INSERT INTO lab_blocks VALUES(1,?,zeroblob(120),zeroblob(64))", (block_id,))
            db.execute("INSERT INTO peer_outbox VALUES(?)", (block_id,))
            db.execute("INSERT INTO peer_delivery_ack VALUES('test',?)", (block_id,))

        rows = []
        elapsed = 0
        with ExitStack() as locks:
            def wait(seconds):
                nonlocal elapsed
                first = elapsed // 60 + 2
                elapsed += seconds
                stop = elapsed // 60 + 2
                # Storage workload at one block and cached proof per minute.
                ids = [(i.to_bytes(32, "big"),) for i in range(first, stop)]
                with closing(sqlite3.connect(journal_path)) as db, db:
                    db.executemany(
                        "INSERT INTO lab_blocks(block_id,raw,payload) VALUES(?,zeroblob(120),zeroblob(64))", ids)
                    db.executemany("INSERT INTO peer_delivery_ack VALUES('test',?)", ids)
                with closing(sqlite3.connect(proof_path)) as db, db:
                    db.executemany(
                        "INSERT INTO proofs VALUES(?,zeroblob(32),zeroblob(32))",
                        ((i.to_bytes(32, "big"),) for i in range(first+9998, stop+9998)))
                if len(rows) in (5, 6, 7):
                    locks.enter_context(prune_miner.wallet_writer(root))

            def emit(line, *, flush):
                self.assertTrue(flush)
                rows.append(line)
                locks.close()

            clock = SimpleNamespace(time=lambda: elapsed)
            with patch.object(prune_miner, "time", clock):
                prune_miner.periodic(root, hours=6, days=days, apply=True, wait=wait, emit=emit)

        summary = storage_trend.summarize(rows)
        self.assertEqual(summary["elapsed_seconds"], days * 86400)
        self.assertEqual(summary["samples"], days * 4 + 1)
        self.assertEqual(summary["busy_samples"], 3)
        self.assertEqual(summary["longest_gap_seconds"], 21600)
        samples = [json.loads(line) for line in rows]
        blocks = days * 1440
        for key in ("removed_acks", "removed_proofs"):
            self.assertEqual(sum(s.get(key, 0) for s in samples), blocks)
            self.assertEqual(max(s.get(key, 0) for s in samples), prune_miner.BATCH)
        with closing(sqlite3.connect(journal_path)) as db:
            self.assertEqual(db.execute("SELECT block_id FROM peer_outbox").fetchall(), [(block_id,)])
            self.assertEqual(db.execute("SELECT block_id FROM peer_delivery_ack").fetchall(), [(block_id,)])
        with closing(sqlite3.connect(proof_path)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("SELECT id FROM proofs ORDER BY id").fetchall(),
                             [(i.to_bytes(32, "big"),) for i in range(blocks, blocks+10_000)])
        backup = journal_copy.stage(journal_path, root / "backup")
        restored = journal_copy.stage(root / "backup" / "snapshot.sqlite3",
                                      root / "restore", backup["sha256"])
        self.assertEqual(restored, backup)
        self.assertEqual(restored["sequence"], blocks + 1)
        self.assertEqual(restored["pending"], 1)
        tracked = samples[-1]["files"]
        cache_file = "verified-proof-cache/proof-cache.sqlite3"
        self.assertLessEqual(max(s["files"][cache_file] for s in samples), 2*samples[0]["files"][cache_file])
        return dict(summary, journal_bytes=tracked["v2.sqlite3"],
                    proof_cache_bytes=tracked[cache_file],
                    journal_rows=restored["sequence"], pending=restored["pending"])
