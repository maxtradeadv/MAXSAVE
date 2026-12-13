"""Read-only display index over already validated active-chain metadata.

Never reconstruct UTXOs or perform proof verification for monitoring.
The index is disposable and is not a consensus input.
"""
from bisect import bisect_right
from collections import defaultdict
import time

PERIODS = {"1h":3600,"3h":10800,"24h":86400,"7d":604800,"30d":2592000,"all":None}
MAX_POINTS = 72

class MonitorIndex:
    def __init__(self,journal):
        self.journal=journal
        self.rows=[]
        self.wallets=defaultdict(list)
        self.stamps=[]
        self.tip=None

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
        for row in reversed(pending):
            ident,parent,height,stamp,issued,miner=row
            previous=self.rows[-1] if self.rows else None
            if previous and issued<previous[4]:raise ValueError("invalid issued metadata")
            if height:
                self.event(miner,stamp,1,0,height)
                if previous:self.event(previous[5],stamp,0,issued-previous[4],height)
            self.rows.append(row)
            self.stamps.append(stamp)
        self.tip=chain.tip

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
