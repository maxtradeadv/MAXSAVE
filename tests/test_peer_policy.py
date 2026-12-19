import os
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"engine-v2")]
from peer_policy import Policy, subnet
from peer_discovery import CommunityDiscovery
from online_node import CloudMinerRelay, URL
from scripts.archive_transition import previous_rules, upgrade
from history_audit import AuditStore
from archive_node import recover_segment, resume_follower
from ledger_snapshot import authenticate
from scripts.verify_dynamic_snapshot import trusted_base


def entry(work, height=10):
    return SimpleNamespace(cumulative_work=work, height=height, block_id=bytes([work])*32)


class PolicyTests(unittest.TestCase):
    def test_diversity_and_single_network(self):
        p = Policy()
        groups = dict(a=subnet("8.8.8.8"), b=subnet("::ffff:8.8.1.1"), c=subnet("2606:4700::1"))
        self.assertEqual(groups["a"], groups["b"])
        self.assertEqual(groups["c"], subnet("2606:4700:abcd::1"))
        self.assertEqual(p.choose("abc", groups, 2), ["a", "c"])
        self.assertFalse(p.concentrated)
        self.assertEqual(p.choose("ab", groups, 2), ["a", "b"])
        self.assertTrue(p.concentrated)
        self.assertEqual(p.choose("a", groups, 3), ["a"])

    def test_work_stale_and_rotation(self):
        p = Policy()
        for u, work in zip("abc", (1, 3, 2)):
            p.validated(u, entry(work), entry(3))
        self.assertEqual(p.anchors(), ["b", "c"])
        p.validated("b", entry(3), entry(4, 13))
        self.assertEqual(p.anchors(), ["c", "a"])
        with patch("peer_policy.monotonic", return_value=1) as clock:
            self.assertEqual(p.choose("abcde", {}, 3), ["c", "a", "d"])
            clock.return_value = 2401
            self.assertNotIn("b", p.choose("abcde", {}, 3))

    def test_backoff_expiry_and_rehabilitation(self):
        p = Policy()
        with patch("peer_policy.monotonic", return_value=1) as clock:
            p.invalid("a")
            self.assertFalse(p.blocked("a"))
            for delay in (900, 1800, 3600, 7200, 14400, 28800, 57600, 86400, 86400):
                p.invalid("a")
                self.assertEqual(p.choose("ab", {}, 3), ["b"])
                clock.return_value += delay
                self.assertFalse(p.blocked("a"))
            p.validated("a", entry(1), entry(1))
            p.invalid("a")
            self.assertFalse(p.blocked("a"))

    def test_only_validated_hints_outlive_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"peers"
            d = CommunityDiscovery(bytes(32), cache_path=path)
            d.confirmed = dict(a=10, b=10)
            d.policy.validated("b", entry(1), entry(1))
            d.save_hints()
            os.utime(path, (100, 100))
            with patch("peer_discovery.time", return_value=2000):
                fresh = CommunityDiscovery(bytes(32), cache_path=path)
                self.assertEqual(fresh.cached_hints(), ("b",))
                self.assertEqual(fresh.known(), ())
                self.assertEqual(fresh.policy.anchors(), [])

    def test_probe_is_bounded_when_primary_healthy(self):
        miner = CloudMinerRelay(URL)
        client = Mock(urls=["a", "b"])
        client.sync_branch.side_effect = [TimeoutError(), entry(3)]
        journal = Mock()
        journal.load_peer_progress.return_value = None
        journal.chain._header_entry.return_value = entry(3)
        miner.next_comparison = float("inf")
        miner.discovery.policy.concentrated = True
        with patch.object(miner.discovery, "poll", return_value=client), patch.object(
                miner, "sync_coin", return_value=True), patch("online_node.time.monotonic", return_value=1) as clock:
            for t in (1, 2, 601):
                clock.return_value = t
                self.assertTrue(miner.sync(journal, t))
        self.assertEqual([c.args[1] for c in client.sync_branch.call_args_list], ["a", "b"])
        self.assertEqual(miner.discovery.policy.anchors(), ["b"])

    def test_older_progress_cannot_displace_newer_local_checkpoint(self):
        store = Mock()
        old, newer = Mock(), Mock()
        old.head = entry(1, 59)
        newer.head = entry(2, 60)
        store._checked_startup = False
        store.load.side_effect = [newer, None]
        store.db.execute.return_value.fetchone.return_value = (60,)
        store.db.__enter__ = Mock()
        store.db.__exit__ = Mock(return_value=False)
        with patch("archive_node.resume_slots", return_value=iter([("progress", old)])):
            self.assertIs(resume_follower(store, None), newer)
        store.save.assert_called_once_with(newer)

    @patch.dict(sys.modules, {"zstandard": SimpleNamespace(ZstdError=RuntimeError)})
    def test_segment_rotation_retains_trusted_bounds(self):
        with tempfile.TemporaryDirectory() as folder, patch("rolling_archive.download",
                side_effect=[TimeoutError(), {"digest": "a"*64}]) as download:
            recover_segment(SimpleNamespace(urls=["a", "b"]), Path(folder), 20000, bytes(32), bytes(32))
            self.assertEqual([c.args[1] for c in download.call_args_list], ["b", "a"])
            self.assertEqual(download.call_args_list[0].args[2:], download.call_args_list[1].args[2:])

    def test_transition_validates_old_mac_and_receipt(self):
        native = ROOT/"AGENTS.md"
        old = previous_rules(native)
        self.assertIsNotNone(old)
        proof = lambda *args: bytes(32)
        with tempfile.TemporaryDirectory() as folder, closing(AuditStore(Path(folder),bytes(32),old)) as store:
            base = trusted_base(proof)
            store.save(base, candidate=True)
            store.rules = bytes([2])*32
            upgrade(store, proof, ROOT/"README.md")
            with self.assertRaises(ValueError):
                store.load(proof)
            store.db.execute("UPDATE slots SET data=zeroblob(64) WHERE name='progress'")
            upgrade(store, proof, native)
            with self.assertRaises(ValueError):
                store.load(proof)
            self.assertEqual(store.load(proof,"candidate").tip, base.tip)
            record, = store.db.execute("SELECT data FROM last_receipt").fetchone()
            authenticate(store.secret, store.rules, record)
