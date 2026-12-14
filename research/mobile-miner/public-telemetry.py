"""Research-only permissionless signed telemetry; no wallet keys or consensus authority."""
import hashlib
import hmac
import json
import secrets
import sqlite3
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

DOMAIN = b"MAXSAVE/public-telemetry/v1\x00"
GENESIS = "c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389"
HEX = re.compile(r"[0-9a-f]{64}")
FIELDS = {"schema", "genesis", "identity", "timestamp", "rate_milli_hs", "device", "source", "ledger_authority"}
DEVICES = {"iMac", "MacBook", "macOS", "Windows", "Linux", "Android", "iPhone", "iPad", "iOS", "Other", "Desktop"}
RETENTION_SECONDS = 72 * 3600
MIN_INTERVAL = 3300

def identity(path):
    """Create a dedicated local identity without registration; never read wallet keys."""
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        if path.is_symlink() or not path.is_file():
            raise ValueError("Invalid identity file")
        with path.open("rb") as stream:
            raw = stream.read(33)
        return Ed25519PrivateKey.from_private_bytes(raw)
    key = Ed25519PrivateKey.generate()
    with os.fdopen(fd, "wb") as stream:
        stream.write(key.private_bytes_raw())
    return key

def canonical(report):
    return DOMAIN + json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")

def sign(key, rate_milli_hs, timestamp=None, device="Desktop", wallet=None):
    if device not in DEVICES:
        raise ValueError("invalid device label")
    report = dict(schema=1, genesis=GENESIS, identity=key.public_key().public_bytes_raw().hex(),
                  timestamp=int(time.time()) if timestamp is None else timestamp,
                  rate_milli_hs=rate_milli_hs, device=device, source="miner-reported", ledger_authority=False)
    if wallet is not None:
        if not isinstance(wallet,str) or not HEX.fullmatch(wallet):
            raise ValueError("invalid public mining address")
        report.update(schema=2,wallet=wallet)
    return dict(report=report, signature=key.sign(canonical(report)).hex())

def verify(envelope, now):
    if not isinstance(envelope, dict) or set(envelope) != {"report", "signature"}:
        return False
    r, sig = envelope["report"], envelope["signature"]
    if not isinstance(r, dict) or set(r) not in (FIELDS,FIELDS|{"wallet"}) or not isinstance(sig,str) or not re.fullmatch(r"[0-9a-f]{128}",sig):
        return False
    if (type(r["schema"]) is not int or r["schema"] not in (1,2) or
        (r["schema"]==2)!=("wallet" in r) or
        ("wallet" in r and (not isinstance(r["wallet"],str) or not HEX.fullmatch(r["wallet"]))) or r["genesis"] != GENESIS or
        not isinstance(r["identity"],str) or not HEX.fullmatch(r["identity"]) or
        type(now) is not int or type(r["timestamp"]) is not int or r["timestamp"]<0 or abs(now-r["timestamp"]) > 300 or
        type(r["rate_milli_hs"]) is not int or not 0 <= r["rate_milli_hs"] <= 10**15 or
        not isinstance(r["device"],str) or r["device"] not in DEVICES or r["source"] != "miner-reported" or r["ledger_authority"] is not False):
        return False
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(r["identity"])).verify(bytes.fromhex(sig),canonical(r))
        return True
    except (InvalidSignature,ValueError):
        return False

