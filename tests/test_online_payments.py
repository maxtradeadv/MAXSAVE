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
