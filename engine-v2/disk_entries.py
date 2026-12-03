"""Disk-backed branch ledger delta research, not a trusted checkpoint.

Only put entries obtained from the existing validator. This scratch index is rebuilt
from the independently verified raw journal on every process start. No persisted
ledger is trusted after restart. This intentionally preserves full replay for now.
"""
import sqlite3
from collections import OrderedDict
from collections.abc import MutableMapping
from types import MappingProxyType
from pow_chain_candidate import Entry
from maxsave.ledger import Coin, LedgerState

class DiskEntries(MutableMapping):
    def __init__(self, db, cache_size=8):
        if cache_size<2: raise ValueError("cache size")
        self.db=db
        self.cache_size=cache_size
        self.cache=OrderedDict()
        db.execute("CREATE TEMP TABLE verified_entries (id BLOB PRIMARY KEY, parent BLOB NOT NULL, height INTEGER NOT NULL, stamp TEXT NOT NULL, target TEXT NOT NULL, work TEXT NOT NULL, issued TEXT, miner TEXT)")
        db.execute("CREATE TEMP TABLE verified_delta (id BLOB NOT NULL, coin TEXT NOT NULL, owner TEXT, atoms TEXT, unlock INTEGER, PRIMARY KEY(id,coin))")
        db.execute("CREATE TEMP TABLE verified_jump (id BLOB NOT NULL, level INTEGER NOT NULL, ancestor BLOB NOT NULL, PRIMARY KEY(id,level))")
        self.count=0

    def __len__(self): return self.count
    def __iter__(self):
        return (row[0] for row in self.db.execute("SELECT id FROM verified_entries ORDER BY height,id"))
    def __contains__(self,key):
        return self.db.execute("SELECT 1 FROM verified_entries WHERE id=?",(key,)).fetchone() is not None

    def _remember(self, entry):
        self.cache[entry.block_id]=entry
        self.cache.move_to_end(entry.block_id)
        while len(self.cache)>self.cache_size: self.cache.popitem(last=False)

    def __setitem__(self,key,entry):
        if key!=entry.block_id or key in self: raise ValueError("duplicate or mismatched entry")
        prev=self[entry.parent].state if entry.height else None
        before=prev.coins if prev else {}
        after=entry.state.coins if entry.state else {}
        delta=[(key,k,None,None,None) for k in before if k not in after]
        delta.extend((key,k,c.owner,str(c.atoms),c.unlock_height) for k,c in after.items() if before.get(k)!=c)
        self.db.execute("SAVEPOINT entry_write")
        try:
            self.db.execute("INSERT INTO verified_entries VALUES (?,?,?,?,?,?,?,?)",
                (key,entry.parent,entry.height,str(entry.timestamp),str(entry.target),str(entry.cumulative_work),
                 str(entry.state.issued) if entry.state else None,entry.state.pending_miner if entry.state else None))
            self.db.executemany("INSERT INTO verified_delta VALUES (?,?,?,?,?)",delta)
            if entry.height:
                ancestor=entry.parent
                level=0
                while True:
                    self.db.execute("INSERT INTO verified_jump VALUES (?,?,?)",(key,level,ancestor))
                    row=self.db.execute("SELECT ancestor FROM verified_jump WHERE id=? AND level=?",(ancestor,level)).fetchone()
                    if row is None: break
                    ancestor=row[0]
                    level+=1
            self.db.execute("RELEASE entry_write")
        except BaseException:
            self.db.execute("ROLLBACK TO entry_write")
            self.db.execute("RELEASE entry_write")
            raise
        self.count+=1
        self._remember(entry)

    def ancestor_id(self,key,height):
        row=self.db.execute("SELECT height FROM verified_entries WHERE id=?",(key,)).fetchone()
        if row is None: raise KeyError(key)
        if type(height) is not int or not 0<=height<=row[0]: raise ValueError("ancestor outside branch")
        distance=row[0]-height
        while distance:
            level=distance.bit_length()-1
            key=self.db.execute("SELECT ancestor FROM verified_jump WHERE id=? AND level=?",(key,level)).fetchone()[0]
            distance-=1<<level
        return key

    def metadata(self,key):
        """Verified header metadata only; never use as a spendable ledger state."""
        cached=self.cache.get(key)
        if cached is not None:
            return Entry(cached.block_id,cached.parent,cached.height,cached.timestamp,cached.target,cached.cumulative_work)
        row=self.db.execute("SELECT parent,height,stamp,target,work FROM verified_entries WHERE id=?",(key,)).fetchone()
        if row is None:raise KeyError(key)
        parent,height,stamp,target,work=row
        return Entry(key,parent,height,int(stamp),int(target),int(work))

    def __getitem__(self,key):
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        row=self.db.execute("SELECT parent,height,stamp,target,work,issued,miner FROM verified_entries WHERE id=?",(key,)).fetchone()
        if row is None: raise KeyError(key)
        parent,height,stamp,target,work,issued,miner=row
        state=None
        if issued is not None:
            path=[]
            current=key
            coins={}
            while current:
                cached=self.cache.get(current)
                if cached is not None:
                    if cached.state: coins=dict(cached.state.coins)
                    break
                path.append(current)
                current=self.db.execute("SELECT parent FROM verified_entries WHERE id=?",(current,)).fetchone()[0]
            for block in reversed(path):
                for coin,owner,atoms,unlock in self.db.execute("SELECT coin,owner,atoms,unlock FROM verified_delta WHERE id=?",(block,)):
                    if owner is None: del coins[coin]
                    else: coins[coin]=Coin(owner,int(atoms),unlock)
            state=LedgerState(int(issued),MappingProxyType(coins),miner)
        entry=Entry(key,parent,height,int(stamp),int(target),int(work),state)
        self._remember(entry)
        return entry

    def __delitem__(self,key):
        if key not in self: raise KeyError(key)
        self.db.execute("DELETE FROM verified_jump WHERE id=?",(key,))
        self.db.execute("DELETE FROM verified_delta WHERE id=?",(key,))
        self.db.execute("DELETE FROM verified_entries WHERE id=?",(key,))
        self.cache.pop(key,None)
        self.count-=1
