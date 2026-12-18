from contextlib import ExitStack
from pathlib import Path
import base64
import os
import tempfile
import time
import unittest

from test_rolling_audit import frames, oracle, LinearAudit
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from history_audit import AuditStore
from checkpoint_coordinator import coordinate
from rolling_miner import RollingMiner
from rolling_release import serve
from pow_header_candidate import ResearchHeader
from online_node import GENESIS,Verifier
from urllib.parse import urlsplit


class Network:
    urls = ["bad","first","duplicate"]
    delivered = False

    def __init__(self,root,rows):
        self.root=root
        self.rows=rows
        self.ids=[GENESIS.hex()]+[ResearchHeader.decode(f[:120]).block_id.hex() for f in rows]

    def request(self,url,query):
        if url=="bad":
            raise OSError("offline")
        route=urlsplit(query)
        if route.path=="status":
            return dict(genesis=GENESIS.hex(),branch_locator=True,emission_version=4,database_ok=True,
                        local_tip=self.ids[-1],local_height=len(self.rows))
        if route.path=="branch":
            index=self.ids.index(route.query.split("&")[0][3:])
            return dict(genesis=GENESIS.hex(),common=self.ids[index],blocks=[
                dict(id=self.ids[i+1],data=base64.b64encode(self.rows[i]).decode())
                for i in range(index,min(index+8,len(self.rows)))])
        return serve(self.root/"public-rolling",route.path,route.query)

    def publish(self,raw,payload):
        return int(self.delivered)


