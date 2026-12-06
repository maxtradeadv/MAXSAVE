"""Durable online payment basket. No wallet keys or passwords are persisted."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from maxsave.ledger import _apply_transaction, encode_payload
from maxsave.hashed_address import HRP
from maxsave.versioned_spend import apply_versioned_transaction, transaction_id as txid, validate_owner
from maxsave.signing import decode_hex
from maxsave.wallet import balance_for, FragmentedBalance
from dataclasses import replace
from maxsave.wallet_ui import InsufficientSpendableBalance

def prepare_package(wallet,parent,recipient,atoms,genesis,*,activation_height=None):
    working=replace(parent,state=replace(parent.state,coins=dict(parent.state.coins)))
    package=[]
    pq_sender=wallet.address.startswith(HRP+"1")
    versioned=pq_sender or (isinstance(recipient,str) and recipient.startswith(HRP+"1"))
    sign=wallet.transfer_versioned if versioned else wallet.transfer
    while True:
        try:
            final=sign(working,recipient,atoms,genesis_id=genesis)
        except FragmentedBalance as exc:
            tx=wallet.transfer(working,wallet.address,exc.limit,genesis_id=genesis)
            apply_versioned_transaction(working.state.coins,tx,parent.height+1,genesis,activation_height)
            package.append(tx)
        else:
            if versioned:
                apply_versioned_transaction(working.state.coins,final,parent.height+1,genesis,activation_height)
            package.append(final)
            if len(encode_payload(wallet.address,0,[final]))>65536:
                raise ValueError("Transaksi tunggal melebihi kapasitas blok.")
            return package
        if len(encode_payload(wallet.address,0,[tx]))>65536 or len(package)>=4096:
            raise ValueError("Konsolidasi melebihi batas basket.")

def next_package(parent, transactions, genesis, miner, included=(), *, apply_transaction=_apply_transaction):
    """Return next valid ordered prefix, never skip an unconfirmed dependency."""
    from maxsave.public_mempool import package_bytes
    remaining=[tx for tx in transactions if txid(tx,genesis) not in included]
    coins=dict(parent.state.coins) if parent.state else {}
    selected=[]
    for tx in remaining:
        trial=dict(coins)
        try:
            apply_transaction(trial,tx,parent.height+1,genesis)
            package_bytes(selected+[tx])
            if len(encode_payload(miner,0,selected+[tx]))>65536:break
        except (ValueError,TypeError,IndexError,OverflowError):break
        coins=trial
        selected.append(tx)
    return selected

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

@contextmanager
def connection(path):
    db=sqlite3.connect(str(path),timeout=5)
    try:
        with db:yield db
    finally:
        db.close()

class Basket:
    def __init__(self,path):
        self.path=path
        self._receipt_chain=None
        self._receipt_tip=None
        self._receipt_genesis=None
        self._included={}
        with connection(path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS payments (id TEXT PRIMARY KEY, address TEXT NOT NULL, job TEXT NOT NULL, tx TEXT NOT NULL)")
    def rows(self,address):
        with connection(self.path) as db:
            return [(json.loads(j),json.loads(t)) for j,t in db.execute("SELECT job,tx FROM payments WHERE address=? ORDER BY rowid",(address,))]
    def submit(self,wallet,parent,recipient,atoms,request_id,genesis,*,activation_height=None):
        versioned=isinstance(recipient,str) and recipient.startswith(HRP+"1")
        if versioned:
            validate_owner(recipient)
        else:
            decode_hex(recipient,32)
        if type(atoms) is not int or atoms<=0:raise ValueError("Jumlah tidak valid")
        if not isinstance(request_id,str) or not 1<=len(request_id)<=128:raise ValueError("ID permintaan tidak valid")
        with connection(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            previous=db.execute("SELECT address,job FROM payments WHERE id=?",(request_id,)).fetchone()
            if previous:
                job=json.loads(previous[1])
                if previous[0]!=wallet.address or job["recipient"]!=recipient or job["atoms"]!=str(atoms):raise ValueError("ID transfer sudah digunakan")
                return job
            pq_sender=wallet.address.startswith(HRP+"1")
            if (versioned or pq_sender) and (activation_height is None or parent.height+1<activation_height):
                raise ValueError("Alamat versi 2 belum aktif pada rantai yang terverifikasi.")
            for (j,) in db.execute("SELECT job FROM payments WHERE address=?",(wallet.address,)):
                if json.loads(j)["state"]=="queued":raise ValueError("Masih ada transfer dalam basket")
            available=balance_for(wallet.address,parent,validate_address=validate_owner if pq_sender else None).spendable_next_block
            if atoms>available:raise InsufficientSpendableBalance(available,atoms)
            tx=prepare_package(wallet,parent,recipient,atoms,genesis,activation_height=activation_height)
            job=dict(request_id=request_id,recipient=recipient,atoms=str(atoms),state="queued",stage="miner",submitted_at=datetime.now(timezone.utc).isoformat(),txid=txid(tx[-1],genesis))
            db.execute("INSERT INTO payments VALUES (?,?,?,?)",(request_id,wallet.address,json.dumps(job),json.dumps(tx)))
            return job
    def update(self,job):
        with connection(self.path) as db:
            db.execute("UPDATE payments SET job=? WHERE id=?",(json.dumps(job),job["request_id"]))
    def reconcile(self,address,chain,journal,genesis,*,persist=True):
        from maxsave.ledger import _payload
        # Older chain adapters expose only active_path and entries. Keep full rebuild there.
        indexed=hasattr(chain,"_header_entry") and hasattr(chain,"anchor_id")
        metadata=chain._header_entry if indexed else chain.entries.__getitem__
        previous=self._receipt_tip if indexed and self._receipt_chain is chain and self._receipt_genesis==genesis else None
        suffix=[]
        current=chain.tip
        # On an unchanged tip no payload reads. On append walk only new blocks.
        # Reorg or a reopened journal always rebuilds from independently verified history.
        while previous is not None and current!=previous and current!=chain.anchor_id:
            suffix.append(current)
            current=chain._header_entry(current).parent
        extend=previous is not None and current==previous
        included=self._included if extend else {}
        blocks=reversed(suffix) if extend else chain.active_path()
        additions={}
        for bid in blocks:
            raw=journal.db.execute("SELECT payload FROM lab_blocks WHERE block_id=?",(bid,)).fetchone()[0]
            for tx in _payload(raw)[2]:
                additions[txid(tx,genesis)]=(metadata(bid).height,bid.hex())
        included.update(additions)
        self._receipt_chain,self._receipt_tip,self._receipt_genesis,self._included=chain,chain.tip,genesis,included
        tip=chain.entries[chain.tip]
        apply_transaction=getattr(chain,"validate_mempool_transaction",_apply_transaction)
        jobs=[]
        # Revalidate pending payments in durable submission order against a shared view.
        # A reorg can revive multiple payments spending the same input.
        available_coins=dict(tip.state.coins) if tip.state else {}
        for job,tx in self.rows(address):
            if job["txid"] in included:
                height,block=included[job["txid"]]
                job.update(state="succeeded",height=height,block=block,previously_confirmed=True)
                job.pop("error",None)
            elif job["state"] in ("succeeded","reorged","queued"):
                was_confirmed=job["state"] in ("succeeded","reorged") or job.get("previously_confirmed") is True
                job.pop("height",None)
                job.pop("block",None)
                coins=dict(available_coins)
                try:
                    for item in tx:
                        if txid(item,genesis) not in included:apply_transaction(coins,item,tip.height+1,genesis)
                except ValueError:
                    job.update(state="reorged" if was_confirmed else "failed",error="Input tidak lagi tersedia pada rantai aktif")
                else:
                    available_coins=coins
                    job.update(state="queued",stage="miner",confirmed_steps=sum(txid(item,genesis) in included for item in tx),total_steps=len(tx))
                    job.pop("error",None)
            if persist:self.update(job)
            jobs.append((job,next_package(tip,tx,genesis,address,included,apply_transaction=apply_transaction) if job["state"]=="queued" else tx))
        return jobs

    def mining_packages(self,parent,chain,journal,genesis,miner):
        # Read-only projection from the miner's independently verified branch.
        with connection(self.path) as db:
            addresses=list(dict.fromkeys(a for a,j in db.execute("SELECT address,job FROM payments ORDER BY rowid") if json.loads(j)["state"]=="queued"))
        out=[]
        for address in addresses:
            for job,package in self.reconcile(address,chain,journal,genesis,persist=False):
                if job["state"]=="queued" and package:out.append(package)
        return out

    def pending(self):
        with connection(self.path) as db:
            return [json.loads(t) for j,t in db.execute("SELECT job,tx FROM payments ORDER BY rowid") if json.loads(j)["state"]=="queued"]

def select_packages(parent,packages,genesis,miner):
    coins=dict(parent.state.coins) if parent.state else {}
    selected=[]
    for package in packages:
        trial=dict(coins)
        try:
            for tx in package:_apply_transaction(trial,tx,parent.height+1,genesis)
            if len(encode_payload(miner,0,selected+package))>65536:continue
        except (ValueError,TypeError,IndexError,OverflowError):continue
        coins=trial
        selected.extend(package)
    return selected
