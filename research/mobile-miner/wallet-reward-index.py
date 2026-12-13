"""Read-only monitor index from an already validated local node's active tip.

No RandomX, transaction validation, wallet secrets, or writes to the mining journal.
This is node-reported analytics, not an independently validated chain.
"""
import argparse
import hashlib
import importlib.util
import json
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/"engine-v2"))
from pow_header_candidate import ResearchHeader
from pow_chain_candidate import ConsensusChain, ONLINE_ANCHOR
from maxsave.annual_emission import CAP
from maxsave.ledger import _payload

GENESIS=ONLINE_ANCHOR.hex()
GENESIS_TIME=1795564800
MAX_WALK=100000
spec=importlib.util.spec_from_file_location("monitor_claims",Path(__file__).with_name("public-telemetry-history.py"))
claims=importlib.util.module_from_spec(spec)
spec.loader.exec_module(claims)

class RewardContext:
    # Reuse the actual consensus reward calculation, without constructing a
    # consensus chain, importing a proof backend, or validating transactions.
    anchor_id=ONLINE_ANCHOR
    calendar_active=ConsensusChain.calendar_active
    settled_reward=ConsensusChain.settled_reward
    emission_elapsed=ConsensusChain.emission_elapsed
    def __init__(self,rows):
        self.entries={bytes.fromhex(r[0]):SimpleNamespace(block_id=bytes.fromhex(r[0]),parent=bytes.fromhex(r[1]),
            height=r[2],timestamp=r[3],state=SimpleNamespace(issued=r[5])) for r in rows}
        self.entries[ONLINE_ANCHOR]=SimpleNamespace(block_id=ONLINE_ANCHOR,parent=b"",height=0,timestamp=GENESIS_TIME,state=None)

