"""Incoming payment history derived only from verified active-chain entries."""
from datetime import datetime, timezone
from .ledger import _payload, _apply_transaction
from .versioned_spend import transaction_fields, transaction_id

def incoming_history(address, chain, journal, genesis, limit=200):
    return _incoming_blocks(address,chain,journal,genesis,reversed(chain.active_path()),limit)

def _incoming_blocks(address,chain,journal,genesis,blocks,limit):
    rows = []
    apply_transaction = getattr(chain, "validate_mempool_transaction", _apply_transaction)
    for bid in blocks:
        raw = journal.db.execute("SELECT payload FROM lab_blocks WHERE block_id=?", (bid,)).fetchone()[0]
        transactions=_payload(raw)[2]
        if not transactions:continue
        entry = chain.entries[bid]
        parent = chain.entries[entry.parent]
        coins = dict(parent.state.coins) if parent.state else {}
        block_rows = []
        for tx in transactions:
            inputs, outputs, _ = transaction_fields(tx)
            if isinstance(inputs, str):
                inputs = [inputs]
            own_spent = sum(coins[i].atoms for i in inputs if coins[i].owner == address)
            own_received = sum(amount for owner, amount in outputs if owner == address)
            net = own_received - own_spent
            if net > 0:
                block_rows.append(dict(atoms=str(net), txid=transaction_id(tx, genesis),
                    senders=sorted({coins[i].owner for i in inputs} - {address}),
                    height=entry.height, block=bid.hex(),
                    received_at=datetime.fromtimestamp(entry.timestamp, timezone.utc).isoformat()))
            apply_transaction(coins, tx, entry.height, genesis)
        rows.extend(reversed(block_rows))
        if len(rows) >= limit:
            break
    return rows[:limit]


class IncrementalHistory:
    """Session-only cache. Rebuild on reorg, journal reopen or identity change."""
    def __init__(self):
        self.chain=None
        self.key=None
        self.tip=None
        self.rows=[]

    def refresh(self,address,chain,journal,genesis,limit=200):
        key=(address,genesis,limit)
        if self.chain is chain and self.key==key and self.tip==chain.tip:
            return [dict(row) for row in self.rows]
        indexed=hasattr(chain,"_header_entry") and hasattr(chain,"anchor_id")
        old=self.tip if indexed and self.chain is chain and self.key==key else None
        suffix=[]
        current=chain.tip
        # Walk metadata only; avoid building the complete active path on append.
        while old is not None and current!=old and current!=chain.anchor_id:
            suffix.append(current)
            current=chain._header_entry(current).parent
        if old is not None and current==old:
            rows=_incoming_blocks(address,chain,journal,genesis,suffix,limit)
            rows=(rows+self.rows)[:limit]
        else:
            rows=incoming_history(address,chain,journal,genesis,limit)
        self.chain,self.key,self.tip,self.rows=chain,key,chain.tip,rows
        return [dict(row) for row in rows]
