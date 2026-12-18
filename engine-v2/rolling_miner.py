"""Opt-in, isolated mining view. Never insert assumed history in the full journal."""
from copy import copy
import hmac
import json
import time
from types import SimpleNamespace

from release_checkpoint import read_release
from rolling_operator import clients, sync_suffix
from rolling_release import atomic, bundle, fetch_best, policy_keys, read_small
from rolling_state import canonical
from pow_chain_candidate import ONLINE_ANCHOR

DOMAIN = b"MAXSAVE/assumed-delivery/v1\0"


def bootstrap(root, policy_path, urls, backend, auth, journal):
    if journal.pending_delivery(limit=1):
        raise ValueError("finish full journal deliveries before switching mode")
    policy = json.loads(read_small(policy_path))
    policy_keys(policy)
    release = read_release(ONLINE_ANCHOR)
    if not release:
        raise ValueError("missing pinned release floor")
    pinned = next(e for e in release["entries"] if e[0]==release["tip"])
    current = journal.chain.entries[journal.chain.tip]
    floor = max(int(pinned[6]),current.cumulative_work)
    expected = current.block_id if current.cumulative_work>=int(pinned[6]) else bytes.fromhex(pinned[0])
    client = clients(SimpleNamespace(peer=urls,root=root))
    return RollingMiner(root/"assumed",client,policy,backend,auth,floor,expected)


class RollingMiner:
    def __init__(self, directory, client, policy, backend, auth, floor, expected=None):
        self.client = client
        self.directory = directory
        self.policy = policy
        self.secret,self.rules = auth
        self.floor = floor
        self.expected = expected
        self.watermark = directory/"mined-tip.bin"
        if self.watermark.exists():
            record = read_small(self.watermark)
            if not hmac.compare_digest(record[:32],self.mark_tag(record[32:])):
                raise ValueError("untrusted prior work floor")
            work,tip = json.loads(record[32:])
            if work>self.floor:
                self.floor,self.expected = work,bytes.fromhex(tip)
        self.pending = directory/"delivery.bin"
        self.path = directory/"latest.bin"
        self.base = fetch_best(client,policy,self.path,backend)
        self.expires = bundle(self.path)[0]["meta"]["expires"]
        self.chain = self.base
        self.started = False
        self.check()

    def check(self):
        if time.time()>=self.expires:
            raise SystemExit("Checkpoint expired. Restart with a renewed quorum or use the pinned release.")

    def mark_tag(self,data):
        return hmac.digest(self.secret,b"MAXSAVE/assumed-work/v1\0"+ONLINE_ANCHOR+data,"sha256")

    def tag(self,frame):
        return hmac.digest(self.secret,DOMAIN+canonical(self.policy)+frame,"sha256")

    def flush_deliveries(self,journal):
        self.check()
        if self.pending.exists():
            data = read_small(self.pending,32+65656)
            frame = data[32:]
            if len(frame)<120 or not hmac.compare_digest(self.tag(frame),data[:32]):
                raise ValueError("untrusted pending block")
            if self.client.publish(frame[:120],frame[120:]):
                self.pending.unlink()

    def pending_delivery(self,limit=1):
        return self.pending.exists()

    def packages(self):
        return self.client.packages()

    def sync(self,journal,now):
        self.check()
        self.flush_deliveries(self)
        if self.pending.exists():
            return False
        candidate = sync_suffix(self.client,self.base,self.directory/"suffix.bin",
                                self.secret,self.rules,128,initial=self.chain if self.started else None)
        self.check()
        self.chain = candidate
        self.started = True
        work = candidate.head.cumulative_work
        if work<self.floor:
            return False
        if work==self.floor and self.expected and candidate.tip!=self.expected:
            raise ValueError("equal-work fork conflicts with the trusted tip")
        for url in self.client.urls:
            try:
                status = self.client.request(url,"status")
                if (status["genesis"]==ONLINE_ANCHOR.hex() and status["database_ok"] is True
                        and status["emission_version"]==4 and status["branch_locator"] is True
                        and status["local_tip"]==candidate.tip.hex()
                        and status["local_height"]==candidate.head.height):
                    if work>self.floor:
                        data = canonical([work,candidate.tip.hex()])
                        atomic(self.watermark,self.mark_tag(data)+data)
                        self.floor,self.expected = work,candidate.tip
                    return True
            except (ValueError,KeyError,TypeError,OSError):
                continue
        return False

    def accept(self,raw,payload,*,local_time,enqueue):
        self.check()
        if not enqueue or self.pending.exists():
            raise ValueError("previous delivery pending")
        trial = copy(self.chain)
        trial.entries = self.chain.entries.copy()
        trial.window = self.chain.window.copy()
        result = trial.accept(raw,payload,local_time=local_time)
        self.check()
        frame = raw+payload
        atomic(self.pending,self.tag(frame)+frame)
        self.chain = trial
        return result
