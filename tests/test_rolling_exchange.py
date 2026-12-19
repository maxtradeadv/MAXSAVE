import importlib.util
import tempfile
import unittest
from pathlib import Path
from hashlib import sha256
from urllib.parse import urlsplit
from test_rolling_audit import frames, oracle, LinearAudit
from pow_header_candidate import ResearchHeader
from pow_chain_candidate import ONLINE_ANCHOR
import archive_io as release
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

    def test_no_remote_state_or_vote_routes(self):
        for route in ("rolling","rolling-vote"):
            with self.assertRaises(ValueError):
                release.serve(self.root,route,"")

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
        from archive_node import recover_segment
        class Multiple(Peer):
            urls = ["wrong", "broken", "healthy"]
            def request(self, url, resource):
                if url == "wrong":
                    return dict(meta, tip="00"*32)
                if url == "broken" and "offset=262144" in resource:
                    raise OSError("interrupted")
                result = super().request(url, resource)
                if url == "broken" and "offset=0" in resource:
                    result["data"] = "AAAA" + result["data"][4:]
                return result
        peers = Multiple(self.root)
        restored, manifest = recover_segment(peers, self.root/"multi",10000,ONLINE_ANCHOR,parent)
        self.assertEqual(manifest, meta)
        self.assertEqual(list(archive.frames(restored,manifest)),rows)
        self.assertEqual(sum("offset=0" in call for call in peers.calls),2)
        with self.assertRaisesRegex(ValueError, "no peer"):
            recover_segment(peers,self.root/"wrong",10000,ONLINE_ANCHOR,bytes([1])*32)
        self.assertFalse(archive.index_path(self.root/"wrong",10000).exists())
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
        from archive_node import ingest, follow_once
        import history_audit
        import base64
        rows = frames()[:735]
        class Source:
            urls = ("offline","peer")
            def request(self,url,query):
                if url=="offline":
                    raise OSError("offline")
                self.assertion(query)
                after = ids.index(query.split("&")[0].split("=")[1])
                return dict(genesis=ids[0],common=ids[after],blocks=[
                    dict(id=ids[i+1],data=base64.b64encode(rows[i]).decode())
                    for i in range(after,min(after+8,len(rows)))])
            def assertion(self,query):
                if not query.startswith("branch?id="):
                    raise ValueError("unknown request")
        ids = [ONLINE_ANCHOR.hex()]+[ResearchHeader.decode(f[:120]).block_id.hex() for f in rows]
        directory = self.root/"archive"
        with patch.object(archive,"SEGMENT",730), patch.object(history_audit,"SEGMENT",730), closing(AuditStore(self.root,bytes(32),bytes(32))) as store:
            self.assertEqual(follow_once(Source(),store,oracle,directory,1).head.height,8)
            class Partial(Source):
                urls = ("broken", "peer")
                def request(self, url, query):
                    response = super().request(url, query)
                    if url == "broken":
                        response["blocks"][2]["id"] = "00"*32
                    return response
            self.assertEqual(follow_once(Partial(),store,oracle,directory,1).head.height,16)
            chain = ingest(Source(),"peer",store,oracle,directory,100)
            self.assertEqual(store.load(oracle,"archive").head.height,730)
            self.assertEqual(chain.tip.hex(),ids[-1])
            self.assertEqual(store.load(oracle,"candidate").head.height,720)
            self.assertEqual(store.db.execute("SELECT count(*) FROM spool").fetchone()[0],725)
            # 730 is newer than candidate 720, just as 10,000 is newer than 9,960.
            with store.db:
                store.db.execute("UPDATE slots SET data=x'00' WHERE name='progress'")
            self.assertEqual(ingest(Source(),"peer",store,oracle,directory,0).head.height,730)
            self.assertEqual(store.db.execute("SELECT max(height) FROM spool").fetchone()[0],730)
            self.assertEqual(follow_once(Source(),store,oracle,directory,1).tip,chain.tip)
            with store.db:
                store.db.execute("UPDATE slots SET data=x'00'")
            with self.assertRaisesRegex(ValueError, "no authenticated"):
                ingest(Source(),"peer",store,oracle,directory,1)
            self.assertEqual(store.db.execute("SELECT max(height) FROM spool").fetchone()[0],735)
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
        from archive_node import sync_suffix
        from rolling_state import encode
        rows = frames()[:130]
        ids = [ONLINE_ANCHOR.hex()]+[ResearchHeader.decode(f[:120]).block_id.hex() for f in rows]
        calls = []
        class Source:
            urls = ["empty","peer"]
            bad = False
            def request(self,url,query):
                after = ids.index(query.split("&")[0].split("=")[1])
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
        from archive_node import sync_suffix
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
                    pos = ids.index(query.split("&")[0].split("=")[1])
                    return dict(genesis=ids[0],common=ids[pos],blocks=[
                        dict(id=key,data=by_id[key]) for key in ids[pos+1:pos+9]])

            suffix = len(ids)-1-boundary
            for pages,expected in [(1,min(8,suffix)),(8,suffix),(8,suffix)]:
                start = LinearAudit.from_verified(base,proof)
                result = sync_suffix(Source(),start,self.root/"suffix.bin",bytes(32),bytes(32),pages)
                self.assertEqual(len(calls),expected)
                self.assertEqual(result.head.height,boundary+expected)
            self.assertEqual(encode(result,result.tip),encode(chain,chain.tip))

    def test_fork_recovery_and_invalid_peer_isolation(self):
        import base64
        from dataclasses import replace
        from archive_node import sync_suffix
        from rolling_state import encode
        rows = frames()[:70]
        base = LinearAudit(oracle)
        for f in rows[:60]:
            base.accept(f[:120],f[120:],local_time=2**32)
        original = encode(base,base.tip)
        path = self.root/"fork.bin"
        def record(frame):
            return dict(id=ResearchHeader.decode(frame[:120]).block_id.hex(),
                        data=base64.b64encode(frame).decode())
        old = [record(f) for f in rows[60:68]]
        fork = []
        parent = base.tip
        for frame in rows[60:]:
            header = ResearchHeader.decode(frame[:120])
            other = replace(header,parent=parent,nonce=header.nonce^1)
            fork.append(record(other.encode()+frame[120:]))
            parent = other.block_id
        requests = []
        class Source:
            urls = ["broken","good"]
            branch = old
            def request(self,url,query):
                ids = [item.split("=")[1] for item in query.split("&")]
                requests.append((url,ids))
                keys = [base.tip.hex()]+[r["id"] for r in self.branch]
                common = next(x for x in ids if x in keys)
                start = keys.index(common)
                batch = self.branch[start:start+8]
                if url=="broken" and batch:
                    batch[-1]=dict(batch[-1],id="0"*64)
                return dict(genesis=keys_genesis,common=common,blocks=batch)
        keys_genesis = ONLINE_ANCHOR.hex()
        source = Source()
        def sync(pages):
            return sync_suffix(source,base,path,bytes(32),bytes(32),pages)
        tip = sync(1)
        self.assertEqual(tip.tip.hex(),old[-1]["id"])
        self.assertEqual(requests[0][1],requests[1][1])
        before = path.read_bytes()
        source.branch = fork[:7]
        self.assertEqual(sync(2).tip,tip.tip)
        source.branch = fork[:8]
        self.assertEqual(sync(2).tip,tip.tip)
        self.assertEqual(path.read_bytes(),before)
        source.branch = fork
        self.assertEqual(sync(1).tip,tip.tip)
        self.assertEqual(sync(2).tip.hex(),fork[-1]["id"])
        self.assertEqual(sync(1).head.height,70)
        self.assertEqual(encode(base,base.tip),original)
