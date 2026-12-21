import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from test_community_peer_network import journal, append, serve
from online_node import GENESIS, URL, PUBLIC_BACKUP_URL
from peer_v2 import PeerClient
from scripts.peer_pipeline import PeerPipeline, CloudPipeline


class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.now = int(time.time())
        self.db = journal(self.root/"local.db")
        self.addCleanup(self.db.close)

    def client(self, urls):
        client = PeerPipeline(urls, GENESIS, timeout=1)
        self.addCleanup(client.close)
        return client

    def test_independent_relay_round_trip_without_official_services(self):
        with journal(self.root/"other.db") as remote, serve(remote, None) as url:
            with patch("peer_discovery.public_json", side_effect=AssertionError("directory contacted")):
                first = append(remote, self.now)
                c = self.client([url])
                self.assertTrue(c.sync(self.db, self.now))
                self.assertEqual(first.block_id, self.db.chain.tip)
                c.next_status = c.next_packages = 0
                c.prefetch()
                c.prefetch()
                self.assertEqual(len(c.reads), 2)
                self.assertTrue(c.sync(self.db, self.now))
                self.assertEqual(c.packages(), [])
                self.assertFalse(c.reads)
                second = append(self.db, self.now, enqueue=True)
                c.flush_deliveries(self.db)
                self.assertEqual(c.sends[url].result(5), [second.block_id])
                self.assertTrue(self.db.pending_delivery())
                c.flush_deliveries(self.db)
                self.assertFalse(self.db.pending_delivery())
                self.assertEqual(remote.chain.tip, second.block_id)

    def test_wrong_ack_and_stalled_peer_do_not_drop_pending_block(self):
        a,b = "https://a.example/api/v2/", "https://b.example/api/v2/"
        c = self.client([a,b])
        block = append(self.db, self.now, enqueue=True)
        release = threading.Event()
        def answer(url, path, body):
            if url == b:
                release.wait(3)
                return {"cached": True, "id": "00"*32}
            return {"cached":True, "id":block.block_id.hex()}
        c.sender.request = answer
        try:
            c.flush_deliveries(self.db)
            self.assertEqual(c.sends[a].result(1), [block.block_id])
            pending = c.sends[b]
            c.flush_deliveries(self.db)
            self.assertIs(c.sends[b], pending)
            self.assertEqual(self.db.pending_peer_delivery(a), [])
            self.assertTrue(self.db.pending_peer_delivery(b))
        finally:
            release.set()
        self.assertEqual(pending.result(2), [])
        c.flush_deliveries(self.db)
        self.assertTrue(self.db.pending_delivery())

    def test_cloud_status_overlap_and_freshness(self):
        c = CloudPipeline(URL)
        self.addCleanup(c.close)
        c.online = c.backup_active = True
        c.next_status = 0
        c.clock = lambda: 5
        gate = threading.Event()
        def read(url,path):
            gate.wait(3)
            return {"source":url}
        c.status_client.request = read
        try:
            c.prefetch()
            self.assertFalse(c.reads[(c.url,"status")][1].done())
        finally:
            gate.set()
        self.assertEqual(c.request(c.url,"status"), {"source":c.url})
        c.clock = lambda: 9
        with patch.object(PeerClient, "request", return_value={"fresh":True}):
            self.assertEqual(c.request(PUBLIC_BACKUP_URL,"status"), {"fresh":True})

    def test_offline_native_missing_never_downloads(self):
        from scripts import profile_miner
        from maxsave import native_release
        with patch.object(sys,"argv",["profile","--mine","a"*64,"--peer","https://a.example/api/v2/"]), \
             patch.object(native_release,"find_archive",return_value=None), \
             patch.object(native_release,"signed_digest",return_value="1"*64), \
             patch.object(native_release,"download_archive") as download:
            with self.assertRaisesRegex(RuntimeError, "Local verified"):
                profile_miner.main()
            download.assert_not_called()

    def test_restart_restores_directory_hints_only(self):
        from scripts.low_traffic import CachedDirectories, DIRECTORIES
        cache = self.root/"hints.json"
        d = CachedDirectories(GENESIS, cache_path=cache)
        reply = {"genesis":GENESIS.hex(), "peers":["https://a.example/api/v2/"]}
        with patch("peer_discovery.public_json", return_value=reply) as read:
            d.read_list(DIRECTORIES[0], "")
            other = CachedDirectories(GENESIS, cache_path=cache)
            self.assertEqual(other.known(), ())
            self.assertEqual(other.read_list(DIRECTORIES[0], ""), tuple(reply["peers"]))
            read.assert_called_once()
            d.file_for(DIRECTORIES[0]).write_bytes(b"corrupt")
            CachedDirectories(GENESIS, cache_path=cache).read_list(DIRECTORIES[0], "")
            self.assertEqual(read.call_count, 2)

    def test_gossip_does_not_consult_official_directories_or_dial_local_hints(self):
        from scripts.independent_directory import IndependentDirectory
        a, b = "https://a.example/api/v2/", "https://b.example/api/v2/"
        d = IndependentDirectory(GENESIS, self.root/"hints", 2)
        with patch.object(d, "read_list", return_value=[b, URL, PUBLIC_BACKUP_URL,
                "http://localhost:18444/api/v2/"]) as listing, patch(
                "scripts.independent_directory.public_json", return_value=dict(
                genesis=GENESIS.hex(), database_ok=True, emission_version=4,
                branch_locator=True, local_height=10)) as status:
            d.refresh([a], ())
            listing.assert_called_once_with(a, "peers")
            status.assert_called_once_with(b, "status")
            self.assertEqual(d.known(), (b,))
            self.assertFalse(d.policy.anchors())

    def test_peer_inventory_still_fetches_a_changed_tip(self):
        with journal(self.root/"peer.db") as remote, serve(remote, None) as url:
            append(remote, self.now)
            c = self.client([url])
            self.assertTrue(c.sync(self.db, self.now))
            for change in (False, True):
                if change:
                    append(remote, self.now)
                c.next_status = 0
                c.prefetch()
                c.reads[(url, "status")][1].result(3)
                self.assertEqual(c.same_inventory(self.db), not change)
                self.assertTrue(c.sync(self.db, self.now))
                self.assertEqual(self.db.chain.tip, remote.chain.tip)

    def test_simulation_is_bounded(self):
        from scripts.relay_simulation import simulate
        for budget in (8, 48):
            row = simulate(1000, attempts=budget, online=10)
            self.assertLessEqual(row["informed"], row["online"])
            self.assertLessEqual(row["announcements"], budget*row["informed"])
            self.assertEqual(row["rounds"], sorted(row["rounds"]))

    def test_asn_concentration_and_single_group_availability(self):
        from scripts.independent_directory import load_groups, network_group
        from peer_policy import subnet, Policy
        path = self.root/"groups.json"
        path.write_text('{"8.0.0.0/8":64512,"8.9.0.0/16":64513}')
        mapping = load_groups(path)
        groups = {u:network_group(subnet(ip), mapping) for u,ip in zip(
                  "abc", ("8.8.1.1", "8.10.1.1", "8.9.1.1"))}
        p = Policy()
        self.assertEqual(p.choose("abc", groups, 2), ["a", "c"])
        self.assertEqual(p.choose("ab", groups, 2), ["a", "b"])
        self.assertTrue(p.concentrated)
        path.write_text('{"8.8.8.0/24":64514}')
        with self.assertRaises(ValueError):
            load_groups(path)

    def test_discovered_peer_fallback_keeps_root_outbox(self):
        from scripts.independent_directory import IndependentDirectory
        from unittest.mock import Mock
        from peer_discovery import CommunityDiscovery
        with journal(self.root/"other.db") as remote, serve(remote,None) as url:
            tip = append(remote, self.now)
            c = self.client(["https://seed.example/api/v2/"])
            c.directory = IndependentDirectory(GENESIS, self.root/"hints.json", 2)
            fallback = PeerClient([url], GENESIS)
            with patch.object(c, "request", side_effect=TimeoutError()), patch.object(
                    CommunityDiscovery, "poll", return_value=fallback):
                self.assertTrue(c.sync(self.db, self.now))
                self.assertEqual(self.db.chain.tip, tip.block_id)
                accepted = append(self.db, self.now, enqueue=True)
                c.sender.request = Mock(side_effect=TimeoutError())
                c.flush_deliveries(self.db)
                self.assertEqual(c.sends[c.urls[0]].result(2), [])
                self.assertEqual(self.db.pending_delivery()[0][0], accepted.block_id)

    def test_announcement_only_to_configured_roots_and_never_self(self):
        from scripts.independent_directory import IndependentDirectory
        own, root = "https://own.example/api/v2/", "https://root.example/api/v2/"
        d = IndependentDirectory(GENESIS, None, 2, own_url=own)
        with patch.object(d, "read_list", return_value=[own]), patch(
                "scripts.independent_directory.public_json") as send:
            for _ in range(2):
                d.refresh([root, own], ())
            send.assert_called_once_with(root, "peers", {"genesis": GENESIS.hex(), "url":own})
            self.assertEqual(d.known(), ())

    def test_offline_hints_yield_budget_then_recover(self):
        from scripts.independent_directory import IndependentDirectory
        d = IndependentDirectory(GENESIS, None, 2)
        urls = ["https://p%d.example/api/v2/" % i for i in range(9)]
        class Reply(dict):
            pass
        active = {urls[0]}
        def status(url, route):
            if url not in active:
                raise TimeoutError()
            reply = Reply(genesis=GENESIS.hex(), database_ok=True, emission_version=4,
                        branch_locator=True, local_height=10)
            reply.group = urls.index(url) + 1  # distinct observed networks
            return reply
        with patch.object(d, "read_list", return_value=[]), patch(
                "scripts.independent_directory.public_json", side_effect=status) as probe:
            d.refresh([], urls)
            self.assertEqual(probe.call_count, 8)
            self.assertEqual(d.known(), (urls[0],))
            active.clear()
            active.add(urls[-1])
            d.refresh([], urls[1:])
            self.assertEqual(probe.call_count, 10)
            self.assertEqual(d.known(), (urls[-1],))
            active.add(urls[0])
            d.retry[urls[0]] = (1, 0)
            d.refresh([], urls)
            self.assertIn(urls[0], d.known())
            self.assertNotIn(urls[0], d.retry)
        for i in range(100):
            d.defer(str(i))
        self.assertEqual(len(d.retry), 64)

    def test_each_configured_source_gets_a_turn_during_outage(self):
        from scripts.independent_directory import IndependentDirectory
        d = IndependentDirectory(GENESIS, None, 2)
        roots = ["https://seed%d.example/api/v2/" % i for i in range(5)]
        with patch.object(d, "read_list", side_effect=TimeoutError()) as read:
            for _ in range(3):
                d.refresh(roots, ())
            self.assertCountEqual([call.args[0] for call in read.call_args_list], roots)

    def test_penalties_survive_restart_without_promoting_peers(self):
        from scripts.independent_directory import IndependentDirectory
        path = self.root/"restart.json"
        url = "https://a.example/api/v2/"
        d = IndependentDirectory(GENESIS, path, 2)
        d.policy.invalid(url)
        d.save_penalties()
        self.assertFalse(d.penalty_path.exists())
        d.policy.invalid(url)
        d.save_penalties()
        restored = IndependentDirectory(GENESIS, path, 2)
        self.assertTrue(restored.policy.blocked(url))
        self.assertFalse(restored.known())
        self.assertFalse(restored.policy.anchors())
        with patch("scripts.independent_directory.atomic") as write:
            restored.save_penalties()
            write.assert_not_called()
        self.assertFalse(IndependentDirectory(bytes(32), path, 2).policy.blocked(url))
        with patch("scripts.independent_directory.time", return_value=time.time()+901):
            self.assertFalse(IndependentDirectory(GENESIS, path, 2).policy.blocked(url))
        for raw in (b"{", b"[]"*40000):
            d.penalty_path.write_bytes(raw)
            self.assertFalse(IndependentDirectory(GENESIS, path, 2).policy.blocked(url))

    def test_concentrated_gossip_recovers_independent_group(self):
        from scripts.independent_directory import IndependentDirectory
        from peer_policy import subnet
        class Status(dict):
            pass
        d = IndependentDirectory(GENESIS, None, 2)
        aliases = ["https://a%d.example/api/v2/" % i for i in range(8)]
        other = "https://other.example/api/v2/"
        def status(url, route):
            reply = Status(genesis=GENESIS.hex(), database_ok=True, emission_version=4,
                           branch_locator=True, local_height=10)
            reply.group = subnet("9.9.9.9" if url == other else "8.8.8.8")
            return reply
        with patch("scripts.independent_directory.public_json", side_effect=status), patch.object(
                d, "read_list", return_value=[]):
            d.refresh([], aliases)
            self.assertTrue(d.policy.concentrated)
            with patch.object(d, "read_list", return_value=[other]):
                d.refresh(["https://seed.example/api/v2/"], aliases)
            self.assertIn(other, d.known())
            self.assertFalse(d.policy.concentrated)
            self.assertFalse(d.policy.anchors())
