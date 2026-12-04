import unittest
from dataclasses import dataclass
from maxsave.wallet import Wallet
from maxsave.ledger import Coin, LedgerState, _apply_transaction
from maxsave.online_payments import prepare_package
from maxsave.public_mempool import validated_packages, package_id, package_bytes

@dataclass(frozen=True)
class Tip:
    height: int
    state: LedgerState

class PublicMempoolTests(unittest.TestCase):
    def test_atomic_full_balance_and_conflicts(self):
        sender, recipient = Wallet.generate(), Wallet.generate()
        genesis = bytes.fromhex("ab"*32)
        coins = {f"{i:064x}:reward": Coin(sender.address, 1, 1) for i in range(257)}
        tip = Tip(10, LedgerState(257, coins, sender.address))
        package = prepare_package(sender, tip, recipient.address, 257, genesis)
        conflict = prepare_package(sender, tip, recipient.address, 1, genesis)
        self.assertGreater(len(package), 1)
        self.assertEqual(validated_packages(tip, [package, package, conflict], genesis, sender.address), package)
        self.assertEqual(validated_packages(tip, [package], bytes(32), sender.address), [])
        self.assertEqual(len(tip.state.coins), 257)
        result = dict(coins)
        for tx in package:
            _apply_transaction(result, tx, 11, genesis)
        self.assertEqual(sum(c.atoms for c in result.values() if c.owner == recipient.address), 257)
        self.assertEqual(sum(c.atoms for c in result.values() if c.owner == sender.address), 0)
        self.assertEqual(validated_packages(Tip(11, LedgerState(257, result, sender.address)), [package], genesis, sender.address), [])
        self.assertEqual(validated_packages(tip, [package + [None]], genesis, sender.address), [])
    def test_bounds(self):
        for invalid in ([], [None]*257, ["x"*65537]):
            with self.assertRaises(ValueError):
                package_bytes(invalid)
        self.assertEqual(package_id([[1]]), package_id([[1]]))

    def test_transport_roundtrip_and_tampering(self):
        import base64
        from maxsave.public_mempool import broadcast, fetch_packages
        genesis = bytes.fromhex("ab"*32)
        package = [["input", [["owner", 1]], "signature"]]
        raw = package_bytes(package)
        ident = package_id(package)
        encoded = base64.b64encode(raw).decode("ascii")
        def api(path, body=None):
            if body is not None:
                self.assertEqual(path, "mempool")
                self.assertEqual(body["genesis"], genesis.hex())
                self.assertEqual(body["data"], encoded)
                return {"cached": True, "id": ident}
            return {"genesis": genesis.hex(), "packages": [
                {"seq": 1, "id": ident, "data": encoded},
                {"seq": 2, "id": "0"*64, "data": encoded},
            ] if path.endswith("=0") else []}
        self.assertEqual(broadcast(api, package, genesis), ident)
        self.assertEqual(fetch_packages(api, genesis), [package])
        with self.assertRaises(ValueError):
            broadcast(lambda *a: {"cached": True, "id": "bad"}, package, genesis)
        with self.assertRaises(ValueError):
            fetch_packages(lambda *a: {"genesis": "bad", "packages": []}, genesis)

    def test_remote_payment_and_reorg_without_local_miner(self):
        import tempfile, sqlite3
        from pathlib import Path
        from types import SimpleNamespace
        from maxsave.online_payments import Basket
        from maxsave.public_mempool import broadcast, fetch_packages
        from maxsave.online_history import incoming_history
        from maxsave.ledger import encode_payload
        sender, receiver = Wallet.generate(), Wallet.generate()
        genesis = bytes.fromhex("ab"*32)
        root, block = bytes(32), bytes.fromhex("01"*32)
        coins = {"a"*64+":reward": Coin(sender.address, 10, 1)}
        parent = SimpleNamespace(height=10,state=LedgerState(10,coins,sender.address))
        # Basket uses dataclasses.replace, so sign against the existing Tip fixture.
        with tempfile.TemporaryDirectory() as d:
            basket=Basket(Path(d)/"sender.sqlite3")
            job=basket.submit(sender,Tip(10,parent.state),receiver.address,3,"remote",genesis)
            wire=[]
            def api(path,body=None):
                if body is not None:
                    import base64, hashlib
                    ident=hashlib.sha256(base64.b64decode(body["data"])).hexdigest()
                    wire.append(dict(seq=1,id=ident,data=body["data"]))
                    return dict(cached=True,id=ident)
                return dict(genesis=genesis.hex(),packages=wire if path.endswith("=0") else [])
            broadcast(api,basket.pending()[0],genesis)
            selected=validated_packages(parent,fetch_packages(api,genesis),genesis,receiver.address)
            self.assertTrue(selected)
            updated=dict(coins)
            for tx in selected:_apply_transaction(updated,tx,11,genesis)
            entry=SimpleNamespace(height=11,parent=root,timestamp=1795564900,state=LedgerState(10,updated,receiver.address))
            chain=SimpleNamespace(entries={root:parent,block:entry},tip=block)
            chain.active_path=lambda: (block,) if chain.tip==block else ()
            db=sqlite3.connect(":memory:")
            try:
                db.execute("CREATE TABLE lab_blocks (block_id BLOB, payload BLOB)")
                db.execute("INSERT INTO lab_blocks VALUES (?,?)",(block,encode_payload(receiver.address,0,selected)))
                journal=SimpleNamespace(db=db)
                self.assertEqual(basket.reconcile(sender.address,chain,journal,genesis)[0][0]["state"],"succeeded")
                self.assertEqual(incoming_history(sender.address,chain,journal,genesis),[])
                incoming=incoming_history(receiver.address,chain,journal,genesis)[0]
                self.assertEqual(incoming["atoms"],"3")
                self.assertEqual(incoming["senders"],[sender.address])
                chain.tip=root
                self.assertEqual(incoming_history(receiver.address,chain,journal,genesis),[])
                recovered=basket.reconcile(sender.address,chain,journal,genesis)[0][0]
                self.assertEqual(recovered["state"],"queued")
                self.assertEqual(recovered["txid"],job["txid"])
                self.assertNotIn("block",recovered)
                self.assertEqual(Basket(Path(d)/"sender.sqlite3").pending(),[selected])
            finally:
                db.close()

    def test_reorg_conflicting_reservations_are_not_both_revived(self):
        import tempfile, sqlite3, json
        from pathlib import Path
        from types import SimpleNamespace
        from maxsave.online_payments import Basket, connection, txid
        sender, receiver = Wallet.generate(), Wallet.generate()
        genesis = bytes.fromhex("ab"*32)
        tip = Tip(10, LedgerState(10, {"a"*64+":reward": Coin(sender.address,10,1)},sender.address))
        with tempfile.TemporaryDirectory() as d:
            basket=Basket(Path(d)/"basket.sqlite3")
            first=basket.submit(sender,tip,receiver.address,3,"first",genesis)
            first["state"]="succeeded"
            basket.update(first)
            second=basket.submit(sender,tip,receiver.address,4,"second",genesis)
            second["state"]="succeeded"
            basket.update(second)
            chain=SimpleNamespace(entries={genesis:tip},tip=genesis,active_path=lambda: ())
            db=sqlite3.connect(":memory:")
            try:
                db.execute("CREATE TABLE lab_blocks (block_id BLOB, payload BLOB)")
                for _ in range(2):
                    rows=basket.reconcile(sender.address,chain,SimpleNamespace(db=db),genesis)
                    self.assertEqual([job["state"] for job,_ in rows],["queued","reorged"])
                    self.assertEqual(sum(int(job["atoms"]) for job,_ in rows if job["state"]=="queued"),3)
                    self.assertEqual(len(basket.pending()),1)
                self.assertEqual(len(Basket(Path(d)/"basket.sqlite3").pending()),1)
            finally:
                db.close()
