"""Process loss while advancing the local audit receipt, with fixture proof oracle."""
from contextlib import closing
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from test_rolling_audit import AuditStore, oracle
import ledger_snapshot


CHILD = """
from pathlib import Path
import os
import sys
sys.path.insert(0, "tests")
from test_rolling_audit import AuditStore, LinearAudit, frames, oracle

chain = LinearAudit(oracle)
store = AuditStore(Path(sys.argv[1]), bytes(32), bytes(32))
stage = sys.argv[2]
def interrupt(sql):
    if sql.startswith(stage):
        os._exit(76)

for height, frame in enumerate(frames()[:120], 1):
    chain.accept(frame[:120], frame[120:], local_time=2**32)
    if height == 60:
        store.save(chain, candidate=True)
store.db.set_trace_callback(interrupt)
store.save(chain, candidate=True)
os._exit(77)
"""


class AuditCrash(unittest.TestCase):
    def test_progress_candidate_and_receipt_commit_together(self):
        for stage in ("INSERT OR REPLACE INTO last_receipt", "COMMIT", "after"):
            with self.subTest(stage=stage), TemporaryDirectory() as root:
                proc = subprocess.run([sys.executable, "-B", "-c", CHILD, root, stage],
                                      cwd=Path(__file__).resolve().parents[1], timeout=30)
                committed = stage == "after"
                self.assertEqual(proc.returncode, 77 if committed else 76)
                with closing(AuditStore(Path(root), bytes(32), bytes(32))) as store:
                    self.assertEqual(store.db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                    receipt, = store.db.execute("SELECT data FROM last_receipt").fetchone()
                    height, tip, _, _ = ledger_snapshot.authenticate(bytes(32), bytes(32), receipt)
                    self.assertEqual(height, 120 if committed else 60)
                    for name in ("candidate", "progress"):
                        chain = store.load(oracle, name)
                        self.assertEqual((chain.head.height, chain.tip), (height, tip))
