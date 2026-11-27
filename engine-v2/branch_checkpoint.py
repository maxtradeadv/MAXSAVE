"""Experimental authenticated branch index restore, local trust only.

The caller must supply an independently authenticated validator fingerprint and
a local secret. The raw journal remains authoritative for fallback replay.
"""
import hashlib
import hmac
import sqlite3
from chainstate_snapshot import encode_snapshot,decode_snapshot
from disk_entries import DiskEntries
from dataclasses import replace

TABLES=(
    ("verified_entries","id,parent,height,stamp,target,work,issued,miner","id"),
    ("verified_delta","id,coin,owner,atoms,unlock","id,coin"),
    ("verified_jump","id,level,ancestor","id,level"),
)
DOMAIN=b"MSV-branch-checkpoint-v1\x00"

def feed(digest,value):
    if value is None:raw=b"N"
    elif type(value) is bytes:raw=b"B"+value
    elif type(value) is int:raw=b"I"+str(value).encode("ascii")
    elif type(value) is str:raw=b"S"+value.encode("utf8")
    else:raise ValueError("invalid checkpoint value")
    digest.update(len(raw).to_bytes(8,"big"))
    digest.update(raw)

class BranchCheckpoint:
    def __init__(self,db,secret,rules):
        if type(secret) is not bytes or len(secret)!=32 or type(rules) is not bytes or len(rules)!=32:
            raise ValueError("invalid checkpoint context")
        self.db=db
        self.secret=secret
        self.rules=rules
        for table,columns,order in TABLES:
            db.execute("CREATE TABLE IF NOT EXISTS saved_"+table+" AS SELECT "+columns+" FROM temp."+table+" WHERE 0")
        db.execute("CREATE TABLE IF NOT EXISTS branch_checkpoint (id INTEGER PRIMARY KEY CHECK(id=1), seq INTEGER, count INTEGER, tip BLOB, raw BLOB, mac BLOB, tag BLOB)")

    def digest(self,seq,count,tip,raw,mac):
        h=hmac.new(self.secret,DOMAIN+self.rules,hashlib.sha256)
        for value in (seq,count,tip,raw,mac):feed(h,value)
        feed(h,self.db.execute("SELECT config FROM lab_identity WHERE id=1").fetchone()[0])
        n=0
        for row in self.db.execute("SELECT seq,block_id,raw,payload FROM lab_blocks WHERE seq<=? ORDER BY seq",(seq,)):
            for value in row:feed(h,value)
            n+=1
        if n!=count-1:raise ValueError("checkpoint journal count mismatch")
        for table,columns,order in TABLES:
            feed(h,table)
            for row in self.db.execute("SELECT "+columns+" FROM saved_"+table+" ORDER BY "+order):
                feed(h,"row")
                for value in row:feed(h,value)
            feed(h,"end")
        return h.digest()

    def save(self,chain):
        if not isinstance(chain.entries,DiskEntries) or chain.tip==chain.anchor_id:return
        seq=self.db.execute("SELECT COALESCE(MAX(seq),0) FROM lab_blocks").fetchone()[0]
        count=len(chain.entries)
        entry=chain.entries[chain.tip]
        raw,mac=encode_snapshot(entry,chain.anchor_id,self.rules,self.secret)
        with self.db:
            for table,columns,_ in TABLES:
                self.db.execute("DELETE FROM saved_"+table)
                self.db.execute("INSERT INTO saved_"+table+" SELECT "+columns+" FROM temp."+table)
            tag=self.digest(seq,count,chain.tip,raw,mac)
            self.db.execute("INSERT OR REPLACE INTO branch_checkpoint VALUES (1,?,?,?,?,?,?)",(seq,count,chain.tip,raw,mac,tag))

    def restore(self,chain):
        store=chain.entries
        if not isinstance(store,DiskEntries) or len(store)!=1:return 0
        try:
            row=self.db.execute("SELECT seq,count,tip,raw,mac,tag FROM branch_checkpoint WHERE id=1 AND length(raw)<=16777216").fetchone()
            if row is None:return 0
            seq,count,tip,raw,mac,tag=row
            if type(seq) is not int or seq<=0 or type(count) is not int or not 2<=count<=chain.max_entries:return 0
            if not hmac.compare_digest(tag,self.digest(seq,count,tip,raw,mac)):return 0
            self.db.execute("SAVEPOINT restore_branch")
            try:
                for table,columns,_ in TABLES:
                    self.db.execute("DELETE FROM temp."+table)
                    self.db.execute("INSERT INTO temp."+table+" SELECT "+columns+" FROM saved_"+table)
                store.cache.clear()
                store.count=self.db.execute("SELECT COUNT(*) FROM temp.verified_entries").fetchone()[0]
                if store.count!=count or chain.anchor_id not in store:raise ValueError("checkpoint index count")
                header=store.metadata(tip)
                state=decode_snapshot(raw,mac,genesis=chain.anchor_id,tip=tip,rules=self.rules,secret=self.secret,height=header.height)
                store._remember(replace(header,state=state))
                self.db.execute("RELEASE restore_branch")
            except BaseException:
                self.db.execute("ROLLBACK TO restore_branch")
                self.db.execute("RELEASE restore_branch")
                store.cache.clear()
                store.count=1
                raise
            chain.tip=tip
            return seq
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,RecursionError,sqlite3.Error):return 0