class CoordinatorTest(unittest.TestCase):
    def test_two_operators_and_miner(self):
        with ExitStack() as stack:
            root=Path(stack.enter_context(tempfile.TemporaryDirectory()))
            a,b=root/"a",root/"b"
            a.mkdir()
            b.mkdir()
            keys=[Ed25519PrivateKey.generate() for _ in range(3)]
            policy=dict(epoch=1,minimum_height=60,keys=[
                k.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex() for k in keys])
            auth=os.urandom(32),os.urandom(32)
            source=frames()
            chain=LinearAudit(oracle)
            for frame in source[:60]:
                chain.accept(frame[:120],frame[120:],local_time=int(time.time()))
            first=AuditStore(a,*auth)
            second=AuditStore(b,*auth)
            for store in (first,second):
                stack.callback(store.close)
                store.save(chain,candidate=True)
            now=int(time.time())
            peer=Network(a,source[:70])
            self.assertEqual(coordinate(a,first,oracle,peer,policy,keys[0],now),"waiting for quorum")
            self.assertFalse((a/"public-rolling/latest.bin").exists())
            self.assertEqual(coordinate(b,second,oracle,peer,policy,keys[1],now),"published")
            self.assertEqual(coordinate(b,second,oracle,peer,policy,keys[1],now),"current")
            peer.root=b
            native=os.environ.get("MAXSAVE_TEST_ROLLING_NATIVE")
            verify=stack.enter_context(Verifier(Path(native))) if native else oracle
            calls=[]
            def proof(*args):
                calls.append(1)
                return verify(*args)
            def miner():
                return RollingMiner(root/"miner",peer,policy,proof,auth,0)
            session=miner()
            self.assertTrue(session.sync(session,now))
            self.assertEqual(session.chain.head.height,70)
            self.assertEqual(len(calls),10)
            session=miner()
            self.assertTrue(session.sync(session,now))
            self.assertEqual(len(calls),10)
            frame=source[70]
            session.accept(frame[:120],frame[120:],enqueue=True,local_time=now)
            self.assertTrue(session.pending_delivery())
            restarted=miner()
            self.assertFalse(restarted.sync(restarted,now))
            peer.delivered=True
            restarted.flush_deliveries(restarted)
            self.assertFalse(restarted.pending_delivery())
            restarted.expires=now-1
            with self.assertRaises(SystemExit):
                restarted.check()
            for frame in source[60:120]:
                chain.accept(frame[:120],frame[120:],local_time=now)
            for store in (first,second):
                store.save(chain,candidate=True)
            self.assertEqual(coordinate(a,first,oracle,peer,policy,keys[0],now),"waiting for quorum")
            peer.root=a
            self.assertEqual(coordinate(b,second,oracle,peer,policy,keys[1],now),"published")
            peer.root=b
            self.assertEqual(miner().base.head.height,120)

    def test_miner_cli_boots_release_suffix_with_discovered_quorum(self):
        from unittest.mock import patch
        from contextlib import redirect_stdout
        from io import StringIO
        import sys,json,sqlite3
        import online_node
        from rolling_release import publish,describe,endorse
        source=frames()
        base=LinearAudit(oracle)
        for f in source[:3000]:
            base.accept(f[:120],f[120:],local_time=int(time.time()))
        keys=[Ed25519PrivateKey.generate() for _ in range(3)]
        policy=dict(epoch=1,minimum_height=3000,keys=[
            k.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex() for k in keys])
        expires=int(time.time())+3600
        meta,blob=describe(base,1,expires)
        votes=[endorse(base,policy,expires,k) for k in keys[:2]]
        signed=dict(meta=meta,signatures={v["key"]:v["signature"] for v in votes})
        class Ready(Exception):
            pass
        with tempfile.TemporaryDirectory() as d,ExitStack() as stack:
            root=Path(d)
            publish(root/"public-rolling"/"latest.bin",policy,signed,blob,oracle)
            config=root/"policy.json"
            config.write_text(json.dumps(policy))
            peer=Network(root,source)
            peer.packages=lambda:[]
            native=os.environ.get("MAXSAVE_TEST_ROLLING_NATIVE")
            if not native:
                stack.enter_context(patch.object(online_node.Verifier,"__call__",lambda *args:oracle()))
            args=["miner","--native",native or __file__,"--data-dir",str(root/"miner"),
                  "--wallet-data-dir",str(root/"wallet"),"--address","a"*64,
                  "--checkpoint-policy",str(config),"--light","--no-cloudflare"]
            stack.enter_context(patch.object(sys,"argv",args))
            stack.enter_context(patch("rolling_miner.clients",return_value=peer))
            scheduler=stack.enter_context(patch.object(online_node,"MiningScheduler"))
            worker=scheduler.return_value.__enter__.return_value
            worker.set_job.side_effect=Ready()
            for _ in range(2):
                log=StringIO()
                with redirect_stdout(log),self.assertRaises(Ready):
                    online_node.main()
                header=worker.set_job.call_args[0][0]
                self.assertEqual(header.parent.hex(),peer.ids[-1])
                self.assertIn("quorum checkpoint",log.getvalue())
            with sqlite3.connect(root/"miner"/"v2.sqlite3") as db:
                self.assertEqual(db.execute("select count(*) from lab_blocks").fetchone()[0],0)
            db.close()

    def test_watch_signs_only_after_verified_catchup(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from checkpoint_coordinator import watch
        from rolling_release import read_small
        from contextlib import closing
        import json
        rows=frames()[:70]
        keys=[Ed25519PrivateKey.generate() for _ in range(3)]
        policy=dict(epoch=1,minimum_height=60,keys=[
            k.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex() for k in keys])
        class Tick(Exception):
            pass
        with tempfile.TemporaryDirectory() as d, patch("checkpoint_coordinator.time.sleep",side_effect=Tick):
            root=Path(d)
            peer=Network(root,rows)
            peer.urls=["first"]
            a=SimpleNamespace(root=root,peer=["first"],pages=8)
            with closing(AuditStore(root,bytes(32),bytes(32))) as store:
                with self.assertRaises(Tick):
                    watch(a,oracle,peer,store,keys[0],policy)
                vote=root/"public-rolling"/"vote.json"
                self.assertFalse(vote.exists())
                with self.assertRaises(Tick):
                    watch(a,oracle,peer,store,keys[0],policy)
                self.assertEqual(json.loads(read_small(vote))["meta"]["height"],60)
                self.assertFalse((vote.parent/"latest.bin").exists())
                with store.db:
                    store.db.execute("UPDATE signed_boundary SET digest='conflict'")
                with self.assertRaisesRegex(ValueError,"conflicting vote"):
                    coordinate(root,store,oracle,peer,policy,keys[0])
