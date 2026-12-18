import importlib.util
import tempfile
import unittest
from pathlib import Path
from hashlib import sha256
from urllib.parse import urlsplit
from test_rolling_audit import frames, oracle, LinearAudit
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pow_header_candidate import ResearchHeader
from pow_chain_candidate import ONLINE_ANCHOR
import rolling_release as release
import rolling_archive as archive


class Peer:
    urls = ["peer"]
    interrupt = False

    def __init__(self, root):
        self.root = root
        self.calls = []

    def request(self, url, resource):
        self.calls.append(resource)
        if self.interrupt and "offset=262144" in resource:
            raise OSError("offline")
        u = urlsplit(resource)
        return release.serve(self.root,u.path,u.query)


class Exchange(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.peer = Peer(self.root)

    def test_quorum(self):
        private = [Ed25519PrivateKey.generate() for _ in range(3)]
        keys = [k.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex() for k in private]
        policy = dict(keys=keys,epoch=1,minimum_height=60)
        now = 2000000000
        chain = LinearAudit(oracle)
        rows = frames()
        dest = self.root/"local.bin"
        for i,f in enumerate(rows[:120],1):
            chain.accept(f[:120],f[120:],local_time=now)
            if i%60:
                continue
            meta,data = release.describe(chain,1,now+600)
            votes = [release.endorse(chain,policy,now+600,k) for k in private[:2]]
            signed = dict(meta=meta,signatures={v["key"]:v["signature"] for v in votes})
            if i==60:
                old = signed,data
            release.publish(self.root/"latest.bin",policy,signed,data,oracle,now)
            result = release.fetch_best(self.peer,policy,dest,oracle,now)
            self.assertEqual(result.head,chain.head)
        result.accept(rows[120][:120],rows[120][120:],local_time=now)
        self.assertEqual(result.head.height,121)
        from peer_service import PeerService
        from peer_v2 import PeerClient
        import threading
        with PeerService(("127.0.0.1",0),None,ONLINE_ANCHOR) as server:
            server.rolling_dir = self.root
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                client = PeerClient(["http://127.0.0.1:%d/api/v2"%server.server_port],ONLINE_ANCHOR)
                received = release.fetch_best(client,policy,self.root/"wire.bin",oracle,now)
                self.assertEqual(received.head,chain.head)
            finally:
                server.shutdown()
                thread.join()
        unavailable = Peer(self.root/"offline")
        self.assertEqual(release.fetch_best(unavailable,policy,dest,oracle,now).head,chain.head)
        with self.assertRaises(ValueError):
            release.fetch_best(unavailable,policy,dest,oracle,now+600)
        original = dest.read_bytes()
        for manifest,blob,at in [(*old,now),(signed,data,now+600),(signed,data+b"x",now),
                (dict(meta=meta,signatures={keys[0]:votes[0]["signature"]}),data,now),
                (dict(signed,meta=dict(meta,height=180)),data,now)]:
            with self.assertRaises(ValueError):
                release.publish(dest,policy,manifest,blob,oracle,at)
            self.assertEqual(dest.read_bytes(),original)
        with self.assertRaises(ValueError):
            release.serve(self.root,"rolling","offset=0&offset=1&digest=../file")

    @unittest.skipUnless(importlib.util.find_spec("zstandard"),"optional Zstandard")
    def test_full_archive_resume(self):
        parent = ONLINE_ANCHOR
        rows = []
        for i in range(10000):
            payload = i.to_bytes(4,"big")
            header = ResearchHeader(parent,sha256(payload).digest(),1,i,i)
            rows.append(header.encode()+payload)
            parent = header.block_id
        meta = archive.archive(self.root/"archive",10000,ONLINE_ANCHOR,parent,rows)
        dest = self.root/"download"
        self.peer.interrupt = True
        with self.assertRaises(OSError):
            archive.download(self.peer,"peer",dest,10000,ONLINE_ANCHOR,parent)
        self.assertFalse(archive.index_path(dest,10000).exists())
        self.peer.interrupt = False
        self.peer.calls.clear()
        archive.download(self.peer,"peer",dest,10000,ONLINE_ANCHOR,parent)
        self.assertIn("offset=262144",self.peer.calls[1])
        path = archive.object_path(dest,meta["digest"])
        self.assertEqual(list(archive.frames(path,meta)),rows)
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaises(ValueError):
            list(archive.frames(path,meta))

    @unittest.skipUnless(importlib.util.find_spec("zstandard"),"optional Zstandard")
    def test_archive_follower_recovery_and_retention(self):
        from contextlib import closing
        from unittest.mock import patch
        from history_audit import AuditStore
        from rolling_operator import ingest
        import base64
        rows = frames()[:735]
        class Source:
            def request(self,url,query):
                self.assertion(query)
                after = ids.index(query.split("=")[1])
                return dict(genesis=ids[0],common=ids[after],blocks=[
                    dict(id=ids[i+1],data=base64.b64encode(rows[i]).decode())
                    for i in range(after,min(after+8,len(rows)))])
            def assertion(self,query):
                if not query.startswith("branch?id="):
                    raise ValueError("unknown request")
        ids = [ONLINE_ANCHOR.hex()]+[ResearchHeader.decode(f[:120]).block_id.hex() for f in rows]
        directory = self.root/"archive"
        with patch.object(archive,"SEGMENT",730), closing(AuditStore(self.root,bytes(32),bytes(32))) as store:
            self.assertEqual(ingest(Source(),"peer",store,oracle,directory,1).head.height,8)
            chain = ingest(Source(),"peer",store,oracle,directory,100)
            self.assertEqual(chain.tip.hex(),ids[-1])
            self.assertEqual(store.load(oracle,"candidate").head.height,720)
            self.assertEqual(store.db.execute("SELECT count(*) FROM spool").fetchone()[0],725)
            meta = archive.offer(directory,730)
            segment = archive.object_path(directory,meta["digest"]),meta
            with closing(AuditStore(directory,bytes(32),bytes(32))) as dest:
                ingest(Source(),"peer",dest,oracle,self.root/"recovered",10)
                calls = []
                def verify(*args):
                    calls.append(1)
                    return oracle()
                restored = ingest(None,None,dest,verify,self.root/"recovered",0,segment)
                self.assertEqual(restored.tip.hex(),ids[730])
                self.assertEqual(len(calls),650)
                self.assertEqual(ingest(Source(),"peer",dest,verify,self.root/"recovered",1).head,chain.head)

    def test_suffix_resume_rotating_base_and_partial_page(self):
        import base64
        from rolling_operator import sync_suffix
        from rolling_state import encode
        rows = frames()[:130]
        ids = [ONLINE_ANCHOR.hex()]+[ResearchHeader.decode(f[:120]).block_id.hex() for f in rows]
        calls = []
        class Source:
            urls = ["empty","peer"]
            bad = False
            def request(self,url,query):
                after = ids.index(query.split("=")[1])
                batch = [dict(id=ids[i+1],data=base64.b64encode(rows[i]).decode())
                         for i in range(after,min(after+8,len(rows)))]
                if self.bad and batch:
                    batch[-1]["id"]="0"*64
                return dict(genesis=ids[0],common=ids[after],blocks=batch if url=="peer" else [])
        chain = LinearAudit(oracle)
        for i,f in enumerate(rows[:120],1):
            chain.accept(f[:120],f[120:],local_time=2**32)
            if i==60:
                first = encode(chain,chain.tip)
        second = encode(chain,chain.tip)
        def proof(*args):
            calls.append(1)
            return oracle()
        client = Source()
        path = self.root/"suffix.bin"
        def sync(raw):
            return sync_suffix(client,LinearAudit.from_verified(raw,proof),path,bytes(32),bytes(32),1)
        self.assertEqual(sync(first).head.height,68)
        self.assertEqual(sync(first).head.height,76)
        self.assertEqual(len(calls),16)
        self.assertEqual(sync(second).head.height,128)
        self.assertEqual(len(calls),24)
        before = path.read_bytes()
        client.bad=True
        with self.assertRaises(ValueError):
            sync(second)
        self.assertEqual(path.read_bytes(),before)
        client.bad=False
        self.assertEqual(sync(second).head.height,130)
        path.write_bytes(b"bad")
        self.assertEqual(sync(second).head.height,128)

    def test_pinned_release_suffix(self):
        import os
        from contextlib import ExitStack
        from online_node import Verifier, ResearchJournal, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT
        from release_checkpoint import read_release, install
        from rolling_operator import sync_suffix
        from rolling_state import encode

        snapshot = read_release(ONLINE_ANCHOR)
        by_id = {row[0]:frame for row,frame in zip(snapshot["entries"],snapshot["frames"])}
        with ExitStack() as stack:
            native = os.environ.get("MAXSAVE_TEST_ROLLING_NATIVE")
            backend = stack.enter_context(Verifier(Path(native))) if native else oracle
            journal = stack.enter_context(ResearchJournal(
                self.root/"release.db",ONLINE_ANCHOR,GENESIS_TIME,INITIAL_TARGET,
                backend,pow_limit=POW_LIMIT,disk_index=True))
            self.assertTrue(install(journal,snapshot))
            chain = journal.chain
            ids = [ONLINE_ANCHOR.hex()]+[key.hex() for key in chain.active_path()]
            boundary = (len(ids)-2)//60*60
            self.assertGreater(boundary,0)
            base = encode(chain,bytes.fromhex(ids[boundary]))
            calls = []

            def proof(key,raw):
                calls.append(raw)
                return backend(key,raw)

            class Source:
                urls = ["fixture"]

                def request(self,url,query):
                    pos = ids.index(query.split("=")[1])
                    return dict(genesis=ids[0],common=ids[pos],blocks=[
                        dict(id=key,data=by_id[key]) for key in ids[pos+1:pos+9]])

            suffix = len(ids)-1-boundary
            for pages,expected in [(1,min(8,suffix)),(8,suffix),(8,suffix)]:
                start = LinearAudit.from_verified(base,proof)
                result = sync_suffix(Source(),start,self.root/"suffix.bin",bytes(32),bytes(32),pages)
                self.assertEqual(len(calls),expected)
                self.assertEqual(result.head.height,boundary+expected)
            self.assertEqual(encode(result,result.tip),encode(chain,chain.tip))
