from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"engine-v2"))
from online_node import GENESIS, URL, PUBLIC_BACKUP_URL, CloudMinerRelay
from scripts.low_traffic import LowTrafficRelay, CachedDirectories, DIRECTORIES, PeerClient
from test_community_peer_network import journal, append


class TrafficTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = journal(Path(folder.name)/"journal.db")
        self.addCleanup(self.db.close)
        self.now = int(time.time())
        self.tip = append(self.db, self.now).block_id.hex()
        self.calls = []
        self.status = dict(genesis=GENESIS.hex(), emission_version=4, token_required=False,
                           database_ok=True, cached_blocks=0, journal_sequence=0, local_height=1,
                           local_tip=self.tip, branch_locator=True)
        def request(client, url, path, body=None):
            self.calls.append((url, path.split("?")[0]))
            return dict(self.status, tip=self.tip, common=self.tip, blocks=[], packages=[])
        transport = patch.object(PeerClient, "request", request)
        transport.start()
        self.addCleanup(transport.stop)

    def client(self, cls=LowTrafficRelay):
        client = cls(URL)
        client.discovery.next_refresh = float("inf")
        client.coin_checked = client.backup_active = client.backup_ready = True
        client.cached_blocks = None
        client.resumed.update(client.urls)
        return client

    def test_stable_minute_and_full_recheck(self):
        for cls, total in ((CloudMinerRelay, 72), (LowTrafficRelay, 33)):
            c = self.client(cls)
            self.calls.clear()
            with patch("scripts.low_traffic.monotonic") as clock:
                for i in range(12):
                    clock.return_value = 100+i*5
                    self.assertTrue(c.sync(self.db, self.now+i*5))
                    if not i % 2:
                        c.packages()
                self.assertEqual(len(self.calls), total)
                self.assertEqual(set(u for u, r in self.calls if r == "mempool"), set(c.urls))
                self.calls.clear()
                clock.return_value = 160
                self.assertTrue(c.sync(self.db, self.now+60))
                self.assertEqual(len(self.calls), 5)

    def test_changed_tip_never_trusted_or_requested_twice(self):
        c = self.client()
        c.sync(self.db, self.now)
        self.calls.clear()
        self.status["local_tip"] = "ff"*32
        c.sync(self.db, self.now+5)
        self.assertIn((PUBLIC_BACKUP_URL, "branch"), self.calls)
        self.assertEqual(len(self.calls), 5)
        self.assertFalse(c.backup_ready)
        self.assertEqual(self.db.chain.tip.hex(), self.tip)
        self.assertFalse(c.pending_status)

    def test_coin_change_and_capacity(self):
        c = self.client()
        c.sync(self.db, self.now)
        self.calls.clear()
        self.status.update(cached_blocks=4096, cache_limit=4096)
        c.sync(self.db, self.now+5)
        self.assertTrue(c.coin_full)
        self.assertIn((c.url, "blocks"), self.calls)
        self.assertEqual(self.calls.count((c.url, "status")), 1)

    def test_directory_caching(self):
        d = CachedDirectories(GENESIS)
        with patch("peer_discovery.public_json", return_value={"genesis":GENESIS.hex(), "peers":[]}) as read:
            with patch("scripts.low_traffic.monotonic") as clock:
                for minute in range(60):
                    clock.return_value = 60*minute
                    for url in DIRECTORIES:
                        d.read_list(url, "")
                self.assertEqual(read.call_count, 2)
                clock.return_value = 4000
                for url in DIRECTORIES:
                    d.read_list(url, "")
                self.assertEqual(read.call_count, 3)

    def test_model_and_restart_cost(self):
        from scripts.project_miner_load import rates
        self.assertAlmostEqual(rates(False)[0], 74.05)
        self.assertAlmostEqual(rates(True)[1]*1440, 1)
        self.assertAlmostEqual(rates(True, restarts=1)[1]*1440, 25)
        self.assertAlmostEqual(rates(True, full=2)[0]-rates(True)[0], 3)

    def test_timeout_reuses_failure_and_preserves_backup(self):
        c = self.client()
        self.assertTrue(c.sync(self.db, self.now))
        original = PeerClient.request
        attempts = []
        def unavailable(client, url, path, body=None):
            if url == c.url:
                attempts.append(path)
                raise TimeoutError()
            return original(client, url, path, body)
        with patch.object(PeerClient, "request", unavailable):
            self.assertTrue(c.sync(self.db, self.now+5))
        self.assertEqual(attempts, ["status"])
        self.assertTrue(c.backup_ready)
        self.assertFalse(c.pending_status)
