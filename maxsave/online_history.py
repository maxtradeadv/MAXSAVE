"""Incoming payment history derived only from verified active-chain entries."""
from datetime import datetime, timezone
from .ledger import _payload, _apply_transaction
from .online_payments import txid

def incoming_history(address, chain, journal, genesis, limit=200):
    rows = []
    for bid in reversed(chain.active_path()):
        entry = chain.entries[bid]
        parent = chain.entries[entry.parent]
        coins = dict(parent.state.coins) if parent.state else {}
        raw = journal.db.execute("SELECT payload FROM lab_blocks WHERE block_id=?", (bid,)).fetchone()[0]
        block_rows = []
        for tx in _payload(raw)[2]:
            inputs = [tx[0]] if isinstance(tx[0], str) else tx[0]
            own_spent = sum(coins[i].atoms for i in inputs if coins[i].owner == address)
            own_received = sum(amount for owner, amount in tx[1] if owner == address)
            net = own_received - own_spent
            if net > 0:
                block_rows.append(dict(atoms=str(net), txid=txid(tx, genesis),
                    height=entry.height, block=bid.hex(),
                    received_at=datetime.fromtimestamp(entry.timestamp, timezone.utc).isoformat()))
            _apply_transaction(coins, tx, entry.height, genesis)
        rows.extend(reversed(block_rows))
        if len(rows) >= limit:
            break
    return rows[:limit]
