"""Durable online payment basket. No wallet keys or passwords are persisted."""
import json
import sqlite3
from datetime import datetime, timezone
from hashlib import sha256
from maxsave.ledger import _apply_transaction, encode_payload, spend_message
from maxsave.signing import decode_hex
from maxsave.wallet import balance_for

def txid(tx, genesis):
    return sha256(sha256(spend_message(tx[0],tx[1],genesis)).digest()).hexdigest()

def select_transactions(parent, candidates, genesis, miner):
    coins=dict(parent.state.coins) if parent.state else {}
    selected=[]
    for tx in candidates:
        trial=dict(coins)
        try:
            _apply_transaction(trial,tx,parent.height+1,genesis)
            if len(encode_payload(miner,0,selected+[tx]))>65536:continue
        except (ValueError,TypeError,IndexError,OverflowError):continue
        coins=trial
        selected.append(tx)
    return selected

class Basket:
    def __init__(self,path):
        self.path=path
        with sqlite3.connect(str(path),timeout=5) as db:
            db.execute("CREATE TABLE IF NOT EXISTS payments (id TEXT PRIMARY KEY, address TEXT NOT NULL, job TEXT NOT NULL, tx TEXT NOT NULL)")
    def rows(self,address):
        with sqlite3.connect(str(self.path),timeout=5) as db:
            return [(json.loads(j),json.loads(t)) for j,t in db.execute("SELECT job,tx FROM payments WHERE address=? ORDER BY rowid",(address,))]
    def submit(self,wallet,parent,recipient,atoms,request_id,genesis):
        decode_hex(recipient,32)
        if type(atoms) is not int or atoms<=0:raise ValueError("Jumlah tidak valid")
        if not isinstance(request_id,str) or not 1<=len(request_id)<=128:raise ValueError("ID permintaan tidak valid")
        with sqlite3.connect(str(self.path),timeout=5) as db:
            db.execute("BEGIN IMMEDIATE")
            previous=db.execute("SELECT address,job FROM payments WHERE id=?",(request_id,)).fetchone()
            if previous:
                job=json.loads(previous[1])
                if previous[0]!=wallet.address or job["recipient"]!=recipient or job["atoms"]!=str(atoms):raise ValueError("ID transfer sudah digunakan")
                return job
            for (j,) in db.execute("SELECT job FROM payments WHERE address=?",(wallet.address,)):
                if json.loads(j)["state"]=="queued":raise ValueError("Masih ada transfer dalam basket")
            if atoms>balance_for(wallet.address,parent).spendable_next_block:raise ValueError("Saldo berubah; periksa nominal dan konfirmasi ulang")
            tx=wallet.transfer(parent,recipient,atoms,genesis_id=genesis)
            job=dict(request_id=request_id,recipient=recipient,atoms=str(atoms),state="queued",stage="miner",submitted_at=datetime.now(timezone.utc).isoformat(),txid=txid(tx,genesis))
            db.execute("INSERT INTO payments VALUES (?,?,?,?)",(request_id,wallet.address,json.dumps(job),json.dumps(tx)))
            return job
    def update(self,job):
        with sqlite3.connect(str(self.path),timeout=5) as db:
            db.execute("UPDATE payments SET job=? WHERE id=?",(json.dumps(job),job["request_id"]))
    def reconcile(self,address,chain,journal,genesis):
        from maxsave.ledger import _payload
        included={}
        active=set(chain.active_path())
        for bid,raw in journal.db.execute("SELECT block_id,payload FROM lab_blocks"):
            if bid not in active:continue
            for tx in _payload(raw)[2]:
                included[txid(tx,genesis)]=chain.entries[bid].height
        tip=chain.entries[chain.tip]
        jobs=[]
        for job,tx in self.rows(address):
            if job["txid"] in included:
                job.update(state="succeeded",height=included[job["txid"]])
            elif job["state"]=="succeeded":
                job.update(state="reorged",error="Transfer keluar dari rantai aktif; periksa kembali")
            elif job["state"]=="queued":
                coins=dict(tip.state.coins) if tip.state else {}
                try:_apply_transaction(coins,tx,tip.height+1,genesis)
                except ValueError:
                    job.update(state="failed",error="Input tidak lagi tersedia pada rantai aktif")
            self.update(job)
            jobs.append((job,tx))
        return jobs
