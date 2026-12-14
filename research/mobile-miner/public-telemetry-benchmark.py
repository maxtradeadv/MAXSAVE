"""Reproducible local-only telemetry storage benchmark; synthetic keys and rates."""
import argparse
import importlib.util
import json
import statistics
import tempfile
import time
from pathlib import Path

spec=importlib.util.spec_from_file_location("public_telemetry",Path(__file__).with_name("public-telemetry.py"))
p=importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

def run(count,bits):
    now=1700000000
    gate=p.AdmissionGate(b"benchmark-only-not-production-key",bits)
    admission=[]
    writes=[]
    process_start=time.process_time()
    started=time.perf_counter()
    with tempfile.TemporaryDirectory() as directory:
        path=Path(directory)/"benchmark.sqlite3"
        store=p.DiskRelayStore(path,gate,capacity=count)
        try:
            for _ in range(count):
                key=p.Ed25519PrivateKey.generate()
                raw=json.dumps(p.sign(key,456000,now),separators=(",",":")).encode("ascii")
                challenge=gate.challenge(raw,now)
                t=time.perf_counter()
                nonce=p.solve_challenge(challenge, min(2**24, max(65536, 32*2**bits)))
                admission.append(time.perf_counter()-t)
                if nonce is None:
                    raise RuntimeError("admission budget exhausted")
                t=time.perf_counter()
                if not store.ingest(raw,challenge,nonce,now):
                    raise RuntimeError("unexpected rejection")
                writes.append(time.perf_counter()-t)
            t=time.perf_counter()
            cursor=""
            observed=0
            while True:
                page=store.page(now,after=cursor,limit=256)
                observed+=len(page["reports"])
                cursor=page["next_cursor"]
                if cursor is None:break
            page_seconds=time.perf_counter()-t
            actual=store.db.execute("SELECT count FROM report_count").fetchone()[0]
            if observed!=count or actual!=count:
                raise RuntimeError("storage count mismatch")
        finally:
            store.close()
        database_bytes=sum(f.stat().st_size for f in Path(directory).iterdir() if f.is_file())
    def stats(values):
        ordered=sorted(values)
        return {"median_ms":round(statistics.median(ordered)*1000,3),
                "p95_ms":round(ordered[max(0,(95*len(ordered)+99)//100-1)]*1000,3)}
    return {"source":"synthetic-local-benchmark","identities":count,"admission_bits":bits,
            "admission":stats(admission),"verify_and_write":stats(writes),
            "page_seconds":round(page_seconds,6),"database_bytes":database_bytes,
            "process_cpu_seconds":round(time.process_time()-process_start,3),
            "wall_seconds":round(time.perf_counter()-started,3),
            "mining_impact_measured":False,"public_network_tested":False}

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count",type=int,default=1000)
    parser.add_argument("--bits",type=int,default=8)
    args=parser.parse_args()
    if not 1<=args.count<=100000 or not 8<=args.bits<=20:
        parser.error("count must be 1..100000 and bits 8..20")
    print(json.dumps(run(args.count,args.bits),indent=2))
