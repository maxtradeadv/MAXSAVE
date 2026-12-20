"""Real block frames and consensus transitions. Unit-test proof oracle, no mining."""
import base64
import json
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
import zlib

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
import online_node as node
from release_checkpoint import read_release
from history_audit import AuditStore, audit, Mismatch, Paused
from rolling_state import LinearAudit, encode, seal, resume, unpack


def frames():
    data = read_release(node.GENESIS)
    rows = {r[0]:(r[1],f) for r,f in zip(data['entries'],data['frames'])}
    key = data['tip']
    path = []
    while key in rows:
        key, frame = rows[key]
        path.append(base64.b64decode(frame))
    return path[::-1]


def oracle(*args):
    return bytes(32)


class RollingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = frames()

    def test_resume_epoch_and_consensus(self):
        chain = LinearAudit(oracle)
        for height, frame in enumerate(self.frames,1):
            chain.accept(frame[:120],frame[120:],local_time=2**32)
            if height in (60, 2047, 2048, 2114, 3000):
                other = resume(seal(chain,bytes(32),bytes(32)),bytes(32),bytes(32),oracle)
                self.assertEqual(chain.head,other.head)
                self.assertEqual(chain.context(chain.tip),other.context(other.tip))
                chain = other
        self.assertEqual(chain.tip.hex(),read_release(node.GENESIS)["tip"])
        self.assertEqual(chain.head.state.issued,json.loads(Path(__file__).with_name("release_expectations.json").read_text())["issued"])
        self.assertLess(len(chain.entries),2200)
        self.assertEqual(sum(e.state is not None for e in chain.entries.values()),1)
        with self.assertRaises(ValueError):
            resume(seal(chain,bytes(32),bytes(32)),bytes(32),bytes([1])*32,oracle)
        with self.assertRaises(ValueError):
            unpack(zlib.compress(b"valid")+b"trailing")

    def test_audit_restart_and_mismatch(self):
        with tempfile.TemporaryDirectory() as d, closing(sqlite3.connect(":memory:")) as db, \
                closing(AuditStore(Path(d),bytes(32),bytes(32))) as store:
            db.execute("CREATE TABLE lab_blocks(block_id BLOB PRIMARY KEY,raw BLOB,payload BLOB)")
            chain = LinearAudit(oracle)
            for frame in self.frames[:125]:
                entry=chain.accept(frame[:120],frame[120:],local_time=2**32)
                db.execute("INSERT INTO lab_blocks VALUES (?,?,?)",(entry.block_id,frame[:120],frame[120:]))
            target=(chain.tip,125,sha256(encode(chain,chain.tip)).digest())
            stop=threading.Event()
            calls=[]
            def proof(key,raw):
                calls.append(raw)
                if len(calls)==67:stop.set()
                return oracle()
            with self.assertRaises(Paused):
                audit(db,store,proof,target,stop,lambda _:None)
            self.assertEqual(store.load(oracle).head.height,67)
            self.assertEqual(store.load(oracle,"candidate").head.height,60)
            stop.clear()
            audit(db,store,proof,target,stop,lambda _:None)
            self.assertEqual(len(calls),125)
            self.assertEqual(store.load(oracle,"candidate").head.height,120)
            self.assertEqual(store.db.execute("SELECT count(*) FROM slots").fetchone()[0],2)
            with self.assertRaises(Mismatch):
                audit(db,store,proof,(chain.tip,125,bytes(32)),stop,lambda _:None)

            # The last five blocks switch to an alternative child at height 121.
            fork = store.load(oracle,"candidate")
            raw = bytearray(self.frames[120][:120])
            raw[-1] ^= 1
            payload = self.frames[120][120:]
            entry = fork.accept(bytes(raw),payload,local_time=2**32)
            db.execute("INSERT INTO lab_blocks VALUES (?,?,?)",(entry.block_id,bytes(raw),payload))
            target = (fork.tip,121,sha256(encode(fork,fork.tip)).digest())
            audit(db,store,proof,target,stop,lambda _:None)
            self.assertEqual(len(calls),126)
            self.assertEqual(store.load(oracle).head,fork.head)

    def test_absent_sensors_and_manual_pause(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from history_audit import resource_pause
        def unavailable():
            raise FileNotFoundError()
        sensors = SimpleNamespace(sensors_battery=unavailable,sensors_temperatures=unavailable,
            virtual_memory=lambda:SimpleNamespace(available=2**31),Error=RuntimeError)
        with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules,psutil=sensors):
            directory=Path(root)
            self.assertIsNone(resource_pause(directory))
            (directory/"pause").touch()
            self.assertEqual(resource_pause(directory),"manual")

    def test_archive_recovery_checks_authentication_and_ancestry(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d, closing(sqlite3.connect(":memory:")) as db, \
                closing(AuditStore(Path(d),bytes(32),bytes(32))) as store, \
                patch("history_audit.SEGMENT",100):
            db.execute("CREATE TABLE lab_blocks(block_id BLOB PRIMARY KEY,raw BLOB,payload BLOB)")
            chain = LinearAudit(oracle)
            fork = LinearAudit(oracle)
            for i,frame in enumerate(self.frames[:225],1):
                entry = chain.accept(frame[:120],frame[120:],local_time=2**32)
                db.execute("INSERT INTO lab_blocks VALUES (?,?,?)",(entry.block_id,frame[:120],frame[120:]))
                if i<200:
                    fork.accept(frame[:120],frame[120:],local_time=2**32)
            calls = []
            def proof(*args):
                calls.append(1)
                return oracle()
            def run(view):
                calls.clear()
                target = (view.tip,view.head.height,sha256(encode(view,view.tip)).digest())
                audit(db,store,proof,target,threading.Event(),lambda _:None)
                return len(calls)
            self.assertEqual(run(chain),225)
            self.assertEqual(store.load(oracle,"archive").head.height,200)
            self.assertEqual(store.db.execute("SELECT count(*) FROM slots").fetchone()[0],3)
            self.assertEqual(store.load(oracle,"candidate").head.height,180)
            store.db.execute("UPDATE slots SET data=zeroblob(99) WHERE name='progress'")
            self.assertEqual(run(chain),25)  # archive 200 beats the older candidate
            store.db.execute("UPDATE slots SET data=zeroblob(99) WHERE name!='archive'")
            self.assertEqual(run(chain),25)
            raw = bytearray(self.frames[199][:120])
            raw[-1] ^= 1
            payload = self.frames[199][120:]
            alt = fork.accept(bytes(raw),payload,local_time=2**32)
            db.execute("INSERT INTO lab_blocks VALUES (?,?,?)",(alt.block_id,bytes(raw),payload))
            store.db.execute("DELETE FROM slots WHERE name!='archive'")
            self.assertEqual(run(fork),200)
            store.db.execute("UPDATE slots SET data=zeroblob(99)")
            self.assertEqual(run(fork),200)
