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
