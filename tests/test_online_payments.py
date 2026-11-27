import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from dataclasses import dataclass
from maxsave.wallet import Wallet
from maxsave.ledger import Coin, LedgerState, _apply_transaction
from maxsave.online_payments import Basket, select_packages
from maxsave.wallet_ui import InsufficientSpendableBalance

@dataclass(frozen=True)
class Tip:
    height: int
    state: LedgerState

class OnlinePaymentsTest(unittest.TestCase):
    def test_full_balance_and_overdraw_and_restart(self):
        sender,recipient=Wallet.generate(),Wallet.generate()
        genesis=bytes.fromhex("ab"*32)
        coins={f"{i:064x}:reward":Coin(sender.address,1,1) for i in range(257)}
        tip=Tip(10,LedgerState(257,coins,sender.address))
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"basket.sqlite3"
            basket=Basket(path)
            with self.assertRaises(InsufficientSpendableBalance):
                basket.submit(sender,tip,recipient.address,258,"over",genesis)
            self.assertEqual(basket.pending(),[])
            job=basket.submit(sender,tip,recipient.address,257,"full",genesis)
            self.assertEqual(job["state"],"queued")
            basket=Basket(path)
            self.assertEqual(basket.submit(sender,tip,recipient.address,257,"full",genesis),job)
            with self.assertRaises(ValueError):
                basket.submit(sender,tip,recipient.address,1,"other",genesis)
            selected=select_packages(tip,basket.pending(),genesis,sender.address)
            self.assertGreater(len(selected),1)
            result=dict(coins)
            for tx in selected:_apply_transaction(result,tx,11,genesis)
            self.assertEqual(sum(c.atoms for c in result.values() if c.owner==sender.address),0)
            self.assertEqual(sum(c.atoms for c in result.values() if c.owner==recipient.address),257)
            self.assertEqual(select_packages(Tip(11,LedgerState(257,result,sender.address)),basket.pending(),genesis,sender.address),[])

    def test_failed_payment_never_requeues_but_late_confirmation_is_visible(self):
        import sqlite3
        from maxsave.ledger import encode_payload
        sender,recipient=Wallet.generate(),Wallet.generate()
        genesis=b"g"*32
        block=b"b"*32
        coins={"a"*64+":reward":Coin(sender.address,10,1)}
        funded=Tip(10,LedgerState(10,coins,sender.address))
        empty=Tip(10,LedgerState(0,{},sender.address))
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"basket"
            basket=Basket(path)
            basket.submit(sender,funded,recipient.address,3,"original",genesis)
            package=basket.pending()[0]
            chain=SimpleNamespace(entries={genesis:empty},tip=genesis,active_path=lambda:())
            db=sqlite3.connect(":memory:")
            try:
                db.execute("CREATE TABLE lab_blocks (block_id BLOB, payload BLOB)")
                journal=SimpleNamespace(db=db)
                self.assertEqual(basket.reconcile(sender.address,chain,journal,genesis)[0][0]["state"],"failed")
                chain.entries[genesis]=funded
                basket=Basket(path)
                self.assertEqual(basket.reconcile(sender.address,chain,journal,genesis)[0][0]["state"],"failed")
                self.assertEqual(basket.pending(),[])
                self.assertEqual(basket.submit(sender,funded,recipient.address,3,"original",genesis)["state"],"failed")
                result=dict(coins)
                for tx in package:_apply_transaction(result,tx,11,genesis)
                chain.entries[block]=Tip(11,LedgerState(10,result,recipient.address))
                chain.tip=block
                chain.active_path=lambda:(block,)
                db.execute("INSERT INTO lab_blocks VALUES (?,?)",(block,encode_payload(recipient.address,0,package)))
                self.assertEqual(basket.reconcile(sender.address,chain,journal,genesis)[0][0]["state"],"succeeded")
            finally:db.close()
