"""Offline native proof fixture generator; never contacts live relay.
Use an explicit easy LAB target for bounded CI, with production genesis/key/header.
This does not produce live-network-valid blocks."""
import json,hashlib,struct,subprocess,sys
from pathlib import Path
sha=lambda x:hashlib.sha256(x).digest()
g=sha(b"MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s")
key=sha(b"MSV-RANDOMX-KEY-v2\x00"+g+bytes(8)+g)
target=(1<<255)-1
payload=b'["'+b'11'*32+b'",0,[]]'
parent=g
rows=[]
with subprocess.Popen([sys.argv[1],key.hex()],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
    for height in range(1,5):
        for nonce in range(128):
            raw=struct.pack(">8s32s32s32sQQ",b"MSVPOW02",parent,sha(payload),target.to_bytes(32,"big"),1795564800+height*60,nonce)
            proc.stdin.write(raw.hex()+"\n");proc.stdin.flush()
            digest=bytes.fromhex(proc.stdout.readline().strip())
            assert len(digest)==32
            valid=int.from_bytes(digest,"big")<=target
            rows.append(dict(raw=raw.hex(),payload=payload.hex(),digest=digest.hex(),valid=valid,height=height))
            if valid:
                parent=sha(sha(raw));break
        else:raise RuntimeError("bounded fixture search exhausted")
    proc.stdin.close()
    assert proc.wait(timeout=60)==0
print(json.dumps(dict(genesis=g.hex(),key=key.hex(),target=str(target),rows=rows)))
