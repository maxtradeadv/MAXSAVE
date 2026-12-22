import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from test_community_peer_network import GENESIS, append, journal
from scripts.desktop_mesh import DesktopMesh, adaptive_audit
from scripts.peer_listener import Listener
from scripts.peer_transport import Budget
from scripts.independent_directory import IndependentDirectory


class DesktopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.local = journal(self.root/"local.db")
        self.remote = journal(self.root/"remote.db")
        self.addCleanup(self.local.close)
        self.addCleanup(self.remote.close)
        self.server = Listener(("127.0.0.1", 0), self.remote, GENESIS, pipeline=Mock())
        self.server.timeout = .02
        self.addCleanup(self.server.server_close)
        self.url = "http://127.0.0.1:%d/api/v2/" % self.server.server_port
        self.stop = threading.Event()
        def run():
            while not self.stop.is_set():
                self.server.handle_request()
        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 3)
        self.addCleanup(self.stop.set)
        self.client = DesktopMesh([self.url], GENESIS, timeout=2)
        self.addCleanup(self.client.close)

    def test_two_way_keepalive_and_exact_receipt(self):
        c = self.client
        now = int(time.time())
        first = append(self.remote, now)
        self.assertTrue(c.sync(self.local, now))
        self.assertEqual(first.block_id, self.local.chain.tip)
        conn = c.sessions.idle[self.url, "read"][0].connection.sock
        self.assertEqual(c.request(self.url, "status")["local_tip"], first.block_id.hex())
        self.assertIs(conn, c.sessions.idle[self.url, "read"][0].connection.sock)
        second = append(self.local, now, enqueue=True)
        c.flush_deliveries(self.local)
        self.assertEqual(c.sends[self.url].result(4), [second.block_id])
        c.flush_deliveries(self.local)
        self.assertFalse(self.local.pending_delivery())
        self.assertEqual(self.remote.chain.tip, second.block_id)
        self.server.pipeline.offer_tip.assert_called_once()

    def test_idle_inventory_and_clock_jump(self):
        append(self.remote, int(time.time()))
        c = self.client
        now = int(time.time())
        self.assertTrue(c.sync(self.local, now))
        c.packages()
        with patch.object(c.sessions, "request", wraps=c.sessions.request) as calls:
            self.assertTrue(c.sync(self.local, now))
            c.packages()
            calls.assert_not_called()
            c.sync(self.local, now+90)
            self.assertTrue(c.skew)
            self.assertTrue(calls.called)
            self.assertEqual(c.interval, 5)
            c.changed -= 1000
            c.wall -= 1000
            c.sync(self.local, now)
            self.assertTrue(c.stalled)

    def test_bounded_budget_and_adaptive_pressure(self):
        b = Budget(16384, lambda: 0)
        b.charge(b.capacity)
        with self.assertRaises(TimeoutError):
            b.charge(1)
        b.clock = lambda: 1
        b.charge(16384)
        audit = Mock()
        with patch.object(os, "getloadavg", return_value=(4, 0, 0), create=True), patch.object(
                os, "cpu_count", return_value=2):
            adaptive_audit(audit)(1, throttle=9)
        audit.assert_called_once_with(1, throttle=29)

    def test_anchor_restart_is_not_a_vote(self):
        path = self.root/"peer.json"
        url = "https://a.example/api/v2/"
        d = IndependentDirectory(GENESIS, path, 2)
        d.policy.validated(url, Mock(height=5), Mock(height=5))
        d.remember()
        restored = IndependentDirectory(GENESIS, path, 2)
        self.assertIn(url, restored.tried)
        self.assertFalse(restored.policy.anchors())
        self.assertFalse(restored.known())
        with patch("scripts.independent_directory.time", return_value=time.time()+8*86400):
            self.assertFalse(IndependentDirectory(GENESIS, path, 2).tried)

    def test_no_duplicate_package_send_or_unbounded_queue(self):
        c = self.client
        with patch.object(c.sender, "publish_package", return_value=1) as send:
            c.offer_package("same", ["fixture"])
            c.posting.result(2)
            c.offer_package("same", ["fixture"])
            send.assert_called_once()
            c.sends["pending"] = True
            for i in range(80):
                c.offer_package(str(i), [i])
            self.assertEqual(len(c.events), 64)
            send.assert_called_once()

    def test_default_seed_launch_no_hosted_routes(self):
        import sys
        import online_node
        import peer_service
        from scripts import profile_miner
        (self.root/"peer-seeds-v2.json").write_text('["'+self.url+'"]')
        def inspect():
            self.assertIn("--no-cloudflare", sys.argv)
            self.assertIn(self.url, sys.argv)
            instance = online_node.PeerClient([self.url], GENESIS)
            self.assertIsInstance(instance, DesktopMesh)
            self.assertEqual(instance.sessions.budget.rate, 32768)
            with peer_service.PeerService(("127.0.0.1",0), self.local, GENESIS) as listener:
                self.assertIsInstance(listener, Listener)
        original = online_node.PeerClient
        with patch.object(sys, "argv", ["mesh","--mine","a"*64,"--peer-kib","32"]), patch(
                "maxsave.network.default_data_dir",return_value=self.root), patch(
                "maxsave.online_wallet.ensure_native"), patch.object(online_node,"main",side_effect=inspect) as start:
            profile_miner.main(mesh_only=True)
            start.assert_called_once()
        self.assertIs(online_node.PeerClient, original)

    def test_public_monitor_scoped_to_one_mesh_launch(self):
        import sys
        import online_node
        from scripts import profile_miner
        wallet = "a" * 64
        args = ["mesh", "--mine", wallet, "--peer", self.url]

        def inspect():
            from public_telemetry_runtime import create_reporter
            self.assertIn("--no-cloudflare", sys.argv)
            self.assertIn(self.url, sys.argv)
            reporter = create_reporter(self.root, allow_cloudflare=False, wallet=wallet)
            self.assertIsNotNone(reporter)
            try:
                self.assertEqual(reporter.wallet, wallet)
                self.assertEqual(list(reporter.seeds), ["https://mobile.maxsave.workers.dev"])
                with patch.object(reporter, "deliver", side_effect=OSError("offline")) as send:
                    self.assertTrue(reporter.offer(1400))
                    reporter.pending.join()
                    send.assert_called_once()
                    self.assertTrue(reporter.thread.is_alive())
            finally:
                reporter.close()
            raise KeyboardInterrupt

        with patch.object(sys, "argv", args + ["--public-monitor"]), patch(
                "maxsave.online_wallet.ensure_native"), patch.object(online_node, "main", side_effect=inspect):
            with self.assertRaises(KeyboardInterrupt):
                profile_miner.main(mesh_only=True)
        from public_telemetry_runtime import create_reporter
        self.assertIsNone(create_reporter(self.root, allow_cloudflare=False, wallet=wallet))

    def test_lan_only_dials_private_answers(self):
        from scripts.peer_transport import connect_lan
        with patch("socket.getaddrinfo", return_value=[(0,0,0,"",("8.8.8.8",8443))]) as lookup, patch(
                "socket.create_connection") as dial:
            with self.assertRaises(OSError):
                connect_lan(("maxsave.local",8443), 3)
            dial.assert_not_called()
            lookup.return_value = [(0,0,0,"",("192.168.1.3",8443))]
            connect_lan(("maxsave.local",8443), 3)
            dial.assert_called_once_with(("192.168.1.3",8443),3,None)

    def test_failed_directory_does_not_hide_other_source(self):
        from scripts.independent_directory import IndependentDirectory
        from peer_discovery import Reply
        from peer_policy import subnet
        d = IndependentDirectory(GENESIS, None, 2)
        a,b = "https://one.example/api/v2/","https://two.example/api/v2/"
        good = "https://backup.example/api/v2/"
        d.policy.invalid(a)
        d.policy.invalid(a)
        d.confirmed = {a:time.monotonic()+60}
        reply = Reply(genesis=GENESIS.hex(), database_ok=True, branch_locator=True,
                      emission_version=4, local_height=1)
        reply.group = subnet("8.8.8.8")
        with patch.object(d, "read_list", return_value=[good]) as fetch, patch(
                "scripts.independent_directory.public_json",return_value=reply):
            d.refresh([b], ())
            fetch.assert_called_once_with(b, "peers")
            self.assertEqual(d.known(), (good,))

    def test_gets_coalesce_and_reject_foreign_urls(self):
        sessions = self.client.sessions
        with self.assertRaises(ValueError):
            sessions.request("https://invalid.example/api/v2/", "status")
        from concurrent.futures import ThreadPoolExecutor
        import scripts.peer_transport as transport
        entered, release = threading.Event(), threading.Event()
        real = sessions.fetch
        def delayed(*args):
            entered.set()
            release.wait(2)
            real(*args)
        from concurrent.futures import wait
        barrier = threading.Barrier(2)
        def waiting(*args, **kwargs):
            barrier.wait(timeout=2)
            release.set()
            return wait(*args, **kwargs)
        with patch.object(sessions,"fetch",side_effect=delayed) as fetch, patch.object(
                transport,"wait",side_effect=waiting), ThreadPoolExecutor(2) as pool:
            first = pool.submit(sessions.request,self.url,"status")
            self.assertTrue(entered.wait(2))
            other = pool.submit(sessions.request,self.url,"status")
            self.assertEqual(first.result(4),other.result(4))
            fetch.assert_called_once()

    def test_rescue_never_retires_root_outbox(self):
        c = self.client
        c.directory = Mock()
        extra = c.directory.peer_client
        target = "https://backup.example/api/v2/"
        extra.urls = [target]
        extra.public_only = True
        extra.verified_tips = {target: self.local.chain.tip}
        c.directory.known.return_value = [target]
        c.directory.policy.blocked.return_value = False
        tip = append(self.local, int(time.time()), enqueue=True)
        with patch.object(c.sender,"publish",return_value=0):
            c.flush_deliveries(self.local)
            c.sends[self.url].result(3)
            c.rescue.result(3)
            extra.publish.assert_called_once()
            self.assertEqual(extra.publish.call_args.kwargs["only"],target)
            self.assertEqual(self.local.pending_delivery()[0][0], tip.block_id)
            c.next_rescue = 0
            c.directory.policy.blocked.return_value = True
            c.flush_deliveries(self.local)
            extra.publish.assert_called_once()

    def test_listener_quota_and_recovery(self):
        from urllib.error import HTTPError
        from scripts.peer_transport import Budget
        budget = Budget(16384, lambda: 0)
        self.server.pipeline.sessions.budget = budget
        budget.charge(budget.capacity)
        with self.assertRaises(HTTPError) as error:
            self.client.request(self.url, "status")
        self.assertEqual(error.exception.code, 429)
        budget.clock = lambda: 1
        self.assertEqual(self.client.request(self.url, "status")["genesis"], GENESIS.hex())

    def test_prefetch_cannot_move_cursor_or_validate_block(self):
        from concurrent.futures import Future
        c = self.client
        now = int(time.time())
        tip = append(self.remote, now)
        status = Future()
        status.set_result(c.request(self.url, "status"))
        c.reads[self.url,"status"] = c.clock(), status
        c.prefetch()
        c.reads[self.url,"blocks?after=0"][1].result(3)
        self.assertEqual(c.cursors[self.url], 0)
        self.assertEqual(self.local.chain.tip, GENESIS)
        self.assertTrue(c.sync(self.local, now))
        self.assertEqual(self.local.chain.tip, tip.block_id)
        self.assertEqual(c.cursors[self.url], 1)
        self.assertFalse(c.reads)

    def test_real_address_longest_prefix_and_fallback(self):
        from scripts.independent_directory import address_group, load_groups
        from peer_policy import subnet
        path = self.root/"asn.json"
        path.write_text('{"8.0.0.0/8":100,"8.8.8.0/24":200,"2606:4700:4700::/48":300}')
        groups = load_groups(path, precise=True)
        self.assertEqual(address_group("8.8.8.8", groups), 200)
        self.assertEqual(address_group("::ffff:8.8.8.8", groups), 200)
        self.assertEqual(address_group("8.8.9.8", groups), 100)
        self.assertEqual(address_group("2606:4700:4700::1111", groups), 300)
        self.assertEqual(address_group("9.9.9.9", groups), subnet("9.9.9.9"))

    def test_gossip_shares_budget_and_restores_transport(self):
        import peer_v2
        import peer_discovery
        import online_node
        from scripts.peer_pipeline import install
        original = peer_v2.PeerConnection
        with patch.object(Path,"home", return_value=self.root), install(online_node, True, gossip=True):
            client = online_node.PeerClient([self.url], GENESIS)
            budget = client.sessions.budget
            budget.clock = lambda: budget.last
            with patch.object(original,"fetch",return_value=b'{}'):
                peer_discovery.public_json("https://peer.example/api/v2/", "status")
                self.assertEqual(budget.left, budget.capacity-2)
        self.assertIs(peer_discovery.PeerConnection,original)
        self.assertIs(peer_v2.PeerConnection,original)

    def test_lan_discovery_allows_only_named_service(self):
        from scripts.mesh_lan import endpoint
        for host in ("gateway.local.", "maxsave.lan.", "maxsave-x.local.example.", "127.0.0.1", None):
            self.assertIsNone(endpoint(Mock(server=host,port=8443)))
        self.assertIsNone(endpoint(Mock(server="maxsave-a.local.",port=80)))
        self.assertEqual(endpoint(Mock(server="MAXSAVE-a.local.",port=8443)),
                         "https://maxsave-a.local:8443/api/v2/")

    def test_queue_retained_bytes_under_pressure(self):
        c = self.client
        c.sends["busy"] = True
        for i in range(256):
            c.offer_package(str(i), ["x"*65532])
        self.assertEqual(len(c.events), 64)
        self.assertEqual(sum(map(len, c.events.values())), 4*1024**2)
        with self.assertRaises(ValueError):
            c.offer_package("oversize", ["x"*65533])
