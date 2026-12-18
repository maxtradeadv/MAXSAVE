"""Read-only display index over already validated active-chain metadata.

Never reconstruct UTXOs or perform proof verification for monitoring.
The index is disposable and is not a consensus input.
"""
from bisect import bisect_right
from collections import defaultdict
import time
import sqlite3
import hashlib
import json
import logging

PERIODS = {"1h":3600,"3h":10800,"24h":86400,"7d":604800,"30d":2592000,"all":None}
MAX_POINTS = 72

class MonitorIndex:
    def __init__(self,journal):
        self.journal=journal
        self.rows=[]
        self.wallets=defaultdict(list)
        self.stamps=[]
        self.tip=None
        self.cache_path=None
        db=getattr(journal,'db',None)
        if db is not None:
            filename=db.execute('PRAGMA database_list').fetchone()[2]
            if filename:self.cache_path=filename+'.monitor-v1.sqlite3'
        self.restore()

    @staticmethod
    def digest(row):
        ident,parent,height,stamp,issued,miner=row
        return hashlib.sha256(json.dumps([ident.hex(),parent.hex(),height,stamp,issued,miner],separators=(",",":")).encode()).digest()

    def connect_cache(self):
        db=sqlite3.connect(self.cache_path,timeout=1)
        db.execute("CREATE TABLE IF NOT EXISTS monitor_rows (height INTEGER PRIMARY KEY,id BLOB,parent BLOB,stamp INTEGER,issued INTEGER,miner TEXT,digest BLOB)")
        return db

    def restore(self):
        if not self.cache_path:return
        db=None
        try:
            db=self.connect_cache()
            chain=self.journal.chain
            for height,ident,parent,stamp,issued,miner,digest in db.execute("SELECT * FROM monitor_rows ORDER BY height"):
                row=(ident,parent,height,stamp,issued,miner)
                prev=self.rows[-1] if self.rows else None
                if (self.digest(row)!=digest or height!=len(self.rows) or
                    (prev is None and (ident!=chain.anchor_id or issued!=0 or miner is not None)) or
                    (prev is not None and (parent!=prev[0] or stamp<=prev[3] or issued<prev[4] or not isinstance(miner,str) or len(miner)!=64))):
                    raise ValueError("invalid display cache")
                self.append(row)
            if self.rows:
                # A cache is display-only. Confirm the cached tip metadata against
                # the independently validated local index before using it.
                if self.metadata(self.rows[-1][0])!=self.rows[-1]:
                    raise ValueError("display cache tip mismatch")
                self.tip=self.rows[-1][0]
        except (sqlite3.Error,ValueError,TypeError,KeyError,OverflowError,OSError):
            self.rows.clear();self.stamps.clear();self.wallets.clear();self.tip=None
            logging.getLogger(__name__).warning("Monitor display cache discarded; local metadata backfill required")
        finally:
            if db is not None:db.close()

    def persist(self,common,pending):
        if not self.cache_path:return
        db=None
        try:
            db=self.connect_cache()
            with db:
                db.execute("DELETE FROM monitor_rows WHERE height>?",(common,))
                db.executemany("INSERT INTO monitor_rows VALUES (?,?,?,?,?,?,?)",
                    ((r[2],r[0],r[1],r[3],r[4],r[5],self.digest(r)) for r in reversed(pending)))
        except (sqlite3.Error,ValueError,TypeError,OverflowError,OSError):
            logging.getLogger(__name__).warning("Monitor display cache write failed; mining journal unaffected")
        finally:
            if db is not None:db.close()

    def append(self,row):
        ident,parent,height,stamp,issued,miner=row
        previous=self.rows[-1] if self.rows else None
        if previous and issued<previous[4]:raise ValueError("invalid issued metadata")
        if height:
            self.event(miner,stamp,1,0,height)
            if previous:self.event(previous[5],stamp,0,issued-previous[4],height)
        self.rows.append(row)
        self.stamps.append(stamp)

    def metadata(self,ident):
        chain=self.journal.chain
        entries=chain.entries
        # DiskEntries already contains verified issued and miner metadata.
        # Do not load its full ledger state for historical blocks.
        if hasattr(entries,"metadata") and hasattr(entries,"db"):
            row=entries.db.execute("SELECT parent,height,stamp,issued,miner FROM verified_entries WHERE id=?",(ident,)).fetchone()
            if row is None: raise KeyError(ident)
            parent,height,stamp,issued,miner=row
            return ident,parent,height,int(stamp),int(issued or 0),miner
        e=entries[ident]
        return ident,e.parent,e.height,e.timestamp,e.state.issued if e.state else 0,e.state.pending_miner if e.state else None

    def event(self,wallet,stamp,blocks,reward,height):
        if wallet is None:return
        events=self.wallets[wallet]
        prior=events[-1] if events else (0,0,0,0)
        events.append((stamp,prior[1]+blocks,prior[2]+reward,height))

    def sync(self):
        chain=self.journal.chain
        if self.tip==chain.tip:return
        # Walk only the changed suffix; initial backfill is local metadata only.
        pending=[]
        ident=chain.tip
        while True:
            row=self.metadata(ident)
            h=row[2]
            if h<len(self.rows) and self.rows[h][0]==ident:break
            pending.append(row)
            if h==0:
                h=-1
                break
            ident=row[1]
        while len(self.rows)>h+1:
            row=self.rows.pop()
            self.stamps.pop()
            wallets={row[5]}
            if self.rows:wallets.add(self.rows[-1][5])
            for wallet in wallets:
                events=self.wallets.get(wallet)
                if events:
                    while events and events[-1][3]>=row[2]:events.pop()
                    if not events:del self.wallets[wallet]
        for row in reversed(pending):self.append(row)
        self.persist(h,pending)
        self.tip=chain.tip

    def pow_samples(self,now=None):
        """One global snapshot. Count work in (start, end], including idle time."""
        self.sync()
        chain=self.journal.chain
        tip=chain._header_entry(self.tip)
        end=max(tip.timestamp,int(time.time()) if now is None else now)
        samples={}
        for period in ("24h","30d","all"):
            start=self.stamps[0]
            if period!="all":
                start=max(start,end-PERIODS[period])
            i=max(0,bisect_right(self.stamps,start)-1)
            base=chain._header_entry(self.rows[i][0])
            blocks=tip.height-base.height
            seconds=end-start
            work=tip.cumulative_work-base.cumulative_work
            samples[period]={"blocks":blocks,"seconds":seconds,
                             "hashrate_hs":work/seconds if blocks>=2 and seconds>0 else None}
        return samples

    def snapshot(self,wallet=None,period="all",now=None):
        if period not in PERIODS:raise ValueError("period")
        self.sync()
        now=int(time.time()) if now is None else now
        tip=self.rows[-1]
        end=max(now,tip[3])
        start=self.rows[0][3] if period=="all" else max(0,end-PERIODS[period])
        if start>end:start=end
        events=self.wallets.get(wallet,[]) if wallet else []
        def values(stamp):
            if wallet:
                i=bisect_right(events,(stamp,float("inf"),float("inf"),float("inf")))-1
                return (events[i][1],events[i][2]) if i>=0 else (0,0)
            i=bisect_right(self.stamps,stamp)-1
            return (self.rows[i][2]+1,self.rows[i][4]) if i>=0 else (0,0)
        total=values(end)
        times=sorted({start+(end-start)*i//(MAX_POINTS-1) for i in range(MAX_POINTS)})
        points=[]
        for stamp in times:
            blocks,reward=values(stamp)
            points.append({"timestamp":stamp,"blocks":blocks,"reward_atoms":str(reward)})
        return {"schema":1,"genesis":self.journal.chain.anchor_id.hex(),"tip":tip[0].hex(),
                "wallet":wallet,"period":period,"blocks":total[0],"reward_atoms":str(total[1]),
                "points":points,"source":"node-reported","ledger_authority":False}
