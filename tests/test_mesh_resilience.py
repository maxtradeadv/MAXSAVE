"""Controlled journals use a proof fixture. No connection to public services."""
from contextlib import contextmanager
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from threading import Thread, Event
from time import time
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts import mesh_release as release
from scripts.desktop_mesh import DesktopMesh
from scripts.peer_listener import Listener
from scripts.mesh_health import MeshMetrics, condition, select_routes
from scripts.state_commitment import commitment
from peer_policy import Policy
from peer_v2 import PeerClient
from test_community_peer_network import journal, append, online_node, GENESIS, ResearchJournal
from test_rolling_audit import frames, LinearAudit, oracle


@contextmanager
def serve(db):
    with Listener(("127.0.0.1",0), db, GENESIS, pipeline=Mock()) as server:
        server.timeout = .03
        stop = Event()
        def worker():
            while not stop.is_set():
                server.handle_request()
        thread = Thread(target=worker, daemon=True)
        thread.start()
        try:
            yield "http://127.0.0.1:%d/api/v2/" % server.server_port
        finally:
            stop.set()
            thread.join(3)


class Resilience(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_real_http_distribution_and_tamper(self):
        with journal(self.root/"source") as source, serve(source) as url:
            client = PeerClient([url],GENESIS)
            data = release.fetch(lambda route: client.request(url, route))
            self.assertEqual(data,release.release.FILE.read_bytes())
            packed = release.fetch(lambda route: client.request(url, route), compact=True)
            self.assertEqual(packed, data)
            self.assertLess(len(release.compressed(data)), len(data))
        def bad(path):
            row = release.page(path)
            row["data"] = "AAAA"+row["data"][4:]
            return row
        with self.assertRaisesRegex(ValueError,"pin mismatch"):
            release.fetch(bad)
        for path in (release.ROUTE+"1",release.ROUTE+"-1",release.ROUTE+"0&x=1"):
            with self.assertRaises(ValueError):
                release.page(path)
        with self.assertRaises(ValueError):
            release.fetch(lambda path:dict(release.page(path),size=release.LIMIT+1))

    def test_empty_secure_journal_branch_match_no_borrowed_cursor(self):
        def no_hash(*args):
            self.fail("repeated release proof")
        status=dict(genesis=GENESIS.hex(),database_ok=True,emission_version=4,branch_locator=True)
        snapshot=release.release.read_release(GENESIS)
        with ResearchJournal(self.root/"new",GENESIS,online_node.GENESIS_TIME,
                online_node.INITIAL_TARGET,no_hash,pow_limit=online_node.POW_LIMIT,disk_index=True,
                checkpoint=(bytes(32),bytes(32)),checkpoint_interval=60) as db:
            self.assertFalse(release.bootstrap(db,lambda _:dict(status,common=GENESIS.hex()),status))
            self.assertEqual(db.chain.tip,GENESIS)
            self.assertTrue(release.bootstrap(db,lambda _:dict(status,common=snapshot["tip"]),status))
            self.assertEqual(db.chain.tip.hex(),snapshot["tip"])
            self.assertEqual(db.db.execute("SELECT count(*) FROM peer_progress").fetchone()[0],0)
            self.assertFalse(release.bootstrap(db,lambda _:self.fail(),status))
            self.assertFalse(db.pending_delivery())

    def test_cold_sync_over_http_authenticates_suffix_only(self):
        snapshot = release.release.read_release(GENESIS)
        calls = []
        def verify(key, raw):
            calls.append(raw)
            return oracle(key,raw)
        with journal(self.root/"src") as source, ResearchJournal(
                self.root/"dst",GENESIS,online_node.GENESIS_TIME,online_node.INITIAL_TARGET,
                verify,pow_limit=online_node.POW_LIMIT,disk_index=True,
                checkpoint=(bytes(32),bytes(32)),checkpoint_interval=60) as dest:
            self.assertTrue(release.release.install(source,snapshot))
            append(source,int(time()))
            with serve(source) as url:
                mesh=DesktopMesh([url],GENESIS,timeout=5)
                try:
                    with patch.object(mesh, "request", wraps=mesh.request) as requests:
                        self.assertTrue(mesh.sync(dest, int(time())))
                    reads = [call.args[1] for call in requests.call_args_list
                             if call.args[1].startswith("blocks?")]
                    self.assertEqual(reads[0], "blocks?after=" + str(len(snapshot["frames"]) - 1))
                    self.assertLessEqual(len(reads), 3)
                    self.assertEqual(dest.chain.tip,source.chain.tip)
                    self.assertEqual(mesh.cursors[url],len(snapshot["frames"])+1)
                    self.assertEqual(len(calls),1)
                    self.assertEqual(commitment(dest.chain),commitment(source.chain))
                finally:
                    mesh.close()

    def test_populated_journal_new_relay_checks_own_boundary(self):
        snapshot = release.release.read_release(GENESIS)
        size = len(snapshot["frames"])
        with journal(self.root/"src") as source, ResearchJournal(
                self.root/"dst", GENESIS, online_node.GENESIS_TIME, online_node.INITIAL_TARGET,
                oracle, pow_limit=online_node.POW_LIMIT, disk_index=True,
                checkpoint=(bytes(32), bytes(32)), checkpoint_interval=60) as dest:
            for db in (source, dest):
                self.assertTrue(release.release.install(db, snapshot))
            append(source, int(time()))
            with serve(source) as url, serve(source) as other:
                mesh = DesktopMesh([url], GENESIS, timeout=5)
                self.addCleanup(mesh.close)
                original = mesh.request
                def legacy(address, path, body=None):
                    result = original(address, path, body)
                    if path == "status":
                        result.pop("mesh_prefix_v1", None)
                        result.pop("block_page_limit", None)
                    return result
                with patch.object(mesh, "request", side_effect=legacy), patch.object(mesh, "clock", return_value=mesh.changed):
                    self.assertFalse(mesh.sync(dest, int(time())))
                    self.assertEqual(mesh.cursors[url], 512)
                    self.assertNotIn(url, mesh.verified_tips)
                    self.assertFalse(mesh.sync(dest, int(time()), max_pages=1))
                    self.assertEqual(mesh.cursors[url], 520)
                self.assertNotEqual(other, url)
                current = DesktopMesh([other], GENESIS, timeout=5)
                self.addCleanup(current.close)
                with patch.object(current, "request", wraps=current.request) as requests:
                    self.assertTrue(current.sync(dest, int(time())))
                reads = [c.args[1] for c in requests.call_args_list if c.args[1].startswith("blocks?")]
                self.assertEqual(reads[0], "blocks?after=" + str(size-1))
                self.assertEqual(dest.load_peer_progress(url)[0], 520)
                self.assertEqual(dest.load_peer_progress(other)[0], size+1)
                self.assertEqual(dest.chain.tip, source.chain.tip)

    def test_prefix_requires_all_frames_in_order(self):
        snapshot = release.release.read_release(GENESIS)
        with journal(self.root/"src") as source:
            self.assertTrue(release.release.install(source, snapshot))
            self.assertTrue(release.matches_prefix(source.db, snapshot))
            with serve(source) as url:
                client = DesktopMesh([url], GENESIS, timeout=5)
                self.addCleanup(client.close)
                self.assertEqual(client.request(url, "status")["mesh_prefix_v1"], release.release.PIN)
                with source.db:
                    source.db.execute("UPDATE lab_blocks SET payload=? WHERE seq=2", (b"changed",))
                self.assertNotIn("mesh_prefix_v1", client.request(url, "status"))
            self.assertFalse(release.matches_prefix(source.db, snapshot))
            with source.db:
                source.db.execute("DELETE FROM lab_blocks WHERE seq=2")
            self.assertFalse(release.matches_prefix(source.db, snapshot))

    def test_cold_sync_falls_back_without_valid_boundary(self):
        snapshot = release.release.read_release(GENESIS)
        count = len(snapshot["frames"])
        with journal(self.root/"src") as source:
            self.assertTrue(release.release.install(source, snapshot))
            with serve(source) as url:
                for mode in ("legacy", "wrong-pin", "wrong-boundary"):
                    with self.subTest(mode=mode), ResearchJournal(
                            self.root/mode, GENESIS, online_node.GENESIS_TIME,
                            online_node.INITIAL_TARGET, oracle, pow_limit=online_node.POW_LIMIT,
                            disk_index=True, checkpoint=(bytes(32),bytes(32))) as dest:
                        mesh = DesktopMesh([url], GENESIS, timeout=5)
                        self.addCleanup(mesh.close)
                        original = mesh.request
                        def request(address, path, body=None):
                            obj = original(address, path, body)
                            if path == "status" and mode == "legacy":
                                obj.pop("mesh_prefix_v1", None)
                            if path == "status" and mode == "wrong-pin":
                                obj["mesh_prefix_v1"] = "0"*64
                            if path == f"blocks?after={count-1}":
                                obj["blocks"][0]["data"] = ""
                            return obj
                        with patch.object(mesh, "request", side_effect=request):
                            self.assertFalse(mesh.sync(dest, int(time()), max_pages=1))
                        self.assertGreater(mesh.cursors[url], 0)
                        self.assertLess(mesh.cursors[url], count)
                        self.assertNotIn(url, mesh.verified_tips)

    def test_rolling_state_vector(self):
        chain=LinearAudit(oracle)
        for frame in frames()[:60]:
            chain.accept(frame[:120],frame[120:],local_time=2**32)
        self.assertEqual(commitment(chain),"a9b84b0a372621adb3ebdd665ec97407d420511873b087d73e93afa416a666ce")

    def test_adaptive_aliases_do_not_replace_validated_anchor(self):
        rng=random.Random(43)
        policy=Policy()
        anchor="anchor"
        policy.validated(anchor,Mock(cumulative_work=50,block_id=b"a",height=5),Mock(height=5))
        for epoch in range(100):
            aliases=[str(epoch)+"-"+str(i) for i in range(6)]
            order=aliases+[anchor,"independent"]
            rng.shuffle(order)
            groups=dict.fromkeys(order,epoch%3)
            groups["independent"]=9
            self.assertEqual(select_routes(policy,order,groups,2,rng),[anchor,"independent"])
            self.assertEqual(select_routes(policy,order,{},2,rng),[anchor])
            groups["independent"]=None
            self.assertEqual(select_routes(policy,order,groups,2,rng),[anchor])
            self.assertTrue(policy.concentrated)

    def test_partition_isolation_and_work_recovery(self):
        now=int(time())
        with journal(self.root/"a") as a, journal(self.root/"b") as b:
            append(a,now)
            from hashlib import sha256
            data=online_node.encode_payload("b"*64,0,[])
            header=online_node.ResearchHeader(GENESIS,sha256(data).digest(),
                       b.chain.context(GENESIS)[0],online_node.GENESIS_TIME+60,3)
            b.accept(header.encode(),data,local_time=now)
            append(b,now)
            with serve(b) as url:
                c=DesktopMesh([url],GENESIS,timeout=2)
                self.addCleanup(c.close)
                events = []
                c.metrics = MeshMetrics(c.clock(), events.append)
                with patch.object(c.sessions,"request",side_effect=TimeoutError):
                    self.assertFalse(c.sync(a,now))
                    self.assertEqual(c.health,"isolated")
                old=a.chain.tip
                self.assertTrue(c.sync(a,now))
                self.assertEqual(a.chain.tip,b.chain.tip)
                self.assertIn(old,a.chain.entries)
                self.assertEqual(events[0]["state"], "isolated")
                self.assertEqual(events[-1]["matching"], 1)
                self.assertIn("first_alignment_s", events[-1])
                tips={"one":old,"two":a.chain.tip}
                groups={"one":1,"two":2}
                self.assertEqual(condition(a.chain,tips,groups,False),"fork")
                tips["one"]=a.chain.tip
                self.assertEqual(condition(a.chain,tips,groups,False),"diverse")
                self.assertEqual(condition(a.chain,tips,groups,True),"stalled")

    def test_concentrated_cold_start_and_partition_recovery(self):
        # A hundred rounds of fresh aliases in one observed group cannot
        # fill both slots. Source diversity still does not certify ownership.
        rng = random.Random(252)
        for epoch in range(100):
            aliases = ["alias-{}-{}".format(epoch, i) for i in range(7)]
            groups = dict.fromkeys(aliases, 1)
            groups["other"] = 2
            order = aliases + ["other"]
            rng.shuffle(order)
            routes = select_routes(Policy(), order, groups, 2, rng)
            self.assertEqual({groups[r] for r in routes}, {1, 2})
            self.assertEqual(len(select_routes(Policy(), aliases, groups, 2, rng)), 1)
        events = []
        metrics = MeshMetrics(0, events.append)
        with journal(self.root/"cold") as local:
            tip = local.chain.tip
            for tick, routes in [(1, aliases), (3, []), (9, aliases + ["other"])]:
                tips = dict.fromkeys(routes, tip)
                state = condition(local.chain, tips, groups, False)
                metrics.observe(tick, state, tip, tips, groups)
        self.assertEqual([e["state"] for e in events], ["limited", "isolated", "diverse"])
        self.assertEqual(events[-1]["recovery_s"], 6)

    def test_two_listeners_share_ranges_but_prove_separate_boundaries(self):
        snapshot = release.release.read_release(GENESIS)
        count = len(snapshot["frames"])
        with journal(self.root/"first") as a, journal(self.root/"second") as b, ResearchJournal(
                self.root/"dst", GENESIS, online_node.GENESIS_TIME, online_node.INITIAL_TARGET,
                oracle, pow_limit=online_node.POW_LIMIT, disk_index=True,
                checkpoint=(bytes(32), bytes(32))) as dest:
            for source in (a, b):
                self.assertTrue(release.release.install(source, snapshot))
            with serve(a) as first, serve(b) as second:
                client = PeerClient([first, second], GENESIS)
                with patch.object(client, "request", wraps=client.request) as requests:
                    data = release.fetch_sources(client.urls, client.request)
                self.assertEqual(data, release.public_bytes())
                self.assertEqual({call.args[0] for call in requests.call_args_list}, {first, second})
                mesh = DesktopMesh([first, second], GENESIS, timeout=5)
                try:
                    self.assertTrue(mesh.sync(dest, int(time()), only=first))
                    self.assertEqual(mesh.cursors[first], count)
                    self.assertEqual(mesh.cursors[second], 0)
                    status = mesh.request(second, "status")
                    original = mesh.request
                    def damaged(url, route):
                        row = original(url, route)
                        if route.startswith("blocks?"):
                            row["blocks"][0]["data"] = ""
                        return row
                    with patch.object(mesh, "request", side_effect=damaged):
                        mesh.prepare_verified_gateway(dest, second, status)
                    self.assertEqual(mesh.cursors[second], 0)
                    self.assertIsNone(dest.load_peer_progress(second))
                    with patch.object(mesh, "request", wraps=original) as calls:
                        self.assertTrue(mesh.sync(dest, int(time()), only=second))
                    routes = [c.args[1] for c in calls.call_args_list if c.args[1].startswith("blocks?")]
                    self.assertEqual(routes[0], "blocks?after="+str(count-1))
                    self.assertEqual(mesh.cursors[second], count)
                    self.assertEqual(dest.chain.tip, a.chain.tip)
                finally:
                    mesh.close()
