"""MAXSAVE Online: public HTTPS mining with native RandomX verification."""
import argparse,base64,json,time,urllib.request,urllib.error,sys,os
from datetime import datetime
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pow_header_candidate import ResearchHeader
from pow_journal import ResearchJournal
from randomx_native_session import NativeSession
from mining_scheduler import MiningScheduler
from maxsave.ledger import encode_payload
from maxsave.local import wallet_writer, MINER_LOGO, MINER_INTRO, _format_msv
from maxsave.wallet import balance_for
from maxsave.annual_emission import reward, CAP
from maxsave.signing import decode_hex

GENESIS=sha256(b"MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s").digest()
GENESIS_TIME=1795564800
INITIAL_TARGET=(1<<242)-1
POW_LIMIT=(1<<248)-1
URL="https://coin.maxsave.workers.dev/api/v2/"

def api(path,body=None):
    data=None if body is None else json.dumps(body,separators=(",",":")).encode()
    req=urllib.request.Request(URL+path,data=data,headers={"User-Agent":"MAXSAVE-Node/2.0","Accept":"application/json","Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=15) as res:
        return json.loads(res.read(800000))

class Verifier:
    def __init__(self,exe):self.exe=exe;self.session=None
    def __call__(self,key,raw):
        if self.session is None or self.session.key!=key:
            self.close();self.session=NativeSession(self.exe,key)
        return self.session(key,raw)
    def close(self):
        if self.session is not None:self.session.close();self.session=None
    def __enter__(self):return self
    def __exit__(self,*args):self.close()

def sync(db,cursor):
    while True:
        rows=api("blocks?after="+str(cursor))["blocks"]
        if not rows:return cursor
        for row in rows:
            raw=base64.b64decode(row["data"],validate=True)
            try:
                db.accept(raw[:120],raw[120:],local_time=int(time.time()))
            except ValueError:
                print("Rejected cloud candidate",row["id"],flush=True)
            cursor=row["seq"]

def publish(raw,payload):
    result=api("blocks",{"type":"block","genesis":GENESIS.hex(),"data":base64.b64encode(raw+payload).decode()})
    if result.get("cached") is not True or result.get("id")!=ResearchHeader.decode(raw).block_id.hex():
        raise RuntimeError("cloud did not acknowledge block")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native",required=True)
    p.add_argument("--address",required=True)
    p.add_argument("--data-dir",type=Path,default=Path.home()/".maxsave-online")
    p.add_argument("--threads",type=int,choices=range(1,5),default=2)
    p.add_argument("--light",action="store_true")
    a=p.parse_args()
    decode_hex(a.address,32)
    status=api("status")
    if status.get("genesis")!=GENESIS.hex() or not status.get("database_ok") or status.get("token_required") is not False:
        raise SystemExit("MAXSAVE Online cloud unavailable or wrong network")
    a.data_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
    color=sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.getenv("TERM")!="dumb" and (os.name!="nt" or "WT_SESSION" in os.environ)
    def paint(value,code):
        return "\033["+code+"m"+value+"\033[0m" if color else value
    print(paint(MINER_LOGO.strip("\n"),"1;33"))
    print(MINER_INTRO)
    print("Miner CPU · MAXSAVE Online · "+a.address+" · Ctrl+C untuk berhenti")
    print("Tanggal dan jam     | Status    |   Tinggi | Hash blok    |      Nonce | Tier          Reward (MSV) | Saldo tersedia",flush=True)
    with wallet_writer(a.data_dir),Verifier(a.native) as verify:
        with ResearchJournal(a.data_dir/"v2.sqlite3",GENESIS,GENESIS_TIME,INITIAL_TARGET,verify,pow_limit=POW_LIMIT) as db:
            cursor=sync(db,0)
            # Re-publish durable active history on restart; idempotent cloud inserts.
            for block_id in db.chain.active_path():
                raw,payload=db.db.execute("SELECT raw,payload FROM lab_blocks WHERE block_id=?",(block_id,)).fetchone()
                publish(raw,payload)
            with MiningScheduler(a.native,fast=not a.light,secure_jit=not a.light,threads=a.threads) as miner:
                while True:
                    cursor=sync(db,cursor)
                    parent=db.chain.entries[db.chain.tip]
                    now=int(time.time())
                    if now<=parent.timestamp:time.sleep(1);continue
                    target,key=db.chain.context(parent.block_id)
                    payload=encode_payload(a.address,0,[])
                    header=ResearchHeader(parent.block_id,sha256(payload).digest(),target,now,0)
                    miner.set_job(header,key)
                    while True:
                        result=miner.run_slice(256)
                        if result.header is not None:
                            raw=result.header.encode()
                            e=db.accept(raw,payload,local_time=int(time.time()))
                            publish(raw,payload)
                            coin=e.state.coins.get(e.block_id.hex()+":reward")
                            tier,paid="-",0
                            if parent.state is not None:
                                bucket=(int.from_bytes(sha256(b"MSV-V2-REWARD\\x00"+e.block_id).digest(),"big")*100)>>256
                                tier,_,paid=reward(CAP,parent.height,bucket,parent.state.issued)
                            # Reward settles the previous miner; report only this wallet's payout.
                            own=coin.atoms if coin is not None and coin.owner==a.address else 0
                            colors={"Empty":"90","Dust":"90","Small":"34","Large":"33","Unique Nugget":"1;35","-":"90"}
                            label=paint(f"{tier:<13} {_format_msv(paid):>12}",colors[tier])
                            balance=balance_for(a.address,e).spendable_next_block
                            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                            found=paint("DITEMUKAN","32")
                            other=" (reward miner lain)" if paid and not own else ""
                            print(f"{timestamp} | {found} | {e.height:>7} | {e.block_id.hex()[:12]} | {result.header.nonce:>10} | {label} | {_format_msv(balance)} MSV{other}",flush=True)
                            break
                        if result.next_nonce>=1<<64:raise RuntimeError("nonce exhausted")
                        old=db.chain.tip
                        cursor=sync(db,cursor)
                        if db.chain.tip!=old:break
if __name__=="__main__":
    try:main()
    except KeyboardInterrupt:print("\nMAXSAVE dihentikan.",flush=True)
