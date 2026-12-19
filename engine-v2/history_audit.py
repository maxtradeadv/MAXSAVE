"""Background audit of the miner's active branch. No journal writes."""
from contextlib import closing
from hashlib import sha256
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import threading
import time
import zlib

import ledger_snapshot
from rolling_state import unpack, INTERVAL, LIMIT, LinearAudit, encode, seal, resume
from pow_header_candidate import ResearchHeader
from rolling_archive import SEGMENT


class Mismatch(ValueError):
    pass


class Paused(Exception):
    pass


def source_rows(db, tip, height, start, stop):
    """Walk immutable hash links, never hold a read transaction over RandomX."""
    pending = []
    while height > start.head.height:
        if stop.is_set():
            raise Paused()
        row = db.execute("SELECT raw FROM lab_blocks WHERE block_id=?", (tip,)).fetchone()
        if row is None:
            raise Mismatch("missing historical header")
        header = ResearchHeader.decode(row[0])
        if header.block_id != tip:
            raise Mismatch("historical identity mismatch")
        pending.append(tip)
        tip, height = header.parent, height - 1
    if start.tip != tip or start.head.height != height:
        return None
    return reversed(pending)


class AuditStore:
    """Private, local-only MACs. One resume slot, one 60-block candidate and one archive boundary."""
    def __init__(self, directory, secret, rules, *, publish_dir=None):
        self.publish_dir = publish_dir
        self.secret, self.rules = secret, rules
        self.db = sqlite3.connect(str(directory / "audit.sqlite3"))
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS slots(name TEXT PRIMARY KEY,data BLOB NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS last_receipt(id INTEGER PRIMARY KEY CHECK(id=1),data BLOB NOT NULL)")

    def close(self):
        self.db.close()

    def load(self, backend, name="progress"):
        row = self.db.execute("SELECT data FROM slots WHERE name=? AND length(data)<=?",
                              (name, LIMIT+32)).fetchone()
        if not row:
            return None
        return resume(row[0], self.secret, self.rules, backend)

    def save(self, chain, *, candidate=False):
        blob = seal(chain, self.secret, self.rules)
        boundary = chain.head.height > 0 and chain.head.height % SEGMENT == 0
        if candidate and chain.head.height % INTERVAL:
            raise ValueError("wrong checkpoint boundary")
        if candidate or boundary:
            restored = resume(blob, self.secret, self.rules, chain.backend)
            if restored.head != chain.head or restored.context(restored.tip) != chain.context(chain.tip):
                raise Mismatch("checkpoint restore failed")
        if candidate:
            raw = unpack(blob[32:])
            description = ledger_snapshot.describe(chain, raw)
            record = ledger_snapshot.receipt(self.secret, self.rules, description)
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO slots VALUES('progress',?)", (blob,))
            if boundary:
                self.db.execute("INSERT OR REPLACE INTO slots VALUES('archive',?)", (blob,))
            if candidate:
                self.db.execute("INSERT OR REPLACE INTO slots VALUES('candidate',?)", (blob,))
                self.db.execute("INSERT OR REPLACE INTO last_receipt VALUES(1,?)", (record,))
        if candidate and self.publish_dir is not None:
            try:
                ledger_snapshot.publish(self.publish_dir,description,raw)
            except OSError:
                logging.getLogger(__name__).warning("Snapshot publication failed",exc_info=True)

    def recover_snapshot(self, client, backend, *, discover=None):
        row = self.db.execute("SELECT data FROM last_receipt WHERE id=1 AND length(data)=?",
                              (32+ledger_snapshot.HEADER.size,)).fetchone()
        if not row:
            raise ValueError("no local audit receipt")
        ledger_snapshot.authenticate(self.secret,self.rules,row[0])
        for name in ("progress","candidate"):
            try:
                current = self.load(backend,name)
            except (ValueError,TypeError,KeyError,zlib.error):
                continue
            if current is not None:
                raise ValueError("local audit state available, use normal resume")
        if discover is not None:
            client = discover()
        for url in client.urls:
            try:
                verified = ledger_snapshot.fetch(client,url,self.secret,self.rules,row[0],backend)
            except (OSError,ValueError,TypeError,KeyError,RecursionError):
                continue
            # Only restore the audit candidate. The next audit still checks ancestry.
            blob = seal(verified,self.secret,self.rules)
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO slots VALUES('candidate',?)",(blob,))
            return verified
        raise ValueError("no peer supplied the locally audited snapshot")

    def reset(self):
        with self.db:
            self.db.execute("DELETE FROM slots")
            self.db.execute("DELETE FROM last_receipt")


def resume_slots(store, backend, emit):
    """Keep the normal single read. On failure, prefer the newest valid fallback."""
    fallbacks = []
    for slot, interval in (("progress", 1), ("candidate", INTERVAL), ("archive", SEGMENT)):
        try:
            chain = store.load(backend, slot)
        except (ValueError, TypeError, KeyError, zlib.error):
            emit("cache audit tidak valid · " + slot)
            continue
        if not chain or not chain.head.height or chain.head.height % interval:
            continue
        if slot == "progress":
            yield slot, chain
        else:
            fallbacks.append((slot, chain))
    yield from sorted(fallbacks, key=lambda item: item[1].head.height, reverse=True)


def audit(db, store, backend, target, stop, emit, throttle=0):
    tip, height, expected = target
    for slot, chain in resume_slots(store, backend, emit):
        if chain.head.height > height:
            continue
        pending = source_rows(db, tip, height, chain, stop)
        if pending is not None:
            if slot != "progress":
                emit("audit lokal · %s · lanjut dari blok %d" % (slot,chain.head.height))
            break
    else:
        chain = LinearAudit(backend)
        pending = source_rows(db, tip, height, chain, stop)
        if pending is None:
            raise Mismatch("wrong genesis")
    saved = chain.head.height
    emit("verifikasi historis · %d/%d" % (saved, height))
    try:
        for ident in pending:
            if stop.is_set():
                raise Paused()
            row = db.execute("SELECT raw,payload FROM lab_blocks WHERE block_id=?", (ident,)).fetchone()
            if row is None:
                raise Mismatch("missing historical frame")
            before = time.monotonic()
            entry = chain.accept(*row, local_time=int(time.time()))
            if entry.block_id != ident:
                raise Mismatch("historical frame changed")
            if entry.height < height and (entry.height % INTERVAL == 0 or entry.height % SEGMENT == 0):
                store.save(chain, candidate=entry.height % INTERVAL == 0)
                saved = entry.height
                emit("checkpoint audit · %d/%d" % (saved, height))
            if throttle and stop.wait((time.monotonic()-before)*throttle):
                raise Paused()
    except Paused:
        if saved < chain.head.height < height:
            store.save(chain, candidate=chain.head.height % INTERVAL == 0)
        raise
    if chain.tip != tip or sha256(encode(chain, tip)).digest() != expected:
        raise Mismatch("historical audit disagrees with active state")
    store.save(chain, candidate=height % INTERVAL == 0)
    emit("state cabang aktif cocok · blok %d" % height)


def resource_pause(directory):
    if (directory / "pause").exists():
        return "manual"
    if shutil.disk_usage(directory).free < 128*1024**2:
        return "disk"
    try:
        import psutil
    except ImportError:
        return None
    if psutil.virtual_memory().available < 768*1024**2:
        return "memory"
    def probe(name, fallback):
        try:
            return getattr(psutil, name)()
        except (AttributeError, OSError, NotImplementedError, psutil.Error):
            return fallback
    battery = probe("sensors_battery", None)
    if battery and not battery.power_plugged and battery.percent < 25:
        return "battery"
    for name, sensors in probe("sensors_temperatures", {}).items():
        if name in ("coretemp", "k10temp", "cpu_thermal") and any(
                    s.current >= min(s.high or 85, 85) for s in sensors):
            return "temperature"
    return None


class BackgroundAudit:
    def __init__(self, root, native, auth, emit):
        self.root, self.native, self.auth, self.emit = Path(root), native, auth, emit
        self.stop = threading.Event()
        self.thread = None
        self.failure = None
        self.last = None
        self.retry = 0
        self.directory = self.root / "historical-audit"
        self.directory.mkdir(mode=0o700, exist_ok=True)
        self.quarantine = self.directory / "mismatch"
        self.check()

    def check(self):
        if self.failure or self.quarantine.exists():
            raise SystemExit("Mining paused: historical audit mismatch · " + str(self.quarantine))

    def schedule(self, journal):
        self.check()
        if self.thread and self.thread.is_alive() or time.monotonic() < self.retry:
            return
        chain = journal.chain
        if chain.tip == chain.anchor_id:
            return
        head = chain.entries[chain.tip]
        # Verify the startup state, then audit each newly crossed interval.
        if self.last:
            height, ident = self.last
            if (height <= head.height < (height//INTERVAL+1)*INTERVAL and
                    chain.ancestor_header(chain.tip, height).block_id == ident):
                return
        target = (chain.tip, head.height, sha256(encode(chain, chain.tip)).digest())
        self.thread = threading.Thread(target=self.run, args=(target,), daemon=True)
        self.thread.start()

    def run(self, target):
        from randomx_native_session import NativeSession
        from memory_budget import MemoryBudget
        session = None
        budget = MemoryBudget(336)
        next_probe = 0
        def proof(key, raw):
            nonlocal session, next_probe
            if time.monotonic() >= next_probe:
                reason = resource_pause(self.directory)
                if reason:
                    self.emit("audit tertunda · " + reason)
                    self.retry = time.monotonic()+60
                    raise Paused()
                next_probe = time.monotonic()+10
            if self.stop.is_set():
                raise Paused()
            if session is None or key != session.key:
                if session:
                    session.close()
                    session = None
                session = NativeSession(self.native, key, budget=budget, hash_timeout=120)
            return session(key, raw)
        try:
            if resource_pause(self.directory):
                self.retry = time.monotonic()+60
                self.emit("audit tertunda · resource")
                return
            path = (self.root / "v2.sqlite3").resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(path, uri=True)) as db, closing(AuditStore(self.directory, *self.auth)) as store:
                audit(db, store, proof, target, self.stop, self.emit, throttle=9)
            self.last = target[1], target[0]
        except Paused:
            pass
        except ValueError as error:
            self.failure = str(error)
            self.emit("validasi gagal · " + str(error))
            self.quarantine.write_text(target[0].hex()+"\n"+str(error), encoding="utf8")
        except Exception as error:
            self.retry = time.monotonic()+60
            self.emit("audit tertunda · " + type(error).__name__)
        finally:
            if session:
                session.close()

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join()