class ResearchStore:
    """Bounded local prototype, not Sybil resistant, not a public HTTP endpoint."""
    def __init__(self, capacity=1024):
        if type(capacity) is not int or not 1 <= capacity <= 65536:
            raise ValueError("capacity")
        self.capacity = capacity
        self.rows = {}
    def ingest(self, raw, now):
        if not isinstance(raw,bytes) or len(raw)>2048:
            return False
        try:
            envelope=json.loads(raw)
        except (ValueError,RecursionError):
            return False
        if not verify(envelope,now):
            return False
        r=envelope["report"]
        self.rows={k:v for k,v in self.rows.items() if now-v["timestamp"]<RETENTION_SECONDS}
        old=self.rows.get(r["identity"])
        if old and (r["timestamp"]<=old["timestamp"] or r["timestamp"]-old["timestamp"]<MIN_INTERVAL or r["timestamp"]//3600<=old["timestamp"]//3600):
            return False
        if old is None and len(self.rows)>=self.capacity:
            return False
        self.rows[r["identity"]]=r.copy()
        return True

class AdmissionGate:
    """Research-only stateless relay challenge. Raises cost, not proof of unique miners.

    Relay-specific secret is never distributed to miners. Challenge binds the
    exact signed envelope; short expiry and bounded store prevent unbounded memory.
    No RandomX or mining consensus work is performed.
    """
    def __init__(self, secret, bits=16):
        if not isinstance(secret, bytes) or len(secret)<32 or type(bits) is not int or not 8<=bits<=24:
            raise ValueError("invalid admission policy")
        self.secret, self.bits = secret, bits

    def challenge(self, raw, now):
        if not isinstance(raw, bytes) or len(raw)>2048:
            raise ValueError("invalid envelope size")
        epoch=now//60
        digest=hashlib.sha256(raw).hexdigest()
        message=f"MAXSAVE/telemetry-admission/v1:{epoch}:{self.bits}:{digest}".encode("ascii")
        return dict(epoch=epoch,bits=self.bits,tag=hmac.new(self.secret,message,hashlib.sha256).hexdigest())

    def accepts(self, raw, challenge, nonce, now):
        if not isinstance(raw,bytes) or len(raw)>2048 or not isinstance(challenge,dict):
            return False
        if set(challenge)!={"epoch","bits","tag"} or type(challenge["epoch"]) is not int or challenge["epoch"] not in (now//60,now//60-1):
            return False
        if type(challenge["bits"]) is not int or challenge["bits"]!=self.bits or not isinstance(challenge["tag"],str) or not HEX.fullmatch(challenge["tag"]):
            return False
        if type(nonce) is not int or not 0<=nonce<2**64:
            return False
        expected=self.challenge(raw,challenge["epoch"]*60)
        if not hmac.compare_digest(expected["tag"],challenge["tag"]):
            return False
        digest=hashlib.sha256(bytes.fromhex(challenge["tag"])+nonce.to_bytes(8,"big")).digest()
        return int.from_bytes(digest,"big") < 1 << (256-self.bits)

def solve_challenge(challenge, max_attempts=262144):
    """Optional bounded admission work, never run inside mining or proof verification."""
    if not isinstance(challenge,dict) or type(challenge.get("bits")) is not int or not 8<=challenge["bits"]<=24 or not isinstance(challenge.get("tag"),str) or not HEX.fullmatch(challenge["tag"]):
        raise ValueError("invalid challenge")
    if type(max_attempts) is not int or not 1<=max_attempts<=2**24:
        raise ValueError("invalid attempt budget")
    prefix=bytes.fromhex(challenge["tag"])
    target=1 << (256-challenge["bits"])
    start=secrets.randbits(52)
    for offset in range(max_attempts):
        nonce=start+offset
        if int.from_bytes(hashlib.sha256(prefix+nonce.to_bytes(8,"big")).digest(),"big")<target:
            return nonce
    return None

class AdmissionStore(ResearchStore):
    """Prototype admission before signature validation, no public transport yet."""
    def __init__(self, gate, capacity=1024):
        super().__init__(capacity)
        self.gate=gate
    def ingest_admitted(self, raw, challenge, nonce, now):
        if not self.gate.accepts(raw,challenge,nonce,now):
            return False
        return super().ingest(raw,now)

def relay_seeds(values):
    """Normalize an operator-controlled bootstrap list; never trust unsolicited URLs.

    Public discovery transport is deliberately separate from this offline policy.
    DNS/IP egress validation is required before any server-side network requests.
    """
    if not isinstance(values,list) or not 1<=len(values)<=8:
        raise ValueError("invalid relay list")
    result=[]
    for value in values:
        if not isinstance(value,str) or not 1<=len(value)<=512 or any(ord(c)<=32 or ord(c)>=127 for c in value) or "\\" in value or "%" in value:
            raise ValueError("invalid relay URL")
        u=urlsplit(value)
        if u.scheme!="https" or not u.hostname or u.username is not None or u.password is not None or u.query or u.fragment or u.path not in ("","/"):
            raise ValueError("invalid relay URL")
        if not re.fullmatch(r"[a-zA-Z0-9.-]+",u.hostname) or "." not in u.hostname or u.port not in (None,443,8443):
            raise ValueError("invalid relay host")
        origin="https://"+u.hostname.lower()+(":"+str(u.port) if u.port not in (None,443) else "")
        if origin not in result:
            result.append(origin)
    return result

def merge_signed_snapshots(snapshots, now, capacity=65536):
    """Offline aggregation of bounded snapshots from independent relay operators.

    Verify original signatures, not relay-supplied totals. A conflicting signed
    report for the same identity/timestamp is excluded until a newer report.
    Counts are observations only, not an estimate of unique people or network PoW.
    """
    if type(capacity) is not int or not 1<=capacity<=65536 or not isinstance(snapshots,list) or len(snapshots)>8:
        raise ValueError("invalid snapshot budget")
    selected={}
    for snapshot in snapshots:
        if not isinstance(snapshot,list) or len(snapshot)>capacity:
            raise ValueError("snapshot exceeds budget")
        for envelope in snapshot:
            r=envelope.get("report",{}) if isinstance(envelope,dict) else {}
            stamp=r.get("timestamp")
            if type(stamp) is not int or stamp>now+300 or now-stamp>RETENTION_SECONDS or not verify(envelope,stamp):
                continue
            k=r["identity"]
            previous=selected.get(k)
            if previous is None:
                if len(selected)>=capacity:
                    raise ValueError("aggregate capacity exceeded")
                selected[k]=(r["timestamp"],r.copy(),False)
            elif r["timestamp"]>previous[0]:
                selected[k]=(r["timestamp"],r.copy(),False)
            elif r["timestamp"]==previous[0] and r!=previous[1]:
                selected[k]=(previous[0],previous[1],True)
    rows=[v[1] for _,v in sorted(selected.items()) if not v[2]]
    return dict(source="miner-reported",ledger_authority=False,observed_identities=len(rows),
                rate_milli_hs=sum(r["rate_milli_hs"] for r in rows),conflicts=sum(v[2] for v in selected.values()),workers=rows)

class DiskRelayStore:
    """Local disk-backed shard; bounded admission and indexed cursor pagination.

    Not a distributed database or public service. Single operator owns each
    database. Keep original signed reports for independent aggregation.
    """
    def __init__(self, path, gate, capacity=65536, shard=0, shard_count=1):
        if type(capacity) is not int or not 1<=capacity<=1000000 or type(shard_count) is not int or not 1<=shard_count<=256 or type(shard) is not int or not 0<=shard<shard_count:
            raise ValueError("invalid shard configuration")
        self.capacity,self.shard,self.shard_count,self.gate=capacity,shard,shard_count,gate
        self.db=sqlite3.connect(path,timeout=5,isolation_level=None)
        try:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("CREATE TABLE IF NOT EXISTS telemetry_config (id INTEGER PRIMARY KEY CHECK(id=1), shard INTEGER NOT NULL, shard_count INTEGER NOT NULL)")
            self.db.execute("INSERT OR IGNORE INTO telemetry_config VALUES(1,?,?)",(shard,shard_count))
            if self.db.execute("SELECT shard,shard_count FROM telemetry_config WHERE id=1").fetchone()!=(shard,shard_count):
                raise ValueError("shard configuration mismatch")
            self.db.execute("CREATE TABLE IF NOT EXISTS reports (identity TEXT PRIMARY KEY, stamp INTEGER NOT NULL, envelope BLOB NOT NULL) WITHOUT ROWID")
            self.db.execute("CREATE INDEX IF NOT EXISTS reports_stamp ON reports(stamp)")
            self.db.execute("CREATE TABLE IF NOT EXISTS report_history (identity TEXT NOT NULL, hour INTEGER NOT NULL, stamp INTEGER NOT NULL, envelope BLOB NOT NULL, PRIMARY KEY(identity,hour)) WITHOUT ROWID")
            self.db.execute("CREATE INDEX IF NOT EXISTS report_history_stamp ON report_history(stamp)")
            # Migration is atomic. Count existing rows once, then maintain the
            # counter in the same transaction as inserts/deletes.
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("CREATE TABLE IF NOT EXISTS report_count (id INTEGER PRIMARY KEY CHECK(id=1), count INTEGER NOT NULL CHECK(count>=0))")
            if self.db.execute("SELECT count FROM report_count WHERE id=1").fetchone() is None:
                self.db.execute("INSERT INTO report_count SELECT 1,COUNT(*) FROM reports")
            self.db.execute("CREATE TRIGGER IF NOT EXISTS reports_count_insert AFTER INSERT ON reports BEGIN UPDATE report_count SET count=count+1 WHERE id=1; END")
            self.db.execute("CREATE TRIGGER IF NOT EXISTS reports_count_delete AFTER DELETE ON reports BEGIN UPDATE report_count SET count=count-1 WHERE id=1; END")
            self.db.execute("COMMIT")
        except Exception:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def owns(self, worker):
        return int(worker[:8],16)%self.shard_count==self.shard

    def ingest(self, raw, challenge, nonce, now):
        if not self.gate.accepts(raw,challenge,nonce,now):
            return False
        try:
            envelope=json.loads(raw)
        except (ValueError,RecursionError):
            return False
        if not verify(envelope,now):
            return False
        r=envelope["report"]
        if not self.owns(r["identity"]):
            return False
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("DELETE FROM report_history WHERE (identity,hour) IN (SELECT identity,hour FROM report_history WHERE stamp<=? LIMIT 512)",(now-RETENTION_SECONDS,))
            self.db.execute("DELETE FROM reports WHERE identity IN (SELECT identity FROM reports WHERE stamp<=? ORDER BY stamp LIMIT 256)",(now-RETENTION_SECONDS,))
            old=self.db.execute("SELECT stamp FROM reports WHERE identity=?",(r["identity"],)).fetchone()
            if old and now-old[0]>RETENTION_SECONDS:
                self.db.execute("DELETE FROM reports WHERE identity=?",(r["identity"],))
                old=None
            hour=now//3600
            accepted=not (old and (now-old[0]<MIN_INTERVAL or hour<=old[0]//3600))
            if accepted and old is None:
                accepted=self.db.execute("SELECT count FROM report_count WHERE id=1").fetchone()[0]<self.capacity
            if accepted:
                self.db.execute("INSERT INTO reports VALUES(?,?,?) ON CONFLICT(identity) DO UPDATE SET stamp=excluded.stamp,envelope=excluded.envelope",(r["identity"],r["timestamp"],raw))
                self.db.execute("INSERT OR REPLACE INTO report_history VALUES(?,?,?,?)",(r["identity"],hour,r["timestamp"],raw))
            self.db.execute("COMMIT")
            return accepted
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def page(self, now, after="", limit=128):
        """Bounded, non-atomic live page; consumers must deduplicate across pages."""
        if not isinstance(after,str) or (after and not HEX.fullmatch(after)) or type(limit) is not int or not 1<=limit<=256:
            raise ValueError("invalid cursor or page size")
        rows=self.db.execute("SELECT identity,envelope FROM reports WHERE identity>? AND stamp>=? AND stamp<=? ORDER BY identity LIMIT ?",(after,now-RETENTION_SECONDS,now+300,limit+1)).fetchall()
        return dict(reports=[json.loads(raw) for _,raw in rows[:limit]],
                    next_cursor=rows[limit-1][0] if len(rows)>limit else None)

    def history(self, identity, now):
        if not isinstance(identity,str) or not HEX.fullmatch(identity):
            raise ValueError("invalid identity")
        rows=self.db.execute("SELECT stamp,envelope FROM report_history WHERE identity=? AND stamp>=? ORDER BY hour",(identity,now-RETENTION_SECONDS)).fetchall()
        return [dict(timestamp=stamp,envelope=json.loads(raw)) for stamp,raw in rows[-72:]]

DISCOVERY_DOMAIN=b"MAXSAVE/telemetry-relay/v1\x00"

def relay_descriptor(key, origin, shard, shard_count, now, lifetime=300):
    """Self-signed capability advertisement, not an endorsement of a relay."""
    origin=relay_seeds([origin])[0]
    if type(shard_count) is not int or not 1<=shard_count<=256 or type(shard) is not int or not 0<=shard<shard_count or type(lifetime) is not int or not 1<=lifetime<=600:
        raise ValueError("invalid capabilities")
    value=dict(schema=1,genesis=GENESIS,origin=origin,relay_key=key.public_key().public_bytes_raw().hex(),shard=shard,shard_count=shard_count,issued=now,expires=now+lifetime)
    payload=DISCOVERY_DOMAIN+json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")
    return dict(descriptor=value,signature=key.sign(payload).hex())

def verify_descriptor(envelope, expected_origin, now):
    """Require an already configured origin; do not follow unsolicited addresses."""
    if not isinstance(envelope,dict) or set(envelope)!={"descriptor","signature"}:
        return None
    d,sig=envelope["descriptor"],envelope["signature"]
    if not isinstance(d,dict) or set(d)!={"schema","genesis","origin","relay_key","shard","shard_count","issued","expires"}:
        return None
    if not isinstance(sig,str) or not re.fullmatch(r"[0-9a-f]{128}",sig) or not isinstance(d["relay_key"],str) or not HEX.fullmatch(d["relay_key"]):
        return None
    if type(d["schema"]) is not int or d["schema"]!=1 or d["genesis"]!=GENESIS or d["origin"]!=expected_origin:
        return None
    if any(type(d[k]) is not int for k in ("shard","shard_count","issued","expires")):
        return None
    if not 0<=d["shard"]<d["shard_count"]<=256 or not 1<=d["expires"]-d["issued"]<=600 or not d["issued"]<=now+30 or not now<d["expires"]:
        return None
    try:
        if relay_seeds([expected_origin])[0]!=expected_origin:
            return None
        payload=DISCOVERY_DOMAIN+json.dumps(d,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(d["relay_key"])).verify(bytes.fromhex(sig),payload)
        return d.copy()
    except (ValueError,InvalidSignature):
        return None

def discover_relays(seeds, fetch_descriptor, now):
    """Bounded capability discovery using injected transport for research tests.

    Transport must authenticate HTTPS, bound response size/time, block redirects
    and private destinations before public use. No advertised URL is contacted.
    """
    found=[]
    for origin in relay_seeds(seeds):
        try:
            raw=fetch_descriptor(origin)
            if not isinstance(raw,bytes) or len(raw)>2048:
                continue
            d=verify_descriptor(json.loads(raw),origin,now)
            if d is not None:
                found.append(d)
        except (OSError,ValueError,RecursionError):
            continue
    return found

def select_relays(worker, descriptors, replicas=2):
    """Select compatible independent keys, stable order, no central assignment."""
    if not isinstance(worker,str) or not HEX.fullmatch(worker) or type(replicas) is not int or not 1<=replicas<=8 or len(descriptors)>8:
        raise ValueError("invalid selection")
    compatible=[d for d in descriptors if int(worker[:8],16)%d["shard_count"]==d["shard"]]
    compatible.sort(key=lambda d:(hashlib.sha256((worker+d["relay_key"]).encode("ascii")).digest(),d["origin"]))
    chosen=[]
    keys=set()
    for d in compatible:
        if d["relay_key"] not in keys:
            chosen.append(d["origin"])
            keys.add(d["relay_key"])
        if len(chosen)==replicas:
            break
    return chosen

class DesktopReporter:
    """Nonblocking signed telemetry sidecar; no native miner dependency.

    At most one pending report and one background thread. The injected transport
    must implement bounded timeouts; public_telemetry_runtime supplies pinned HTTPS.
    """
    def __init__(self, key, seeds, transport, clock=time.time, monotonic=time.monotonic,
                 max_attempts=262144, device="Desktop", wallet=None):
        import queue
        import threading
        self.key=key
        self.worker=key.public_key().public_bytes_raw().hex()
        if device not in DEVICES:
            raise ValueError("invalid device label")
        self.device=device
        self.wallet=wallet
        self.seeds=relay_seeds(seeds)
        self.transport=transport
        self.clock,self.monotonic=clock,monotonic
        if type(max_attempts) is not int or not 1<=max_attempts<=262144:
            raise ValueError("invalid desktop work budget")
        self.max_attempts=max_attempts
        self.pending=queue.Queue(maxsize=1)
        self.closed=threading.Event()
        self.schedule_lock=threading.Lock()
        self.busy=False
        self.failures=0
        self.due_mono=self.due_wall=float("-inf")
        self.last_observation=(self.monotonic(),self.clock())
        self.fresh_after=float("-inf")
        self.thread=threading.Thread(target=self._run,daemon=True)
        self.thread.start()

    def offer(self, rate_milli_hs):
        import queue
        if self.closed.is_set() or type(rate_milli_hs) is not int or not 0<=rate_milli_hs<=10**15:
            return False
        now,wall=self.monotonic(),self.clock()
        with self.schedule_lock:
            previous,previous_wall=self.last_observation
            self.last_observation=(now,wall)
            # macOS monotonic time may pause during sleep. A long callback
            # absence or wall/monotonic discontinuity invalidates the old rate.
            if max(now-previous,wall-previous_wall)>600 or abs((wall-previous_wall)-(now-previous))>5:
                self.fresh_after=now+60
            if self.busy or now<self.fresh_after or (now<self.due_mono and wall<self.due_wall):
                return False
            try:
                self.pending.put_nowait((rate_milli_hs,now,wall))
            except queue.Full:
                return False
            self.busy=True
            return True

    def deliver(self, rate_milli_hs):
        now=int(self.clock())
        descriptors=discover_relays(self.seeds,self.transport.descriptor,now)
        # Try all compatible candidates but stop after two successful replicas.
        candidates=select_relays(self.worker,descriptors,replicas=8)
        raw=json.dumps(sign(self.key,rate_milli_hs,now,self.device,self.wallet),sort_keys=True,separators=(",",":")).encode("ascii")
        accepted=[]
        remaining=self.max_attempts
        for origin in candidates:
            if self.closed.is_set() or len(accepted)>=2 or remaining<=0:
                break
            try:
                challenge=self.transport.challenge(origin,raw)
                # Share one conservative work budget across all destinations.
                budget=min(remaining,max(1,self.max_attempts//max(1,len(candidates))))
                remaining-=budget
                nonce=solve_challenge(challenge,budget)
                if nonce is not None and not self.closed.is_set() and 0<=self.clock()-now<=60 and self.transport.submit(origin,raw,challenge,nonce) is True:
                    accepted.append(origin)
            except (OSError,ValueError,TypeError,RecursionError):
                continue
        return accepted

    def _run(self):
        import queue
        while not self.closed.is_set():
            try:
                rate,offered_mono,offered_wall=self.pending.get(timeout=0.2)
            except queue.Empty:
                continue
            accepted=False
            try:
                # Do not transmit a queued sample across a suspended process.
                if (not self.closed.is_set() and 0<=self.monotonic()-offered_mono<=60
                    and 0<=self.clock()-offered_wall<=60):
                    accepted=bool(self.deliver(rate))
            except Exception:
                # Monitoring cannot terminate or block the mining log producer.
                pass
            finally:
                with self.schedule_lock:
                    if accepted:
                        self.failures=0
                        delay=3600
                    else:
                        self.failures=min(3,self.failures+1)
                        delay=(60,300,900)[self.failures-1]
                    self.due_mono=self.monotonic()+delay
                    self.due_wall=self.clock()+delay
                    self.busy=False
                self.pending.task_done()

    def close(self):
        self.closed.set()
        self.thread.join(timeout=1)
