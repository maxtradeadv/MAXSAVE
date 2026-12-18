"""Local authenticated UTXO snapshot foundation; not a consensus checkpoint.

Only export independently validated journal state. Import verifies against the
local secret and explicit context; no startup replay bypass or network trust.
"""
import hashlib
import hmac
import json
from maxsave.ledger import Coin, LedgerState
from types import MappingProxyType

MAX_SNAPSHOT_BYTES=16*1024*1024
DOMAIN=b"MAXSAVE-local-chainstate-v1\x00"

def _context(genesis,tip,rules):
    if type(genesis) is not bytes or len(genesis)!=32 or type(tip) is not bytes or len(tip)!=32 or type(rules) is not bytes or len(rules)!=32:
        raise ValueError("invalid chainstate context")
    return DOMAIN+genesis+tip+rules

def _tag(secret,context,raw):
    if type(secret) is not bytes or len(secret)!=32:raise ValueError("invalid local secret")
    return hmac.digest(secret,context+raw,"sha256")

def ledger_bytes(entry):
    if entry.state is None:raise ValueError("no ledger state")
    state=entry.state
    raw=json.dumps([entry.height,str(state.issued),state.pending_miner,[
        [k,c.owner,str(c.atoms),c.unlock_height] for k,c in sorted(state.coins.items())
    ]],separators=(",",":"),ensure_ascii=True).encode("ascii")
    if len(raw)>MAX_SNAPSHOT_BYTES:raise ValueError("snapshot capacity")
    return raw

def encode_snapshot(entry,genesis,rules,secret):
    raw=ledger_bytes(entry)
    return raw,_tag(secret,_context(genesis,entry.block_id,rules),raw)

def decode_snapshot(raw,mac,*,genesis,tip,rules,secret,height):
    if type(raw) is not bytes or not 1<=len(raw)<=MAX_SNAPSHOT_BYTES or type(mac) is not bytes or len(mac)!=32:
        raise ValueError("invalid snapshot frame")
    if not hmac.compare_digest(mac,_tag(secret,_context(genesis,tip,rules),raw)):
        raise ValueError("snapshot authentication failed")
    return parse_verified_ledger(raw,genesis,height)

def parse_verified_ledger(raw,genesis,height):
    """Structural checks only. Caller must authenticate the entire container first."""
    if type(raw) is not bytes or not 1<=len(raw)<=MAX_SNAPSHOT_BYTES:
        raise ValueError("invalid ledger size")
    from maxsave.annual_emission import CAP
    from maxsave.signing import decode_hex
    from maxsave.versioned_spend import validate_owner
    from pow_chain_candidate import ONLINE_ANCHOR, ONLINE_WALLET_ACTIVATION_HEIGHT
    saved_height,issued,miner,rows=json.loads(raw)
    if type(saved_height) is not int or saved_height!=height or height<1:
        raise ValueError("snapshot height mismatch")
    def amount(value):
        if not isinstance(value,str) or not 1<=len(value)<=18 or not value.isascii() or not value.isdecimal():
            raise ValueError("invalid snapshot amount")
        n=int(value)
        if str(n)!=value or not 0<=n<=CAP:raise ValueError("invalid snapshot amount")
        return n
    issued=amount(issued)
    decode_hex(miner,32)
    hashed_owners = (
        genesis == ONLINE_ANCHOR and ONLINE_WALLET_ACTIVATION_HEIGHT is not None
        and height >= ONLINE_WALLET_ACTIVATION_HEIGHT
    )
    coins={}
    total=0
    if not isinstance(rows,list):raise ValueError("invalid snapshot rows")
    for ident,owner,atoms,unlock in rows:
        if not isinstance(ident,str) or not 1<=len(ident)<=128 or ident in coins:
            raise ValueError("invalid snapshot coin ID")
        if hashed_owners:
            validate_owner(owner)
        else:
            decode_hex(owner,32)
        n=amount(atoms)
        if not n or type(unlock) is not int or not 0<=unlock<=height+2:
            raise ValueError("invalid snapshot coin")
        coins[ident]=Coin(owner,n,unlock)
        total+=n
        if total>issued:raise ValueError("snapshot conservation")
    if total!=issued:raise ValueError("snapshot conservation")
    return LedgerState(issued,MappingProxyType(coins),miner)
