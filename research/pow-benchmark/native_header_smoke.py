"""Run a real native digest through the header verification contract."""
import sys
from hashlib import sha256
from pow_chain_candidate import ResearchChain
from dataclasses import replace
from pow_header_candidate import ResearchHeader, MAX_TARGET, epoch_key, verify_proof
from randomx_native_light import NativeLight
from randomx_native_session import NativeSession
from mining_scheduler import MiningScheduler

def main():
    native = NativeLight(sys.argv[1])
    genesis = b"g"*32
    key = epoch_key(genesis, 1, lambda h: genesis)
    header = ResearchHeader(genesis,b"p"*32,MAX_TARGET,123456,9)
    digest = native(key,header.encode())
    assert digest == native(key,header.encode())
    assert digest != native(key,replace(header,nonce=10).encode())
    assert digest != native(b"k"*32,header.encode())
    assert verify_proof(header,MAX_TARGET,key,native) == 1
    changed = replace(header,nonce=10).encode()
    assert native.batch(key,[header.encode(),changed,header.encode()]) == (
        digest,native(key,changed),digest)
    assert native.batch(key,[header.encode()]*8) == (digest,)*8
    parallel_headers = [header.encode(),changed,header.encode(),changed,header.encode()]
    expected = native.batch(key,parallel_headers)
    for threads in (2,4):
        assert NativeLight(sys.argv[1],threads=threads).batch(key,parallel_headers) == expected
    with NativeSession(sys.argv[1],key) as session:
        assert session(key,header.encode()) == digest
        assert session(key,changed) == native(key,changed)
        assert session(key,header.encode()) == digest
        try:
            session(b"k"*32,header.encode())
        except ValueError:
            pass
        else:
            raise AssertionError("wrong session key accepted")
    with NativeSession(sys.argv[1],key,threads=2) as session:
        assert session.batch(key,parallel_headers) == expected
        assert session.batch(key,reversed(parallel_headers)) == tuple(reversed(expected))
        assert session(key,header.encode()) == digest
    with MiningScheduler(sys.argv[1],threads=2) as miner:
        miner.set_job(header,key)
        assert miner.run_slice(1).header == header
        miner.set_job(replace(header,nonce=10),key)
        assert miner.run_slice(1).header == replace(header,nonce=10)
        miner.set_job(header,b"k"*32)
        assert miner.run_slice(1).header == header
        assert verify_proof(header,MAX_TARGET,b"k"*32,native) == 1
    # Real proof search at a lab-only easy target. Independent verifier.
    target=(1<<255)-1
    payload=b"native chain smoke"
    chain=ResearchChain(genesis,100,target,native)
    template=ResearchHeader(genesis,sha256(payload).digest(),target,160,0)
    expected_target,chain_key=chain.context(genesis)
    assert expected_target==target
    with MiningScheduler(sys.argv[1],threads=2) as miner:
        miner.set_job(template,chain_key)
        result=miner.run_slice(64)
        assert result.header is not None
        entry=chain.accept(result.header.encode(),payload,local_time=160)
        assert entry.height==1 and entry.cumulative_work==2
        assert chain.tip==entry.block_id
        # Find a genuinely invalid native proof, not a fake digest.
        invalid=None
        with NativeSession(sys.argv[1],chain_key) as verifier:
            for nonce in range(64):
                candidate=replace(template,nonce=nonce)
                if int.from_bytes(verifier(chain_key,candidate.encode()),"big")>target:
                    invalid=candidate
                    break
        assert invalid is not None
        try:
            chain.accept(invalid.encode(),payload,local_time=160)
        except ValueError as exc:
            assert str(exc)=="insufficient proof of work"
        else:
            raise AssertionError("invalid native proof accepted")
        assert chain.tip==entry.block_id and len(chain.entries)==2
    if "--fast" in sys.argv[2:]:
        fast = NativeLight(sys.argv[1], fast=True)
        assert fast.batch(key,[header.encode(),changed,header.encode()]) == (
            digest,native(key,changed),digest)
        with NativeSession(sys.argv[1],key,fast=True) as session:
            assert session(key,header.encode()) == digest
            assert session(key,changed) == native(key,changed)
            assert session(key,header.encode()) == digest
        with NativeSession(sys.argv[1],key,fast=True,secure_jit=True) as session:
            assert session(key,header.encode()) == digest
            assert session(key,changed) == native(key,changed)
        for threads in (2,4):
            parallel = NativeLight(sys.argv[1],fast=True,secure_jit=True,threads=threads)
            assert parallel.batch(key,parallel_headers) == expected
        with NativeSession(sys.argv[1],key,fast=True,secure_jit=True,threads=4) as session:
            assert session.batch(key,parallel_headers) == expected
            assert session.batch(key,parallel_headers) == expected
        print("Full-memory, secure JIT, persistent parallel and light digests match.")
    print("MAXSAVE research header RandomX v2 digest:",digest.hex())

if __name__ == "__main__":
    main()
