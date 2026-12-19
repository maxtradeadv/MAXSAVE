"""Deterministic proof doubles for offline ledger/restart tests. No public writes."""
import base64
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import plistlib
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
import archive_service as service
import advance_mining_release as advance
import verify_dynamic_snapshot as dynamic
import prune_miner
from ledger_snapshot import describe, FILE
from rolling_state import encode
from history_audit import AuditStore
from pow_header_candidate import ResearchHeader
from online_node import encode_payload
from maxsave.local import wallet_writer, WalletWriterBusy


def proof(*args):
    return bytes(32)


def extend_test_chain(chain, count):
    payload = encode_payload("a"*64,0,[])
    pages = {}
    for i in range(count):
        parent = chain.tip
        target, _ = chain.context(parent)
        stamp = chain.head.timestamp + (86400 if not i else 180)
        header = ResearchHeader(parent,sha256(payload).digest(),target,stamp,i)
        frame = header.encode()+payload
        chain.accept(frame[:120],payload,local_time=stamp)
        pages["branch?id="+parent.hex()] = dict(genesis=dynamic.GENESIS.hex(),common=parent.hex(),
            blocks=[dict(id=chain.tip.hex(),data=base64.b64encode(frame).decode())])
    return pages


class Operations(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_launch_jobs_are_independent_unprivileged_and_absolute(self):
        for pub in (True,False):
            cfg=service.config(self.root,ROOT/"native",sys.executable,"relayuser",pub)
            job=plistlib.loads(plistlib.dumps(cfg))
            self.assertTrue(job["RunAtLoad"])
            self.assertEqual(job["UserName"],"relayuser")
            self.assertTrue(Path(job["ProgramArguments"][0]).is_absolute())
            self.assertEqual("KeepAlive" in job,not pub)
            if pub:
                self.assertEqual(job["StartInterval"],600)
                self.assertIn("--publish-dir",job["ProgramArguments"])
        self.assertNotIn("UserName",service.config(self.root,ROOT/"native",sys.executable))

    def test_quiet_recovery(self):
        same = (3090,"tip",3060)
        events = iter([same,same,OSError("offline"),OSError("offline"),same,(3091,"new",3060)])
        output = []
        def step():
            item=next(events)
            if isinstance(item,Exception):
                raise item
            return item
        with self.assertRaises(StopIteration):
            service.monitor(step,lambda seconds:self.assertEqual(seconds,60),
                            lambda *args,**kw:output.append(args[:2]))
        self.assertEqual(output,[("archive",3090),("archive paused","OSError"),
                                 ("archive",3090),("archive",3091)])

    def test_repair_only_authenticated_publication(self):
        base = dynamic.trusted_base(proof)
        public = self.root/"public"
        with closing(AuditStore(self.root,bytes(32),bytes(32))) as store:
            store.save(base,candidate=True)
            extend_test_chain(base,2)
            h=service.publish_verified(store,base,public)
            self.assertEqual(h,base.head.height-2)
            expected=(public/FILE).read_bytes()
            (public/FILE).write_bytes(b"failed")
            service.publish_verified(store,base,public)
            self.assertEqual((public/FILE).read_bytes(),expected)
            store.db.execute("UPDATE last_receipt SET data=zeroblob(length(data))")
            with self.assertRaises(ValueError):
                service.publish_verified(store,base,public)

    def test_day_offline_then_one_miner_restarts_and_snapshot_checks_suffix(self):
        base=dynamic.trusted_base(proof)
        start=base.head.height
        target=base.context(base.tip)[0]
        pages=extend_test_chain(base,60)
        first=next(iter(pages.values()))["blocks"][0]
        self.assertEqual(ResearchHeader.decode(base64.b64decode(first["data"])[:120]).target,target)
        self.assertGreater(base.context(base.tip)[0],target)
        raw=encode(base,base.tip)
        blob=describe(base,raw)+raw
        calls=[]
        def verify(*args):
            calls.append(1)
            return proof()
        with patch("verify_dynamic_snapshot.time.time",return_value=base.head.timestamp):
            with self.assertRaises(TimeoutError):
                dynamic.verify_snapshot(blob,lambda route: (_ for _ in ()).throw(TimeoutError()),verify)
            result=dynamic.verify_snapshot(blob,pages.__getitem__,verify)
            self.assertEqual(result.head.height,start+60)
            self.assertEqual(len(calls),60)
            self.assertEqual(result.tip,base.tip)
            altered=raw[:-1]+b"!"
            with self.assertRaisesRegex(ValueError,"differs"):
                dynamic.verify_snapshot(describe(base,altered)+altered,pages.__getitem__,proof)
            with self.assertRaisesRegex(ValueError,"budget"):
                dynamic.verify_snapshot(blob,pages.__getitem__,proof,59)
            with self.assertRaises(ValueError):
                dynamic.verify_snapshot(blob,pages.__getitem__,lambda *args:bytes([255])*32)

    def test_prune_preserves_journal_and_pending_delivery(self):
        cache=self.root/"verified-proof-cache"
        cache.mkdir()
        with closing(sqlite3.connect(self.root/"v2.sqlite3")) as db:
            db.executescript("""CREATE TABLE peer_delivery_ack(block_id);
                CREATE TABLE peer_outbox(block_id);
                CREATE TABLE lab_blocks(seq INTEGER PRIMARY KEY,raw);
                INSERT INTO lab_blocks VALUES(15,'retained');
                INSERT INTO peer_outbox VALUES(1);
                INSERT INTO peer_delivery_ack VALUES(1),(2);""")
        with closing(sqlite3.connect(cache/"proof-cache.sqlite3")) as db:
            db.execute("CREATE TABLE proofs(id)")
            db.executemany("INSERT INTO proofs VALUES (?)", ((i,) for i in range(10005)))
            db.commit()
        self.assertEqual(prune_miner.maintain(self.root),(1,5))
        with wallet_writer(self.root), self.assertRaises(WalletWriterBusy):
            prune_miner.maintain(self.root,apply=True)
        self.assertEqual(prune_miner.maintain(self.root,apply=True,compact=True),(1,5))
        self.assertEqual(prune_miner.maintain(self.root),(0,0))
        with closing(sqlite3.connect(self.root/"v2.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT * FROM lab_blocks").fetchall(),[(15,"retained")])
            self.assertEqual(db.execute("SELECT * FROM peer_delivery_ack").fetchall(),[(1,)])
            self.assertEqual(db.execute("SELECT * FROM peer_outbox").fetchall(),[(1,)])

    def test_outage_restart_preserves_unpublished_block_and_pruning_is_safe(self):
        from online_node import CloudMinerRelay, URL
        release=dynamic.read_release(dynamic.GENESIS)
        def journal():
            return dynamic.ResearchJournal(self.root/"v2.sqlite3",dynamic.GENESIS,dynamic.GENESIS_TIME,
                    dynamic.INITIAL_TARGET,proof,pow_limit=dynamic.POW_LIMIT,disk_index=True,
                    checkpoint=(b"a"*32,b"v"*32),checkpoint_interval=60,release_resume=True)
        with journal() as db:
            self.assertTrue(dynamic.install(db,release,URL))
            old=db.chain.tip
            timestamp=db.chain.entries[old].timestamp + 86400
            relay=CloudMinerRelay(URL)
            with patch.object(relay,"request",side_effect=TimeoutError()):
                self.assertFalse(relay.sync_coin(db))
            self.assertEqual(db.chain.tip,old)
        with journal() as db:
            self.assertEqual(db.chain.tip,old)
            payload=encode_payload("a"*64,0,[])
            header=ResearchHeader(old,sha256(payload).digest(),db.chain.context(old)[0],timestamp,1)
            entry=db.accept(header.encode(),payload,local_time=timestamp,enqueue=True)
            db.acknowledge_peer_delivery(URL,entry.block_id)
        prune_miner.maintain(self.root,apply=True,compact=True)
        with journal() as db:
            self.assertEqual(db.chain.tip,entry.block_id)
            self.assertEqual(db.pending_delivery()[0][0],entry.block_id)
            db.acknowledge_delivery(entry.block_id)
        self.assertEqual(prune_miner.maintain(self.root,apply=True),(1,0))
        with journal() as db:
            self.assertEqual(db.chain.tip,entry.block_id)
            self.assertFalse(db.pending_delivery())
