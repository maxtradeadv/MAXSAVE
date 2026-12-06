from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from staging import GENESIS, PeerService, StagingChain, exercise, open_journal


def synthetic_proof(key, header):
    return bytes(32)


class StagingTests(unittest.TestCase):
    def test_rejects_non_staging_genesis(self):
        with self.assertRaisesRegex(ValueError, "staging genesis"):
            StagingChain(bytes(32), 0, 1, synthetic_proof)

    def test_remote_migration_and_durable_replay(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "receiver.sqlite3"
            with open_journal(path, synthetic_proof, check_same_thread=False) as journal:
                with PeerService(("127.0.0.1", 0), journal, GENESIS) as peer:
                    thread = Thread(target=peer.serve_forever)
                    thread.start()
                    try:
                        report = exercise(f"http://127.0.0.1:{peer.server_port}/api/v2/", synthetic_proof)
                    finally:
                        peer.shutdown()
                        thread.join()
            self.assertEqual(report["result"], "PASS")
            self.assertEqual(report["pre_activation_rejected_at"], 15)
            self.assertEqual(report["migration_height"], 16)
            self.assertTrue(report["altered_signature_rejected"])
            self.assertEqual(report["verified_height"], 17)
            self.assertGreater(int(report["recipient_atoms"]), 0)
            with open_journal(path, synthetic_proof) as restarted:
                self.assertEqual(restarted.chain.tip.hex(), report["tip"])
                self.assertEqual(restarted.chain.entries[restarted.chain.tip].height, 17)
