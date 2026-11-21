import unittest

from maxsave.ledger import Coin, LedgerState
from maxsave.core import Entry, GENESIS
from maxsave.miner import mine_on_tip
from maxsave.peer import LocalPeer
from maxsave.wallet import Balance, Wallet


class WalletTests(unittest.TestCase):
    def test_mine_transfer_and_verify_balance_on_second_peer(self):
        sender, recipient = Wallet.generate(), Wallet.generate()
        source, receiver = LocalPeer(), LocalPeer()
        self.assertEqual(sender.balance(source.tip), Balance(0, 0))
        mine_on_tip(source, sender.address)
        mine_on_tip(source, sender.address, tier=1)
        amount = source.tip.state.issued
        self.assertEqual(sender.balance(source.tip), Balance(0, amount))
        with self.assertRaisesRegex(ValueError, "no single spendable output"):
            sender.transfer(source.tip, recipient.address, 1)
        mine_on_tip(source, sender.address)
        self.assertEqual(sender.balance(source.tip), Balance(amount, 0))
        transfer = sender.transfer(source.tip, recipient.address, 1)
        mine_on_tip(source, sender.address, transactions=[transfer])
        with receiver.listen() as port:
            self.assertEqual(source.send_active_branch(port), 4)
        self.assertEqual(receiver.tip, source.tip)
        self.assertEqual(recipient.balance(receiver.tip), Balance(1, 0))
        self.assertEqual(sender.balance(receiver.tip), Balance(amount - 1, 0))
        self.assertEqual(receiver.tip.state.issued, amount)

    def test_selects_smallest_sufficient_coin_and_omits_zero_change(self):
        wallet, recipient = Wallet.generate(), Wallet.generate()
        coins = {
            "large": Coin(wallet.address, 10, 3),
            "z": Coin(wallet.address, 6, 3),
            "a": Coin(wallet.address, 6, 3),
            "immature": Coin(wallet.address, 5, 4),
            "foreign": Coin(recipient.address, 4, 3),
        }
        tip = Entry(GENESIS, 2, 0, LedgerState(31, coins, wallet.address))
        self.assertEqual(wallet.balance(tip), Balance(22, 5))
        selected, outputs, _ = wallet.transfer(tip, recipient.address, 6)
        self.assertEqual(selected, "a")
        self.assertEqual(outputs, [[recipient.address, 6]])
        with self.assertRaisesRegex(ValueError, "no single spendable output"):
            wallet.transfer(tip, recipient.address, 11)

    def test_rejects_invalid_recipient_and_amounts(self):
        wallet = Wallet.generate()
        tip = LocalPeer().tip
        for address, amount in (("invalid", 1), (wallet.address, -1),
                                (wallet.address, 0), (wallet.address, True)):
            with self.subTest(address=address, amount=amount), self.assertRaises(ValueError):
                wallet.transfer(tip, address, amount)


if __name__ == "__main__":
    unittest.main()
