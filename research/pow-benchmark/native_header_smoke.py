"""Run a real native digest through the header verification contract."""
import sys
from dataclasses import replace
from pow_header_candidate import ResearchHeader, MAX_TARGET, epoch_key, verify_proof
from randomx_native_light import NativeLight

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
    if "--fast" in sys.argv[2:]:
        fast = NativeLight(sys.argv[1], fast=True)
        assert fast.batch(key,[header.encode(),changed,header.encode()]) == (
            digest,native(key,changed),digest)
        print("Full-memory and light digests match.")
    print("MAXSAVE research header RandomX v2 digest:",digest.hex())

if __name__ == "__main__":
    main()