class WalletRewardIndex:
    def __init__(self,path):
        self.db=sqlite3.connect(path,timeout=2)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS active(height INTEGER PRIMARY KEY,id TEXT UNIQUE NOT NULL,
          parent TEXT NOT NULL,stamp INTEGER NOT NULL,miner TEXT NOT NULL,issued INTEGER NOT NULL,reward INTEGER);
        CREATE INDEX IF NOT EXISTS active_miner ON active(miner,height);
        CREATE TABLE IF NOT EXISTS claims(block_id TEXT NOT NULL,identity TEXT NOT NULL,address TEXT NOT NULL,
          envelope BLOB NOT NULL,PRIMARY KEY(block_id,identity)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS claims_address ON claims(address,block_id);
        CREATE TABLE IF NOT EXISTS monitor_meta(id INTEGER PRIMARY KEY CHECK(id=1),tip TEXT NOT NULL,
          height INTEGER NOT NULL,issued INTEGER NOT NULL,observed INTEGER NOT NULL);
        """)
    def close(self):
        self.db.close()
    def sync(self,journal,status,*,now=None,max_walk=MAX_WALK):
        if (status.get("genesis")!=GENESIS or status.get("emission_version")!=4
            or status.get("database_ok") is not True or status.get("ledger_authority") is not False):
            raise ValueError("invalid local node status")
        tip,height,issued=status.get("local_tip"),status.get("local_height"),status.get("local_issued_atoms")
        if (not isinstance(tip,str) or not claims.p.HEX.fullmatch(tip) or type(height) is not int or height<0
            or not isinstance(issued,str) or not issued.isascii() or not issued.isdecimal() or len(issued)>16 or int(issued)>CAP
            or type(max_walk) is not int or not 1<=max_walk<=MAX_WALK):
            raise ValueError("invalid node snapshot")
        issued=int(issued)
        observed=int(time.time()) if now is None else now
        # Only read a consistent snapshot of the raw, already accepted journal.
        source=sqlite3.connect(Path(journal).resolve().as_uri()+"?mode=ro",uri=True,timeout=2)
        try:
            source.execute("PRAGMA query_only=ON")
            source.execute("BEGIN")
            config=source.execute("SELECT config FROM lab_identity WHERE id=1").fetchone()
            if not config or not config[0].startswith("maxsave-v2:"+GENESIS+":"):
                raise ValueError("wrong journal")
            with self.db:
                self.db.execute("CREATE TEMP TABLE IF NOT EXISTS staging(height INTEGER PRIMARY KEY,id TEXT,parent TEXT,stamp INTEGER,miner TEXT)")
                self.db.execute("DELETE FROM staging")
                current=tip;level=height;walked=0
                while level:
                    existing=self.db.execute("SELECT id FROM active WHERE height=?",(level,)).fetchone()
                    if existing and existing[0]==current:break
                    if walked>=max_walk:raise ValueError("monitor backfill budget exceeded")
                    row=source.execute("SELECT raw,payload FROM lab_blocks WHERE block_id=?",(bytes.fromhex(current),)).fetchone()
                    if row is None:raise ValueError("node tip absent from journal")
                    raw,payload=row
                    header=ResearchHeader.decode(raw)
                    if header.block_id.hex()!=current or len(payload)>65536 or hashlib.sha256(payload).digest()!=header.payload_hash:
                        raise ValueError("journal commitment mismatch")
                    miner,tier,_=_payload(payload)
                    if tier!=0 or header.timestamp>2**63-1:raise ValueError("invalid monitor frame")
                    self.db.execute("INSERT INTO staging VALUES(?,?,?,?,?)",(level,current,header.parent.hex(),header.timestamp,miner))
                    current=header.parent.hex();level-=1;walked+=1
                if not level and current!=GENESIS:raise ValueError("wrong genesis ancestry")
                # Roll back orphaned rows and the common ancestor's settlement.
                self.db.execute("DELETE FROM active WHERE height>?",(level,))
                self.db.execute("UPDATE active SET reward=NULL WHERE height=?",(level,))
                previous=self.db.execute("SELECT id,parent,height,stamp,miner,issued FROM active WHERE height=?",(level,)).fetchone() if level else None
                total=previous[5] if previous else 0
                for block_height,block_id,parent,stamp,miner in self.db.execute("SELECT height,id,parent,stamp,miner FROM staging ORDER BY height"):
                    if previous:
                        if parent!=previous[0] or stamp<=previous[3]:raise ValueError("invalid active ancestry")
                        # Consensus emission_elapsed samples 11 timestamps but
                        # resolves the next parent after its final iteration.
                        # Include that extra ancestor without changing consensus.
                        rows=self.db.execute("SELECT id,parent,height,stamp,miner,issued FROM active ORDER BY height DESC LIMIT 12").fetchall()
                        context=RewardContext(rows)
                        _,_,reward=context.settled_reward(context.entries[bytes.fromhex(previous[0])],bytes.fromhex(block_id))
                        self.db.execute("UPDATE active SET reward=? WHERE height=?",(reward,previous[2]))
                        total+=reward
                    elif parent!=GENESIS or stamp<=GENESIS_TIME:
                        raise ValueError("invalid first block")
                    self.db.execute("INSERT INTO active VALUES(?,?,?,?,?,?,NULL)",(block_height,block_id,parent,stamp,miner,total))
                    previous=(block_id,parent,block_height,stamp,miner,total)
                if total!=issued or (previous[0] if previous else GENESIS)!=tip or (previous[2] if previous else 0)!=height:
                    raise ValueError("monitor issued atoms do not match validated node")
                self.db.execute("INSERT OR REPLACE INTO monitor_meta VALUES(1,?,?,?,?)",(tip,height,total,observed))
                self.db.execute("DELETE FROM staging")
            return walked
        finally:
            source.close()
    def import_claim(self,envelope):
        if not claims.verify_block_claim(envelope):return False
        r=envelope["report"]
        # Only accept a claim for a currently observed active block and its
        # actual payout address. Claim signatures are not hardware attestation.
        with self.db:
            row=self.db.execute("SELECT miner FROM active WHERE id=?",(r["block_id"],)).fetchone()
            if row is None or row[0]!=r["address"]:return False
            # Bound competing claims per block. Conflicts are shown as unknown.
            count=self.db.execute("SELECT COUNT(*) FROM claims WHERE block_id=?",(r["block_id"],)).fetchone()[0]
            if count>=8:return False
            return self.db.execute("INSERT OR IGNORE INTO claims VALUES(?,?,?,?)",
                (r["block_id"],r["identity"],r["address"],json.dumps(envelope,separators=(",",":")).encode("ascii"))).rowcount==1
    def wallet(self,address):
        if not isinstance(address,str) or not claims.p.HEX.fullmatch(address):raise ValueError("invalid wallet")
        meta=self.db.execute("SELECT tip,height,issued,observed FROM monitor_meta WHERE id=1").fetchone()
        if not meta:raise ValueError("node snapshot unavailable")
        # One result per active block; conflicting claims never duplicate reward.
        rows=self.db.execute("""
          SELECT CASE WHEN COUNT(c.identity)=1 THEN MIN(c.identity) ELSE 'unknown' END AS device,
             a.reward FROM active a LEFT JOIN claims c ON c.block_id=a.id AND c.address=a.miner
          WHERE a.miner=? GROUP BY a.id,a.reward
        """,(address,))
        groups={}
        for identity,reward in rows:
            group=groups.setdefault(identity,{"identity":identity,"blocks":0,"reward_atoms":0,"pending":0})
            group["blocks"]+=1
            if reward is None:group["pending"]+=1
            else:group["reward_atoms"]+=reward
        result=list(groups.values())
        total=sum(g["reward_atoms"] for g in result)
        for g in result:g["reward_atoms"]=str(g["reward_atoms"])
        result.sort(key=lambda g:(-g["blocks"],g["identity"]))
        return {"schema":1,"genesis":GENESIS,"tip":meta[0],"height":meta[1],"observed_at":meta[3],
            "address":address,"blocks":sum(g["blocks"] for g in result),"reward_atoms":str(total),
            "pending":sum(g["pending"] for g in result),"devices":result,
            "source":"node-reported","ledger_authority":False,"device_verified":False}

def local_status(port):
    if not 1024<=port<=65535:raise ValueError("invalid local node port")
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open("http://127.0.0.1:"+str(port)+"/api/v2/status",timeout=3) as response:
        raw=response.read(8193)
    if len(raw)>8192:raise ValueError("node status too large")
    return json.loads(raw)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal",type=Path,required=True)
    parser.add_argument("--index",type=Path,required=True)
    parser.add_argument("--node-port",type=int,default=18444)
    parser.add_argument("--wallet",required=True)
    parser.add_argument("--claims",type=Path)
    args=parser.parse_args()
    if args.index.resolve()==args.journal.resolve():parser.error("monitor database must be separate from mining journal")
    index=WalletRewardIndex(args.index)
    try:
        index.sync(args.journal,local_status(args.node_port))
        if args.claims:
            if args.claims.stat().st_size>2*1024*1024:raise ValueError("claim bundle too large")
            bundle=json.loads(args.claims.read_bytes())
            if bundle.get("schema")!=1 or bundle.get("genesis")!=GENESIS or bundle.get("address")!=args.wallet or not isinstance(bundle.get("claims"),list) or len(bundle["claims"])>2048:
                raise ValueError("invalid claim bundle")
            for envelope in bundle["claims"]:
                if envelope.get("report",{}).get("address")==args.wallet:index.import_claim(envelope)
        print(json.dumps(index.wallet(args.wallet),separators=(",",":")))
    finally:index.close()

if __name__=="__main__":main()
