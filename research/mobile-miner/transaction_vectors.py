"""Deterministic signed transaction vectors, isolated from the live chain."""
import json,sys
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"engine-v2"))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from maxsave.ledger import Coin,_apply_transaction,spend_message,encode_payload
from pow_chain_candidate import ONLINE_ANCHOR
from maxsave.annual_emission import CAP
a=Ed25519PrivateKey.from_private_bytes(bytes([1])*32)
b=Ed25519PrivateKey.from_private_bytes(bytes([2])*32)
owner=a.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
recipient=b.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
ids=["11"*32+":reward","22"*32+":reward"]
amount=9007199254740993
initial={ids[0]:Coin(owner,amount,10),ids[1]:Coin(recipient,100,10)}
assert amount+100<CAP
def signed(inputs,outputs,keys):
    msg=spend_message(inputs,outputs,ONLINE_ANCHOR)
    sigs=[k.sign(msg).hex() for k in keys]
    return [inputs,outputs,sigs if isinstance(inputs,list) else sigs[0]]
one=signed(ids[0],[[recipient,amount]],[a])
multi=signed(ids,[[owner,amount+100]],[a,b])
bad=signed(ids[0],[[recipient,amount]],[b])
unbalanced=signed(ids[0],[[recipient,amount+1]],[a])
dupe=signed([ids[0],ids[0]],[[recipient,amount*2]],[a,a])
def serialize(coins):
    return sorted([[id,c.owner,str(c.atoms),c.unlock_height] for id,c in coins.items()])
cases=[]
for name,txs,height in [
    ("single",[one],10),("multi",[multi],10),("immature",[one],9),
    ("wrong-signature",[bad],10),("unbalanced",[unbalanced],10),
    ("duplicate-input",[dupe],10),("double-spend",[one,one],10),
    ("wrong-genesis",[[ids[0],[[recipient,amount]],a.sign(spend_message(ids[0],[[recipient,amount]],bytes(32))).hex()]],10),
]:
    coins=dict(initial)
    try:
        for tx in txs:_apply_transaction(coins,tx,height,ONLINE_ANCHOR)
        expected=serialize(coins)
    except ValueError:expected=None
    cases.append(dict(name=name,height=height,payload=encode_payload(owner,0,txs).hex(),expected=expected))
print(json.dumps(dict(genesis=ONLINE_ANCHOR.hex(),initial=serialize(initial),issued=str(amount+100),owner=owner,cases=cases)))
