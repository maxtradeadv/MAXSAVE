import unittest

from maxsave.core import Entry
from maxsave.ledger import CAP, Coin, LedgerChain, LedgerState, encode_payload
from test_core import candidate


def connect(chain, parent, miner, tier=0, transactions=()):
    block = candidate(parent, encode_payload(miner, tier, transactions))
    return chain.add(block), block


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.chain = LedgerChain()
        self.root = self.chain.tip_id
        self.first, self.first_block = connect(self.chain, self.root, "Alice", 4)
        self.assertEqual(self.chain.tip.state.issued, 0)
        self.source, self.source_block = connect(self.chain, self.first, "Bob", 4)
        self.reward = f"{self.source.hex()}:reward"
        self.amount = self.chain.tip.state.issued
        self.assertGreater(self.amount, 0)
        self.assertLess(self.amount, CAP)
        self.assertEqual(self.chain.tip.state.coins[self.reward], Coin("Alice", self.amount, 4))

    def test_maturity_conservation_and_double_spend(self):
        spend = [self.reward, [["Carol", self.amount - 1], ["Dan", 1]]]
        with self.assertRaisesRegex(ValueError, "immature"):
            connect(self.chain, self.source, "Bob", transactions=[spend])
        third, _ = connect(self.chain, self.source, "Bob")
        for transactions, message in (
            ([spend, spend], "spent"),
            ([[self.reward, [["Carol", self.amount + 1]]]], "equal"),
            ([[self.reward, [["Carol", True]]]], "amount"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                connect(self.chain, third, "Bob", transactions=transactions)
            self.assertEqual(self.chain.tip_id, third)
            self.assertIn(self.reward, self.chain.tip.state.coins)
        connect(self.chain, third, "Bob", transactions=[spend])
        state = self.chain.tip.state
        self.assertNotIn(self.reward, state.coins)
        self.assertEqual(state.issued, self.amount)
        self.assertCountEqual(state.coins.values(),
                              [Coin("Carol", self.amount - 1, 4), Coin("Dan", 1, 4)])

    def test_reorg_matches_replay_and_rejects_orphan_spend(self):
        third, _ = connect(self.chain, self.source, "Bob")
        spend = [self.reward, [["Carol", self.amount]]]
        old, _ = connect(self.chain, third, "Bob", transactions=[spend])
        replay = LedgerChain()
        replay.add(self.first_block)
        parent = self.first
        for miner, tier in (("Eve", 1), ("Eve", 0), ("Eve", 0), ("Eve", 0)):
            parent, block = connect(self.chain, parent, miner, tier)
            replay.add(block)
        self.assertEqual(self.chain.tip_id, replay.tip_id)
        self.assertNotEqual(self.chain.tip_id, old)
        self.assertEqual(self.chain.tip.state, replay.tip.state)
        self.assertLess(self.chain.tip.state.issued, self.amount)
        self.assertEqual([coin.owner for coin in self.chain.tip.state.coins.values()], ["Alice"])
        with self.assertRaisesRegex(ValueError, "spent"):
            connect(self.chain, parent, "Eve", transactions=[spend])

    def test_near_cap_clips_settlement_and_preserves_input_state(self):
        state = LedgerState(CAP - 1, {}, "Alice")
        parent = Entry(self.source_block, 2, 32, state)
        block = candidate(self.source, encode_payload("Bob", 4, []))
        result = self.chain._next_state(parent, block, block.header.block_id)
        self.assertEqual(result.issued, CAP)
        self.assertEqual(list(result.coins.values()), [Coin("Alice", 1, 5)])
        self.assertEqual(state.coins, {})
        with self.assertRaises(TypeError):
            result.coins["new"] = Coin("Bob", 1, 5)

    def test_noncanonical_payload_and_invalid_tier(self):
        for payload in (b'["Bob", 0, []]', b'["Bob",true,[]]', b'["Bob",5,[]]'):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.chain.add(candidate(self.source, payload))
            self.assertEqual(self.chain.tip_id, self.source)


if __name__ == "__main__":
    unittest.main()
