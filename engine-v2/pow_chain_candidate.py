"""Isolated in-memory PoW chain model. Not the Discovery ledger or consensus."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import json
import sys
from pow_header_candidate import ResearchHeader, MAX_TARGET, epoch_key, verify_proof
from difficulty_60_candidate import WINDOW, next_normal_target, eligible_now, work, adaptive_target, ADAPTIVE_WINDOW

MAX_PAYLOAD=65536

class FutureBlock(ValueError):
    """Reception deferral; may be retried later."""

@dataclass(frozen=True)
class Entry:
    block_id: bytes
    parent: bytes
    height: int
    timestamp: int
    target: int
    cumulative_work: int
    state: object = None

class ResearchChain:
    """Trusted local caller, bounded lab storage; no balances or networking."""
    def __init__(self,anchor_id,anchor_time,initial_target,backend,*,pow_limit=MAX_TARGET,max_entries=10000):
        if type(anchor_id) is not bytes or len(anchor_id)!=32:
            raise ValueError("invalid lab anchor")
        if type(anchor_time) is not int or not 0<=anchor_time<1<<64:
            raise ValueError("invalid anchor time")
        work(initial_target)
        work(pow_limit)
        if initial_target>pow_limit or not callable(backend):
            raise ValueError("invalid target or missing backend")
        if type(max_entries) is not int or max_entries<2:
            raise ValueError("invalid entry limit")
        self.anchor_id=anchor_id
        self.pow_limit=pow_limit
        self.backend=backend
        self.max_entries=max_entries
        self.entries={anchor_id:Entry(anchor_id,b"",0,anchor_time,initial_target,0)}
        self.tip=anchor_id

    def ancestor(self,parent,height):
        entry=self.entries[parent]
        if type(height) is not int or not 0<=height<=entry.height:
            raise ValueError("ancestor outside branch")
        while entry.height>height:
            entry=self.entries[entry.parent]
        return entry

    def ancestor_header(self,parent,height):
        """Only header fields are guaranteed. Never use for spending."""
        return self.ancestor(parent,height)

    def context(self,parent):
        if parent not in self.entries:
            raise ValueError("unknown parent")
        entry=self.entries[parent]
        height=entry.height+1
        target=entry.target
        if entry.height and entry.height%WINDOW==0:
            times=[self.ancestor_header(parent,i).timestamp
                   for i in range(entry.height-WINDOW,entry.height+1)]
            target=next_normal_target(times,target,self.pow_limit)
        key=epoch_key(self.anchor_id,height,lambda i:self.ancestor_header(parent,i).block_id)
        return target,key

    def accept(self,raw,payload,*,local_time):
        header=ResearchHeader.decode(raw)
        if type(payload) is not bytes or len(payload)>MAX_PAYLOAD:
            raise ValueError("invalid payload")
        if sha256(payload).digest()!=header.payload_hash:
            raise ValueError("payload mismatch")
        if type(local_time) is not int or local_time<0:
            raise ValueError("invalid local time")
        if not eligible_now(header.timestamp,local_time):
            raise FutureBlock("future timestamp")
        if header.parent not in self.entries:
            raise ValueError("unknown parent")
        parent=self.entries[header.parent]
        if header.timestamp<=parent.timestamp:
            raise ValueError("non-increasing timestamp")
        block_id=header.block_id
        if block_id in self.entries:
            if block_id==self.anchor_id:
                raise ValueError("anchor collision")
            return self.entries[block_id]
        if len(self.entries)>=self.max_entries:
            raise RuntimeError("lab entry limit reached")
        target,key=self.context(header.parent)
        added=verify_proof(header,target,key,self.backend)
        state=self.next_state(parent,payload,block_id)
        entry=Entry(block_id,parent.block_id,parent.height+1,header.timestamp,
                    target,parent.cumulative_work+added,state)
        self.entries[block_id]=entry
        # Equal work retains current tip, consistent with Discovery policy.
        if entry.cumulative_work>self.entries[self.tip].cumulative_work:
            self.tip=block_id
        return entry

    def next_state(self,parent,payload,block_id):
        return None

    def active_path(self):
        entry=self.entries[self.tip]
        path=[]
        while entry.height:
            path.append(entry.block_id)
            entry=self.entries[entry.parent]
        return tuple(reversed(path))

from types import MappingProxyType
from maxsave.ledger import LedgerState,Coin,_payload,_apply_transaction,MATURITY
from maxsave.annual_emission import calendar_reward,reward,CAP,YEAR_SECONDS,HORIZON_SECONDS,INTERVAL_SECONDS
from maxsave.versioned_spend import apply_versioned_transaction
from maxsave.hashed_spend import ensure_ml_dsa_backend

ONLINE_ANCHOR=sha256(b"MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s").digest()
CALENDAR_ACTIVATION=1795647480
# Existing online blocks through height 69 use historical rules.
ADAPTIVE_ACTIVATION_HEIGHT=80
# The browser and relay import this module. Python reads its JSON literal.
_upgrade_text = (Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "maxsave" /
                 "online-wallet-upgrade.mjs").read_text(encoding="utf-8").strip()
_upgrade_prefix = "export default "
if not _upgrade_text.startswith(_upgrade_prefix) or not _upgrade_text.endswith(";"):
    raise ValueError("invalid online wallet upgrade module")
_wallet_upgrade = json.loads(_upgrade_text[len(_upgrade_prefix):-1])
ONLINE_WALLET_ACTIVATION_HEIGHT = _wallet_upgrade["activation_height"]
if (_wallet_upgrade["genesis"] != ONLINE_ANCHOR.hex()
        or (ONLINE_WALLET_ACTIVATION_HEIGHT is not None
            and (type(ONLINE_WALLET_ACTIVATION_HEIGHT) is not int
                 or ONLINE_WALLET_ACTIVATION_HEIGHT < 1
                 or ONLINE_WALLET_ACTIVATION_HEIGHT > (1 << 53) - 1))):
    raise ValueError("invalid online wallet upgrade parameters")

class ConsensusChain(ResearchChain):
    def __init__(self, anchor_id, *args, **kwargs):
        super().__init__(anchor_id, *args, **kwargs)
        if self.anchor_id == ONLINE_ANCHOR and ONLINE_WALLET_ACTIVATION_HEIGHT is not None:
            ensure_ml_dsa_backend()

    def calendar_active(self,parent):
        # Preserve all pre-activation Online settlements and PoW on replay.
        return self.anchor_id!=ONLINE_ANCHOR or parent.timestamp>=CALENDAR_ACTIVATION or parent.height>=1024

    def context(self,parent):
        entry=self.entries[parent]
        if self.anchor_id==ONLINE_ANCHOR and entry.height>=ADAPTIVE_ACTIVATION_HEIGHT:
            target=entry.target
            if entry.height%ADAPTIVE_WINDOW==0:
                elapsed=self.emission_elapsed(entry)
                desired=60
                if elapsed<HORIZON_SECONDS:
                    end=(elapsed//YEAR_SECONDS+1)*YEAR_SECONDS
                    slots=max(1,end//INTERVAL_SECONDS-entry.height)
                    # Round down whole seconds: median clock lag must not
                    # introduce a one-second penalty at the normal 60s pace.
                    desired=max(60,min(240,(end-elapsed)//slots))
                times=[self.ancestor_header(parent,i).timestamp for i in range(entry.height-ADAPTIVE_WINDOW,entry.height+1)]
                target=adaptive_target(times,target,self.pow_limit,desired)
            return target,epoch_key(self.anchor_id,entry.height+1,lambda i:self.ancestor_header(parent,i).block_id)
        target,key=super().context(parent)
        if self.calendar_active(entry) and entry.height and entry.height%WINDOW==0:
            elapsed=self.emission_elapsed(entry)
            if elapsed<HORIZON_SECONDS:
                end=(elapsed//YEAR_SECONDS+1)*YEAR_SECONDS
                slots=max(1,end//INTERVAL_SECONDS-entry.height)
                # If ahead of the annual block target, increase the desired interval.
                # Never accelerate above the baseline or apply more than 4x total change.
                desired=max(60,min(240,(end-elapsed+slots-1)//slots))
                target=max(1,(target+1)*60//desired-1)
                target=max(target,max(1,(entry.target+1)//4-1))
        return target,key

    def emission_elapsed(self,parent):
        # Median of up to 11 validated ancestor timestamps; deterministic per branch.
        times=[]
        entry=parent
        for _ in range(11):
            times.append(entry.timestamp)
            if entry.height==0:break
            entry=self.entries[entry.parent]
        times.sort()
        return max(0,times[(len(times)-1)//2]-self.entries[self.anchor_id].timestamp)

    def settled_reward(self,parent,block_id):
        if parent.state is None:return '-',0,0
        bucket=(int.from_bytes(sha256(b"MSV-V2-REWARD\x00"+block_id).digest(),"big")*100)>>256
        if not self.calendar_active(parent):
            return reward(CAP,parent.height,bucket,parent.state.issued)
        return calendar_reward(CAP,self.emission_elapsed(parent),bucket,parent.state.issued,height=parent.height)

    def apply_transaction(self,coins,transaction,height):
        if self.anchor_id==ONLINE_ANCHOR:
            apply_versioned_transaction(coins,transaction,height,self.anchor_id,ONLINE_WALLET_ACTIVATION_HEIGHT)
        else:
            _apply_transaction(coins,transaction,height,self.anchor_id)

    def validate_mempool_transaction(self,coins,transaction,height,genesis):
        if genesis!=self.anchor_id:
            raise ValueError("invalid mempool genesis")
        self.apply_transaction(coins,transaction,height)

    def next_state(self,parent,payload,block_id):
        miner,tier,transactions=_payload(payload)
        if tier!=0:
            raise ValueError("reserved tier must be zero")
        previous=parent.state
        issued=previous.issued if previous else 0
        coins=dict(previous.coins) if previous else {}
        height=parent.height+1
        for transaction in transactions:
            self.apply_transaction(coins,transaction,height)
        if previous:
            _,_,paid=self.settled_reward(parent,block_id)
            if paid:
                coins[block_id.hex()+":reward"]=Coin(previous.pending_miner,paid,height+MATURITY)
                issued+=paid
        return LedgerState(issued,MappingProxyType(coins),miner)
