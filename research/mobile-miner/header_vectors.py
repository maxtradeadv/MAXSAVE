"""Generate Python reference vectors; mock proof only for deterministic header-rule tests."""
import sys,json
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"engine-v2"))
from pow_chain_candidate import ConsensusChain,ONLINE_ANCHOR
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload
g=1795564800
chain=ConsensusChain(ONLINE_ANCHOR,g,(1<<242)-1,lambda k,r:bytes(32),pow_limit=(1<<248)-1)
payload=encode_payload("11"*32,0,[])
rows=[]
t=g
for i in range(1,2101):
    target,key=chain.context(chain.tip)
    t+=5 if i%100<50 else (90000 if i in (50,90,150) else 60)
    raw=ResearchHeader(chain.tip,sha256(payload).digest(),target,t,i).encode()
    e=chain.accept(raw,payload,local_time=t)
    rows.append(dict(raw=raw.hex(),payload=payload.hex(),key=key.hex(),id=e.block_id.hex(),work=str(e.cumulative_work),height=i,issued=str(e.state.issued),pending=e.state.pending_miner,coins=len(e.state.coins),balance=str(sum(c.atoms for c in e.state.coins.values() if c.owner=="11"*32)),spendable=str(sum(c.atoms for c in e.state.coins.values() if c.owner=="11"*32 and c.unlock_height<=i+1))))
print(json.dumps(dict(genesis=ONLINE_ANCHOR.hex(),rows=rows)))
