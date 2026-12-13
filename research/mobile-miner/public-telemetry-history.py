"""Research-only hourly hashrate retention, separate from durable block attribution."""
import importlib.util
import json
import sqlite3
from pathlib import Path

spec=importlib.util.spec_from_file_location("public_telemetry",Path(__file__).with_name("public-telemetry.py"))
p=importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

HOUR=3600
RETENTION=168*HOUR
CLAIM_DOMAIN=b"MAXSAVE/device-block-claim/v1\x00"

def sign_block_claim(key,block_id,address):
    if not all(isinstance(v,str) and p.HEX.fullmatch(v) for v in (block_id,address)):
        raise ValueError("full block id and public wallet address required")
    r=dict(schema=1,genesis=p.GENESIS,identity=key.public_key().public_bytes_raw().hex(),block_id=block_id,address=address)
    return dict(report=r,signature=key.sign(CLAIM_DOMAIN+json.dumps(r,sort_keys=True,separators=(",",":")).encode("ascii")).hex())

def verify_block_claim(envelope):
    if not isinstance(envelope,dict) or set(envelope)!={"report","signature"}:
        return False
    r,sig=envelope["report"],envelope["signature"]
    if not isinstance(r,dict) or set(r)!={"schema","genesis","identity","block_id","address"} or type(r["schema"]) is not int or r["schema"]!=1 or r["genesis"]!=p.GENESIS:
        return False
    if not all(isinstance(r[k],str) and p.HEX.fullmatch(r[k]) for k in ("identity","block_id","address")) or not isinstance(sig,str) or not p.re.fullmatch(r"[0-9a-f]{128}",sig):
        return False
    try:
        p.Ed25519PublicKey.from_public_bytes(bytes.fromhex(r["identity"])).verify(bytes.fromhex(sig),CLAIM_DOMAIN+json.dumps(r,sort_keys=True,separators=(",",":")).encode("ascii"))
        return True
    except (ValueError,p.InvalidSignature):
        return False

class HourlyHistory:
    """Local research storage. At most 168 UTC hour buckets per reporting identity.
    Claims are independent, not proof of hardware or ownership of a wallet.
    """
    def __init__(self,path,capacity=100000):
        if type(capacity) is not int or not 1<=capacity<=1000000:
            raise ValueError("invalid capacity")
        self.capacity=capacity
        self.db=sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS hourly(identity TEXT,hour INTEGER,stamp INTEGER,envelope BLOB,PRIMARY KEY(identity,hour)) WITHOUT ROWID")
        self.db.execute("CREATE INDEX IF NOT EXISTS hourly_expiry ON hourly(hour)")
        self.db.execute("CREATE TABLE IF NOT EXISTS claims(block_id TEXT,identity TEXT,envelope BLOB,PRIMARY KEY(block_id,identity)) WITHOUT ROWID")
        self.db.commit()
    def close(self):
        self.db.close()
    def prune(self,now):
        # Keep current hour and previous 167 UTC buckets. No block claims deleted.
        cutoff=now//HOUR-167
        with self.db:
            self.db.execute("DELETE FROM hourly WHERE hour<?",(cutoff,))
    def ingest_rate(self,envelope,now):
        if not p.verify(envelope,now):
            return False
        r=envelope["report"]
        hour=r["timestamp"]//HOUR
        # Do not accept future-hour samples even within signature clock skew.
        if hour>now//HOUR:
            return False
        raw=json.dumps(envelope,separators=(",",":")).encode("ascii")
        self.prune(now)
        with self.db:
            old=self.db.execute("SELECT stamp FROM hourly WHERE identity=? AND hour=?",(r["identity"],hour)).fetchone()
            if old is not None:
                return False # one immutable sample per hour
            if self.db.execute("SELECT COUNT(*) FROM hourly WHERE identity=?",(r["identity"],)).fetchone()[0]>=168:
                return False
            if self.db.execute("SELECT COUNT(*) FROM hourly").fetchone()[0]>=self.capacity:
                return False
            self.db.execute("INSERT INTO hourly VALUES(?,?,?,?)",(r["identity"],hour,r["timestamp"],raw))
        return True
    def samples(self,identity,now):
        if not isinstance(identity,str) or not p.HEX.fullmatch(identity):
            raise ValueError("invalid identity")
        self.prune(now)
        return [json.loads(raw) for (raw,) in self.db.execute("SELECT envelope FROM hourly WHERE identity=? AND hour BETWEEN ? AND ? ORDER BY hour",(identity,now//HOUR-167,now//HOUR))]
    def ingest_claim(self,envelope):
        # Local research only; public admission and bounded disk quotas needed.
        if not verify_block_claim(envelope):
            return False
        r=envelope["report"]
        with self.db:
            if self.db.execute("SELECT COUNT(*) FROM claims").fetchone()[0]>=self.capacity:
                return False
            return self.db.execute("INSERT OR IGNORE INTO claims VALUES(?,?,?)",(r["block_id"],r["identity"],json.dumps(envelope,separators=(",",":")).encode("ascii"))).rowcount==1
    def claims_for(self,block_id):
        if not isinstance(block_id,str) or not p.HEX.fullmatch(block_id):
            raise ValueError("invalid block id")
        return [json.loads(raw) for (raw,) in self.db.execute("SELECT envelope FROM claims WHERE block_id=? ORDER BY identity",(block_id,))]
