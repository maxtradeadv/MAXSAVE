"""Populated desktop journal and a legacy relay with independent ordering."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from unittest import TestCase
from unittest.mock import patch

from test_mesh_resilience import (DesktopMesh, GENESIS, ResearchJournal, append, journal,
                                  online_node, oracle, release, serve, commitment)


class ActiveBranch(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = release.release.read_release(GENESIS)
        order = self.data["backupOrder"][:3236]
        rows = [self.data["entries"][i] for i in order]
        self.old = dict(entries=rows, frames=[self.data["frames"][i] for i in order],
                        tip=max(rows, key=lambda row: int(row[6]))[0])
        self.proofs = []

    def dest(self):
        def proof(key, raw):
            self.proofs.append(raw)
            return oracle(key, raw)
        return ResearchJournal(self.root/"dst", GENESIS, online_node.GENESIS_TIME,
                               online_node.INITIAL_TARGET, proof, pow_limit=online_node.POW_LIMIT,
                               disk_index=True, checkpoint=(bytes(32), bytes(32)), checkpoint_interval=60)

    def test_windows_legacy_cursor_and_active_suffix(self):
        with journal(self.root/"src") as src, self.dest() as db:
            self.assertTrue(release.release.install(src, self.data))
            self.assertTrue(release.release.install(db, self.old))
            self.assertEqual(db.chain._header_entry(db.chain.tip).height, 3090)
            for _ in range(38):
                append(src, int(time()))
            self.assertEqual(src.chain._header_entry(src.chain.tip).height, 3278)
            with serve(src) as url:
                mesh = DesktopMesh([url], GENESIS, timeout=5)
                self.addCleanup(mesh.close)
                mesh.active_first = True
                db.save_peer_progress(url, 64, bytes.fromhex(self.data["entries"][63][0]))
                with db.db:
                    db.db.execute("INSERT INTO peer_outbox VALUES (?)", (db.chain.tip,))
                original = mesh.request
                def legacy(address, path, body=None):
                    result = original(address, path, body)
                    if path == "status":
                        result.pop("mesh_prefix_v1", None)
                        result.pop("block_page_limit", None)
                    return result
                with patch.object(mesh, "request", side_effect=legacy):
                    self.assertTrue(mesh.sync(db, int(time())))
                    self.assertEqual(db.chain.tip, src.chain.tip)
                    self.assertEqual(commitment(db.chain), commitment(src.chain))
                    self.assertEqual(mesh.verified_tips[url], src.chain.tip)
                    self.assertEqual(len(self.proofs), 38)
                    self.assertEqual(db.load_peer_progress(url)[0], 127)
                    self.assertTrue(db.pending_delivery())
                    self.assertTrue(mesh.sync(db, int(time())))
                    self.assertEqual(db.load_peer_progress(url)[0], 191)
        with self.dest() as restored:
            self.assertEqual(restored.chain._header_entry(restored.chain.tip).height, 3278)
            self.assertTrue(restored.pending_delivery())

    def test_no_upgrade_on_wrong_branch_or_local_fork(self):
        with self.dest() as db:
            release.release.install(db, self.old)
            status = dict(genesis=GENESIS.hex(), database_ok=True, emission_version=4, branch_locator=True)
            self.assertFalse(release.bootstrap(db, lambda _: dict(status, common=GENESIS.hex()), status, advance=True))
            self.assertEqual(db.chain.tip.hex(), self.old["tip"])
            append(db, int(time()), enqueue=True)
            tip = db.chain.tip
            self.assertFalse(release.bootstrap(db, lambda _: self.fail(), status, advance=True))
            self.assertEqual(tip, db.chain.tip)
            self.assertTrue(db.pending_delivery())

    def test_incomplete_validation_does_not_grant_readiness(self):
        with journal(self.root/"src") as src, self.dest() as db:
            release.release.install(src, self.data)
            release.release.install(db, self.data)
            with serve(src) as url:
                mesh = DesktopMesh([url], GENESIS, timeout=5)
                self.addCleanup(mesh.close)
                mesh.active_first = True
                original = mesh.request

                def faulty(address, path, body=None):
                    result = original(address, path, body)
                    if path == "status":
                        result.pop("mesh_prefix_v1", None)
                        result.pop("block_page_limit", None)
                    if path.startswith("blocks?") and mesh.cursors[url] >= 8:
                        if failure == "disconnect":
                            raise OSError("lost connection")
                        result["blocks"][0]["id"] = "00" * 32
                    return result

                for failure in ("disconnect", "bad frame"):
                    with self.subTest(failure=failure), patch.object(mesh, "request", side_effect=faulty):
                        self.assertFalse(mesh.sync(db, int(time())))
                        self.assertNotIn(url, mesh.verified_tips)
                        self.assertEqual(db.load_peer_progress(url)[0], 8)
