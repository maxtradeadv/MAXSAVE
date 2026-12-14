"""Research-only desktop sidecar; local log attribution, not proof of device ownership."""
import argparse
import hashlib
import importlib.util
import json
import re
import sqlite3
import sys
from pathlib import Path

spec=importlib.util.spec_from_file_location("telemetry_history",Path(__file__).with_name("public-telemetry-history.py"))
history=importlib.util.module_from_spec(spec)
spec.loader.exec_module(history)
ANSI=re.compile(r"\x1b\[[0-9;]*m")
ACCEPTED=re.compile(r"\baccepted block ([1-9][0-9]{0,15}) · ([a-f0-9]{12}) · ")

def resolve_claim(line,journal,address):
    if not isinstance(line,str) or len(line)>4096 or not history.p.HEX.fullmatch(address):
        return None
    match=ACCEPTED.search(ANSI.sub("",line))
    if not match:
        return None
    prefix=bytes.fromhex(match[2])
    lower=prefix+b"\x00"*26
    upper=prefix+b"\xff"*26
    # Unique indexed prefix match only. Never guess between competing matches.
    rows=journal.execute("SELECT block_id,raw,payload FROM lab_blocks WHERE block_id BETWEEN ? AND ? LIMIT 2",(lower,upper)).fetchall()
    if len(rows)!=1:
        return None
    block_id,raw,payload=rows[0]
    if not isinstance(raw,bytes) or len(raw)!=120 or raw[:8]!=b"MSVPOW02" or not isinstance(payload,bytes) or len(payload)>65536:
        return None
    if hashlib.sha256(hashlib.sha256(raw).digest()).digest()!=block_id or hashlib.sha256(payload).digest()!=raw[40:72]:
        return None
    try:
        data=json.loads(payload)
    except (ValueError,RecursionError):
        return None
    if not isinstance(data,list) or len(data)!=3 or data[0]!=address or type(data[1]) is not int or data[1]!=0 or not isinstance(data[2],list):
        return None
    return block_id.hex()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal",type=Path,required=True)
    parser.add_argument("--history-dir",type=Path,required=True)
    parser.add_argument("--address",required=True)
    args=parser.parse_args()
    if not history.p.HEX.fullmatch(args.address):
        parser.error("Expected public wallet hex address")
    args.history_dir.mkdir(mode=0o700,parents=True,exist_ok=True)
    key=history.p.identity(args.history_dir/"telemetry.key")
    store=history.HourlyHistory(args.history_dir/"device-history.sqlite3")
    journal=sqlite3.connect(args.journal.resolve().as_uri()+"?mode=ro",uri=True,timeout=1)
    try:
        for line in sys.stdin:
            try:
                block_id=resolve_claim(line,journal,args.address)
                if block_id and store.ingest_claim(history.sign_block_claim(key,block_id,args.address)):
                    print(json.dumps({"block_id":block_id,"source":"local-device-reported","ledger_authority":False}),flush=True)
            except (sqlite3.Error,ValueError,OSError):
                print("Device history unavailable for this event",file=sys.stderr)
    finally:
        journal.close()
        store.close()

if __name__=="__main__":
    main()
