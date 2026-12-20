"""Off-chain comparison of locally validated UTXO sets. No fork-choice input."""
from hashlib import sha256
from chainstate_snapshot import ledger_bytes

DOMAIN = b"MAXSAVE/state-comparison/v1\0"


def commitment(chain):
    tip = chain.entries[chain.tip]
    if len(chain.anchor_id) != 32 or len(chain.tip) != 32 or tip.height < 1:
        raise ValueError("invalid ledger context")
    return sha256(DOMAIN + chain.anchor_id + chain.tip + ledger_bytes(tip)).hexdigest()
