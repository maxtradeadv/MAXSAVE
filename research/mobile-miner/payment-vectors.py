"""Isolated signed payment with real native RandomX and independent Python journal replay.
Never publishes blocks; easy target is restricted to this test fixture."""
import json,sys,subprocess
from pathlib import Path
from hashlib import sha256
root=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(root),str(root/"engine-v2")]
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from maxsave.ledger import encode_payload,spend_message
from maxsave.wallet import balance_for
from pow_chain_candidate import ONLINE_ANCHOR
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
g=ONLINE_ANCHOR
target=(1<<255)-1
start=1795564800
sender_key=Ed25519PrivateKey.from_private_bytes(bytes([1])*32)
sender=sender_key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
receiver=Ed25519PrivateKey.from_private_bytes(bytes([2])*32).public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
key=sha256(b"MSV-RANDOMX-KEY-v2\0"+g+bytes(8)+g).digest()
with subprocess.Popen([sys.argv[1],key.hex()],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
    def native(k,raw):
        assert k==key
        proc.stdin.write(raw.hex()+"\n");proc.stdin.flush()
        digest=bytes.fromhex(proc.stdout.readline().strip())
        assert len(digest)==32
        return digest
    rows=[]
    with ResearchJournal(":memory:",g,start,target,native,pow_limit=target) as miner:
        def mine(txs):
            parent=miner.chain.entries[miner.chain.tip]
            ts=parent.timestamp+60
            payload=encode_payload(sender,0,txs)
            for nonce in range(128):
                raw=ResearchHeader(parent.block_id,sha256(payload).digest(),target,ts,nonce).encode()
                digest=native(key,raw)
                if int.from_bytes(digest,"big")<=target:
                    entry=miner.accept(raw,payload,local_time=ts)
                    rows.append(dict(raw=raw.hex(),payload=payload.hex(),digest=digest.hex()))
                    return entry
            raise RuntimeError("lab nonce budget exhausted")
        for _ in range(24):
            parent=mine([])
            available=[(id,c) for id,c in parent.state.coins.items() if c.owner==sender and c.unlock_height<=parent.height+1]
            if available:break
        else:raise RuntimeError("no mature lab reward")
        source,coin=available[0]
        outputs=[[receiver,1]]
        if coin.atoms>1:outputs.append([sender,coin.atoms-1])
        tx=[source,outputs,sender_key.sign(spend_message(source,outputs,g)).hex()]
        before=balance_for(receiver,parent).spendable_next_block
        paid=mine([tx])
        with ResearchJournal(":memory:",g,start,target,native,pow_limit=target) as wallet:
            for row in rows:
                raw=bytes.fromhex(row["raw"]);payload=bytes.fromhex(row["payload"])
                wallet.accept(raw,payload,local_time=ResearchHeader.decode(raw).timestamp)
            tip=wallet.chain.entries[wallet.chain.tip]
            assert tip.block_id==paid.block_id
            assert balance_for(receiver,tip).spendable_next_block==before+1
            print(json.dumps(dict(genesis=g.hex(),target=str(target),key=key.hex(),rows=rows,package=json.dumps([tx],separators=(",",":")).encode().hex(),receiver=receiver,sender=sender,block=tip.block_id.hex(),height=tip.height,atoms=str(before+1))))
    proc.stdin.close()
    assert proc.wait(timeout=60)==0
