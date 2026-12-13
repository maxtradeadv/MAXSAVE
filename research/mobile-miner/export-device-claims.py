"""Local trial export of signed public device claims, never private keys."""
import argparse
import importlib.util
import json
import sqlite3
from pathlib import Path

spec=importlib.util.spec_from_file_location("history",Path(__file__).with_name("public-telemetry-history.py"))
history=importlib.util.module_from_spec(spec)
spec.loader.exec_module(history)
LIMIT=2048

def export_claims(database,address):
    if not isinstance(address,str) or not history.p.HEX.fullmatch(address):
        raise ValueError("invalid public wallet address")
    db=sqlite3.connect(Path(database).resolve().as_uri()+"?mode=ro",uri=True,timeout=2)
    try:
        claims=[]
        for block_id,identity,raw in db.execute("SELECT block_id,identity,envelope FROM claims ORDER BY block_id,identity"):
            if not isinstance(raw,(bytes,str)) or len(raw)>2048:
                raise ValueError("invalid stored envelope")
            envelope=json.loads(raw)
            if not history.verify_block_claim(envelope):
                raise ValueError("invalid stored claim signature")
            report=envelope["report"]
            if report["block_id"]!=block_id or report["identity"]!=identity:
                raise ValueError("stored claim identity mismatch")
            if report["address"]!=address:
                continue
            if len(claims)>=LIMIT:
                raise ValueError("trial bundle limit exceeded; pagination required")
            claims.append(envelope)
        return {"schema":1,"genesis":history.p.GENESIS,"address":address,"claims":claims}
    finally:
        db.close()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database",type=Path,required=True)
    parser.add_argument("--address",required=True)
    args=parser.parse_args()
    print(json.dumps(export_claims(args.database,args.address),separators=(",",":")))

if __name__=="__main__":
    main()
