"""Exercise startup after a validator fingerprint change on a populated journal."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import mesh_release as mesh
from scripts.profile_miner import mesh_journal
import online_node as node


class MeshJournal(TestCase):
    def test_upgrade_reuses_only_pinned_history(self):
        data = mesh.release.read_release(node.GENESIS)
        for source in ("bundled", "cache", "invalid", "changed_frame"):
            with self.subTest(source=source), TemporaryDirectory() as folder:
                root = Path(folder)
                def proof(*args):
                    raise AssertionError("proof replay reached")
                args = (root/"trial.db", node.GENESIS, node.GENESIS_TIME, node.INITIAL_TARGET, proof)
                options = dict(pow_limit=node.POW_LIMIT, disk_index=True, checkpoint_interval=60,
                               checkpoint=(bytes(32), bytes(32)), release_resume=False)
                with node.ResearchJournal(*args, **options) as journal:
                    self.assertTrue(mesh.release.install(journal, data))
                    if source == "changed_frame":
                        with journal.db:
                            journal.db.execute("UPDATE lab_blocks SET payload=x'00' WHERE seq=1")
                options["checkpoint"] = (bytes(32), bytes([1])*32)
                cached = root/"recovered.json"
                cached.write_bytes(mesh.release.FILE.read_bytes() if source == "cache" else b"invalid")
                bundled = root/"absent" if source in ("cache", "invalid") else mesh.release.FILE
                with patch.object(mesh.release, "FILE", bundled), patch.object(mesh, "cache_path", return_value=cached):
                    if source in ("invalid", "changed_frame"):
                        error = (ValueError, "payload mismatch") if source == "changed_frame" else (AssertionError, "proof replay reached")
                        with self.assertRaisesRegex(*error):
                            mesh_journal(node.ResearchJournal)(*args, **options)
                    else:
                        with mesh_journal(node.ResearchJournal)(*args, **options) as db:
                            self.assertEqual(db.release_sequence, len(data["entries"]))
                            self.assertEqual(db.chain.tip.hex(), data["tip"])
