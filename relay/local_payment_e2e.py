"""Local HTTP integration: sender basket -> Workerd -> independent miner ledger.
Uses disposable keys and synthetic funded UTXOs; no production requests.
"""
import sys
import json
import tempfile
import urllib.request
from pathlib import Path
from dataclasses import dataclass
from hashlib import sha256
from maxsave.wallet import Wallet
from maxsave.ledger import Coin, LedgerState, _apply_transaction
from maxsave.online_payments import Basket
from maxsave.public_mempool import broadcast, fetch_packages, validated_packages

@dataclass(frozen=True)
class Tip:
    height: int
    state: LedgerState

def main():
    url=sys.argv[1]
    if not url.startswith("http://127.0.0.1:"):
        raise ValueError("local relay only")
    genesis=sha256(b"MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s").digest()
    sender,receiver,miner=Wallet.generate(),Wallet.generate(),Wallet.generate()
    coins={"a"*64+":reward":Coin(sender.address,10,1)}
    tip=Tip(10,LedgerState(10,coins,sender.address))
    def api(path,body=None):
        raw=None if body is None else json.dumps(body,separators=(",",":")).encode()
        req=urllib.request.Request(url.rstrip("/")+"/api/v2/"+path,data=raw,headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=10) as res:
            return json.loads(res.read(800000))
    with tempfile.TemporaryDirectory() as d:
        basket=Basket(Path(d)/"sender.sqlite3")
        job=basket.submit(sender,tip,receiver.address,10,"local-e2e",genesis)
        package=basket.pending()[0]
        assert job["state"]=="queued"
        ident=broadcast(api,package,genesis)
        assert broadcast(api,package,genesis)==ident
        remote=fetch_packages(api,genesis)
        selected=validated_packages(tip,remote,genesis,miner.address)
        assert selected==package
        updated=dict(coins)
        for tx in selected:
            _apply_transaction(updated,tx,11,genesis)
        assert sum(c.atoms for c in updated.values() if c.owner==sender.address)==0
        assert sum(c.atoms for c in updated.values() if c.owner==receiver.address)==10
        assert validated_packages(Tip(11,LedgerState(10,updated,miner.address)),remote,genesis,miner.address)==[]
        assert Basket(Path(d)/"sender.sqlite3").pending()==[package]
        print("PASS: local HTTP relay, signed full-balance payment, duplicate and replay protection")
if __name__=="__main__":
    main()
