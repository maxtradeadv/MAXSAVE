"""Bounded native adapter throughput trial, no blockchain or wallet."""
import argparse
import hashlib
import json
from dataclasses import replace
from time import monotonic
from pow_header_candidate import ResearchHeader, MAX_TARGET, epoch_key
from randomx_native_session import NativeSession

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("executable")
    p.add_argument("--fast",action="store_true")
    p.add_argument("--secure-jit",action="store_true")
    p.add_argument("--threads",type=int,choices=range(1,5),default=1)
    p.add_argument("--nonces",type=int,default=128)
    args=p.parse_args()
    if not 1 <= args.nonces <= 10000:
        p.error("nonces must be 1..10000")
    genesis=b"g"*32
    key=epoch_key(genesis,1,lambda h:genesis)
    header=ResearchHeader(genesis,b"p"*32,MAX_TARGET,123456,0)
    before=monotonic()
    with NativeSession(args.executable,key,fast=args.fast,secure_jit=args.secure_jit,threads=args.threads) as s:
        initialized=monotonic()
        digest=hashlib.sha256()
        for start in range(0,args.nonces,64):
            raws=(replace(header,nonce=i).encode() for i in range(start,min(start+64,args.nonces)))
            for item in s.batch(key,raws):
                digest.update(item)
        elapsed=monotonic()-initialized
    print(json.dumps(dict(fast=args.fast,secure_jit=args.secure_jit,threads=args.threads,
        nonces=args.nonces,init_seconds=initialized-before,hash_seconds=elapsed,
        hashes_per_second=args.nonces/elapsed,digest=digest.hexdigest()),sort_keys=True))
if __name__=="__main__":
    main()
