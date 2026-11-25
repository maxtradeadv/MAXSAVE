"""Executable isolated MAXSAVE RandomX lab; no MSV balances or live network."""
import argparse
import json
import tempfile
from pathlib import Path
from hashlib import sha256
from pow_header_candidate import ResearchHeader, MAX_TARGET
from pow_journal import ResearchJournal
from mining_scheduler import MiningScheduler
from randomx_native_session import NativeSession

ANCHOR=sha256(b"MAXSAVE isolated executable PoW lab v1").digest()
TARGET=(1<<255)-1
ANCHOR_TIME=1700000000

def run(executable, count, threads, fast, secure_jit):
    # Deliberately use a temporary database; never accept a live ledger path.
    with tempfile.TemporaryDirectory(prefix="maxsave-pow-lab-") as directory:
        path=Path(directory)/"research.sqlite"
        # Independent light verifier; the first 20 blocks all use anchor seed.
        from pow_header_candidate import epoch_key
        key=epoch_key(ANCHOR,1,lambda height:ANCHOR)
        with NativeSession(executable,key) as verifier:
            def journal():
                return ResearchJournal(path,ANCHOR,ANCHOR_TIME,TARGET,verifier,pow_limit=MAX_TARGET)
            with journal() as db, MiningScheduler(executable,fast=fast,secure_jit=secure_jit,threads=threads) as miner:
                for i in range(count):
                    parent=db.chain.entries[db.chain.tip]
                    target,seed=db.chain.context(parent.block_id)
                    payload=("MAXSAVE lab block %d"%(parent.height+1)).encode()
                    header=ResearchHeader(parent.block_id,sha256(payload).digest(),target,parent.timestamp+60,0)
                    miner.set_job(header,seed)
                    result=miner.run_slice(128)
                    if result.header is None:
                        raise RuntimeError("lab search exhausted")
                    entry=db.accept(result.header.encode(),payload,local_time=header.timestamp)
                    print(json.dumps(dict(event="mined",height=entry.height,block=entry.block_id.hex(),
                                          nonce=result.header.nonce,attempts=result.attempts,work=entry.cumulative_work)),flush=True)
                expected=db.chain.active_path()
            with journal() as recovered:
                if recovered.chain.active_path()!=expected or len(expected)!=count:
                    raise RuntimeError("replay mismatch")
                print(json.dumps(dict(event="replay_pass",height=count,tip=recovered.chain.tip.hex(),
                                      work=recovered.chain.entries[recovered.chain.tip].cumulative_work)),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("executable")
    p.add_argument("--blocks",type=int,choices=range(1,21),default=3)
    p.add_argument("--threads",type=int,choices=range(1,5),default=2)
    p.add_argument("--fast",action="store_true")
    p.add_argument("--secure-jit",action="store_true")
    a=p.parse_args()
    run(a.executable,a.blocks,a.threads,a.fast,a.secure_jit)
if __name__=="__main__":
    main()
