"""Interrupt the journal's real SQLite writers before and after commit."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import time
import unittest

from test_community_peer_network import append, journal


ROOT = Path(__file__).resolve().parents[1]
PEERS = ("https://one.example/api/v2/", "https://two.example/api/v2/")


def seed(path):
    with journal(path) as db:
        first = append(db, int(time()), enqueue=True)
        second = append(db, int(time()), enqueue=True)
        db.save_peer_progress(PEERS[0], 1, first.block_id)
        db.record_coin_page(PEERS[0], [(1, first.block_id)])
        db.acknowledge_peer_delivery(PEERS[0], first.block_id)
        db.acknowledge_peer_delivery(PEERS[1], first.block_id)
        db.acknowledge_peer_delivery(PEERS[0], second.block_id)


def operation(db, name):
    ident = db.chain.tip
    if name == "append":
        append(db, int(time()), enqueue=True)
    elif name == "cursor":
        db.save_peer_progress(PEERS[0], 2, ident)
    elif name == "prefix":
        db.record_coin_page(PEERS[0], [(2, ident)])
    elif name == "ack":
        db.acknowledge_peer_delivery(PEERS[1], ident)
    elif name == "finalize":
        db.finish_peer_deliveries(PEERS)
    else:
        raise ValueError(name)


def state(path):
    with journal(path) as db:
        if db.db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise AssertionError("invalid SQLite journal after reopening")
        return (
            db.chain.tip,
            db.db.execute("SELECT seq,block_id FROM lab_blocks ORDER BY seq").fetchall(),
            db.pending_delivery(),
            db.load_peer_progress(PEERS[0]),
            db.coin_prefix(PEERS[0]),
            db.db.execute("SELECT url,block_id FROM peer_delivery_ack ORDER BY url,block_id").fetchall(),
        )


CHILD = """
import os
from pathlib import Path
import sys

sys.path.insert(0, "tests")
from test_journal_writer_crash import journal, operation

with journal(Path(sys.argv[1])) as db:
    if sys.argv[3] == "before":
        db.db.set_trace_callback(lambda sql: os._exit(71) if sql == "COMMIT" else None)
    operation(db, sys.argv[2])
    if sys.argv[3] == "after":
        os._exit(72)
"""


class JournalWriterCrash(unittest.TestCase):
    def test_each_writer_recovers_at_commit_boundary(self):
        for name in ("append", "cursor", "prefix", "ack", "finalize"):
            with self.subTest(writer=name), TemporaryDirectory() as tmp:
                root = Path(tmp)
                baseline, before, after = (root / name for name in ("baseline", "before", "after"))
                for path in (baseline, before, after):
                    seed(path)
                initial = state(baseline)
                with journal(baseline) as db:
                    operation(db, name)
                expected = state(baseline)
                self.assertNotEqual(initial, expected)

                for path, phase, code, outcome in ((before, "before", 71, initial),
                                                   (after, "after", 72, expected)):
                    run = subprocess.run([sys.executable, "-B", "-c", CHILD, str(path), name, phase],
                                         cwd=ROOT, timeout=30)
                    self.assertEqual(run.returncode, code, phase)
                    self.assertEqual(state(path), outcome, phase)

                # Re-run the interrupted writer after recovery.
                with journal(before) as db:
                    operation(db, name)
                self.assertEqual(state(before), expected)
