from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from staging import GENESIS, StagingChain, StagingPeerService, exercise, open_journal
from staging_wallet import address_for, create_wallet, open_wallet
from maxsave.online_history import incoming_history


def synthetic_proof(key, header):
    return bytes(32)


class StagingTests(unittest.TestCase):
    def test_rejects_non_staging_genesis(self):
        with self.assertRaisesRegex(ValueError, "staging genesis"):
            StagingChain(bytes(32), 0, 1, synthetic_proof)

    def test_remote_migration_and_durable_replay(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "receiver.sqlite3"
            wallet_dir = Path(directory) / "wallet"
            password = b"staging test password"
            address = address_for(create_wallet(wallet_dir, password))
            migration_key = open_wallet(wallet_dir, password)
            with open_journal(path, synthetic_proof, check_same_thread=False) as journal:
                with StagingPeerService(("127.0.0.1", 0), journal, GENESIS) as peer:
                    thread = Thread(target=peer.serve_forever)
                    thread.start()
                    try:
                        report = exercise(
                            f"http://127.0.0.1:{peer.server_port}/api/v2/",
                            synthetic_proof, migration_key=migration_key,
                        )
                    finally:
                        peer.shutdown()
                        thread.join()
            self.assertEqual(report["result"], "PASS")
            self.assertEqual(report["pre_activation_rejected_at"], 15)
            self.assertEqual(report["migration_height"], 16)
            self.assertEqual(report["migrated_address"], address)
            self.assertTrue(report["altered_signature_rejected"])
            self.assertEqual(report["staging_mempool"], "PASS")
            self.assertEqual(report["verified_height"], 17)
            self.assertGreater(int(report["recipient_atoms"]), 0)
            with open_journal(path, synthetic_proof) as restarted:
                self.assertEqual(restarted.chain.tip.hex(), report["tip"])
                self.assertEqual(restarted.chain.entries[restarted.chain.tip].height, 17)
                history = incoming_history(address, restarted.chain, restarted, GENESIS)
                self.assertEqual(len(history), 1)
                self.assertEqual(history[0]["height"], 16)
                self.assertGreater(int(history[0]["atoms"]), int(report["recipient_atoms"]))
