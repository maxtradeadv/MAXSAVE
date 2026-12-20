import base64
from contextlib import closing
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_rolling_audit import frames, LinearAudit, oracle
from test_rolling_exchange import Peer
from scripts import mesh_restore
from history_audit import AuditStore
from pow_chain_candidate import ONLINE_ANCHOR
from pow_header_candidate import ResearchHeader
import ledger_snapshot
import rolling_archive


class Sources:
    urls = ("one", "two")

    def __init__(self, root):
        self.peer = Peer(root)
        self.calls = []
        self.fault = None

    def request(self, url, route):
        self.calls.append((url, route))
        if self.fault and "offset=" in route:
            result = self.fault(url, route)
            if result is not None:
                return result
        return self.peer.request(url, route)


class RestoreTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sources = Sources(self.root)

    def test_no_remote_request_without_receipt(self):
        with closing(AuditStore(self.root,b"a"*32,b"v"*32)) as store:
            with self.assertRaisesRegex(ValueError, "receipt"):
                store.recover_snapshot(mesh_restore.Ranges(self.sources), oracle)
        self.assertFalse(self.sources.calls)

    def test_mixed_snapshot_corrupt_source_falls_back(self):
        chain = LinearAudit(oracle)
        for frame in frames()[:60]:
            chain.accept(frame[:120],frame[120:],local_time=2**32)
        with closing(AuditStore(self.root,b"a"*32,b"v"*32,publish_dir=self.root)) as store:
            store.save(chain,candidate=True)
            with store.db:
                store.db.execute("UPDATE slots SET data=zeroblob(50)")
            def corrupt(url, route):
                if url == "two" and route.endswith("offset=4096"):
                    return dict(offset=4096, data=base64.b64encode(bytes(4096)).decode())
            self.sources.fault = corrupt
            with patch.object(mesh_restore,"CHUNK",4096), patch.object(ledger_snapshot,"CHUNK",4096):
                result = store.recover_snapshot(mesh_restore.Ranges(self.sources),oracle)
            self.assertEqual(result.tip, chain.tip)
            self.assertEqual([u for u,_ in self.sources.calls[:2]], ["one","two"])
            self.assertEqual(sum(route.endswith("offset=0") for _,route in self.sources.calls),2)

    def test_rotation_and_malformed_page(self):
        for n in range(1,8):
            client = mesh_restore.Ranges(self.sources, n*10000)
            self.assertIs(client.urls[(n-1)%3],client.mixed)
            self.assertEqual(client.sources[0],self.sources.urls[(n-1)%2])
        self.sources.fault = lambda url, route: dict(offset=False if url=="one" else 0, data="YQ==")
        client = mesh_restore.Ranges(self.sources)
        route = "ledger-snapshot?digest="+"0"*64+"&offset=0"
        self.assertEqual(client.request(client.mixed,route)["offset"],0)
        self.assertEqual(client.failed,{"one"})
        self.assertEqual(self.sources.calls,[("one",route),("two",route)])

    @unittest.skipUnless(find_spec("zstandard"), "optional zstandard")
    def test_archive_ranges_switch_source_without_restart(self):
        parent = ONLINE_ANCHOR
        rows = []
        for i in range(10000):
            payload = i.to_bytes(4,"big")
            header = ResearchHeader(parent,sha256(payload).digest(),1,i,i)
            rows.append(header.encode()+payload)
            parent = header.block_id
        rolling_archive.archive(self.root/"archive",10000,ONLINE_ANCHOR,parent,rows)
        def offline(url, route):
            if url == "two":
                raise TimeoutError()
        self.sources.fault = offline
        path,meta = mesh_restore.archive_node.recover_segment(
            mesh_restore.Ranges(self.sources,10000),self.root/"cache",10000,ONLINE_ANCHOR,parent)
        self.assertEqual(list(rolling_archive.frames(path,meta)),rows)
        self.assertEqual(sum(route.endswith("offset=0") for _,route in self.sources.calls),1)
        self.assertEqual(sum(url=="two" for url,_ in self.sources.calls),1)

    def test_pair_exchange_uses_disposable_loopback_journals(self):
        from scripts import verify_peer_pipeline as probe
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        ready = Event()
        endpoints = []
        real = probe.Listener

        def listener(*args, **kwargs):
            server = real(*args, **kwargs)
            endpoints.append(server.server_address)
            ready.set()
            return server

        with patch.object(probe, "Listener", side_effect=listener), patch.object(
                probe, "Verifier") as verifier, ThreadPoolExecutor(1) as pool:
            verifier.return_value.__enter__.return_value = oracle
            receiver = pool.submit(probe.paired, None, 0, None, 8)
            self.assertTrue(ready.wait(5))
            host, port = endpoints[0]
            self.assertEqual(host, "127.0.0.1")
            probe.paired(None, None, port, 8)
            receiver.result(timeout=10)
