"""Ephemeral keys and synthetic coins. No network or existing wallet access."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exchange import observe, reconcile
from hashlib import sha256
import json
from tempfile import TemporaryDirectory
from maxsave.ledger import Coin, LedgerState, encode_payload
from maxsave.online_payments import Basket
from maxsave.pq_wallet import SpendWallet, _key_type
from maxsave.wallet import Wallet
from maxsave.versioned_spend import apply_versioned_transaction
from pow_chain_candidate import Entry

DOMAIN = sha256(b"MAXSAVE exchange offline exercise v1").digest()


def exercise():
    sender = SpendWallet(_key_type().generate())
    receiver = Wallet.generate()
    coins = {"a"*64 + ":reward": Coin(sender.address, 100000000, 1)}
    parent = Entry(b'p'*32, DOMAIN, 1, 1, 1, 1, LedgerState(100000000, coins, receiver.address))
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "basket.sqlite3"
        def queue(amount):
            return Basket(path).submit(sender, parent, receiver.address, amount,
                                       "demo-001", DOMAIN, activation_height=2)
        job = queue(25000000)
        if queue(25000000) != job or len(Basket(path).pending()) != 1:
            raise RuntimeError("duplicate withdrawal")
        try:
            queue(25000001)
        except ValueError:
            pass
        else:
            raise RuntimeError("request conflict accepted")
        package = Basket(path).pending()[0]
        working = dict(coins)
        for tx in package:
            apply_versioned_transaction(working, tx, 2, DOMAIN, 2)
        if sum(c.atoms for c in working.values() if c.owner == receiver.address) != 25000000:
            raise RuntimeError("wrong amount")
        empty = encode_payload(receiver.address, 0, [])
        paid = encode_payload(receiver.address, 0, package)
        def view(payloads):
            return observe([(bytes([i])*32, data) for i,data in payloads],
                           [receiver.address], 2, DOMAIN)
        first = view([(1,empty),(2,paid)])
        second = view([(1,empty),(2,paid),(3,empty)])
        fork = view([(1,empty),(4,empty),(5,empty),(6,empty)])
        key = next(iter(first["outputs"]))
        if key.split(":")[1] != job["txid"]:
            raise RuntimeError("txid mismatch")
        return dict(mode="offline_simulation", atoms=first["outputs"][key]["atoms"],
                    stages=[first["outputs"][key]["status"], reconcile(first, second)[key],
                            reconcile(second, fork)[key]], queued_once=True, broadcast=False)


if __name__ == "__main__":
    print(json.dumps(exercise()))
