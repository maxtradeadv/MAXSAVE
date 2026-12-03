import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from maxsave.core import Entry
from maxsave.ledger import CAP, Coin, LedgerChain, LedgerState, encode_payload, spend_message
from maxsave.network import NETWORKS
from test_core import candidate


def connect(chain, parent, miner, tier=0, transactions=()):
    block = candidate(parent, encode_payload(miner, tier, transactions))
    return chain.add(block), block


def owner(key):
    return key.public_key().public_bytes_raw().hex()


def signed_spend(key, input_id, outputs):
    signature = key.sign(spend_message(input_id, outputs)).hex()
    return [input_id, outputs, signature]


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.alice = Ed25519PrivateKey.generate()
        self.alice_owner = owner(self.alice)
        self.bob = Ed25519PrivateKey.generate()
        self.bob_owner = owner(self.bob)
        self.carol = owner(Ed25519PrivateKey.generate())
        self.dan = owner(Ed25519PrivateKey.generate())
        self.chain = LedgerChain()
        root = self.chain.tip_id
        self.first, self.first_block = connect(self.chain, root, self.alice_owner, 4)
        self.assertEqual(self.chain.tip.state.issued, 0)
        self.source, self.source_block = connect(self.chain, self.first, self.bob_owner, 4)
        self.reward = f"{self.source.hex()}:reward"
        self.amount = self.chain.tip.state.issued
        self.assertGreater(self.amount, 0)
        self.assertLess(self.amount, CAP)
        self.assertEqual(self.chain.tip.state.coins[self.reward],
                         Coin(self.alice_owner, self.amount, 4))

    def test_genesis_has_no_allocation_and_rewards_follow_the_prior_miner(self):
        for network in ("local", "testnet"):
            genesis = NETWORKS[network]
            for first_miner, next_miner in (
                (self.alice_owner, self.bob_owner),
                (self.bob_owner, self.alice_owner),
            ):
                with self.subTest(network=network, first_miner=first_miner):
                    chain = LedgerChain(genesis=genesis)
                    self.assertEqual(chain.tip.height, 0)
                    self.assertIsNone(chain.tip.state)
                    first, _ = connect(chain, chain.tip_id, first_miner, tier=4)
                    self.assertEqual(chain.tip.state.issued, 0)
                    self.assertFalse(chain.tip.state.coins)

                    connect(chain, first, next_miner, tier=4)
                    state = chain.tip.state
                    self.assertEqual(state.issued, self.amount)
                    self.assertEqual(list(state.coins.values()), [Coin(first_miner, self.amount, 4)])

    def test_maturity_conservation_and_double_spend(self):
        spend = signed_spend(self.alice, self.reward,
                             [[self.carol, self.amount - 1], [self.dan, 1]])
        with self.assertRaisesRegex(ValueError, "immature"):
            connect(self.chain, self.source, self.bob_owner, transactions=[spend])
        third, _ = connect(self.chain, self.source, self.bob_owner)
        for transactions, message in (
            ([spend, spend], "spent"),
            ([signed_spend(self.alice, self.reward, [[self.carol, self.amount + 1]])], "equal"),
            ([signed_spend(self.alice, self.reward, [[self.carol, True]])], "amount"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                connect(self.chain, third, self.bob_owner, transactions=transactions)
            self.assertEqual(self.chain.tip_id, third)
            self.assertIn(self.reward, self.chain.tip.state.coins)
        mined, _ = connect(self.chain, third, self.bob_owner, transactions=[spend])
        state = self.chain.tip.state
        self.assertNotIn(self.reward, state.coins)
        self.assertEqual(state.issued, self.amount)
        self.assertCountEqual(state.coins.values(),
                              [Coin(self.carol, self.amount - 1, 4), Coin(self.dan, 1, 4)])
        with self.assertRaisesRegex(ValueError, "spent"):
            connect(self.chain, mined, self.bob_owner, transactions=[spend])

    def test_rejects_wrong_key_tampering_and_wrong_domain(self):
        third, _ = connect(self.chain, self.source, self.bob_owner)
        outputs = [[self.carol, self.amount]]
        spend = signed_spend(self.alice, self.reward, outputs)
        message = spend_message(self.reward, outputs)
        for invalid in (
            signed_spend(self.bob, self.reward, outputs),
            [self.reward, [[self.dan, self.amount]], spend[2]],
            [self.reward, outputs, self.alice.sign(b"wrong-domain" + message).hex()],
            [self.reward, outputs, spend[2].upper()],
            [self.reward, outputs, ""],
            spend[:2],
        ):
            with self.subTest(spend=invalid), self.assertRaises(ValueError):
                connect(self.chain, third, self.bob_owner, transactions=[invalid])
            self.assertEqual(self.chain.tip_id, third)
            self.assertIn(self.reward, self.chain.tip.state.coins)

    def test_reorg_matches_replay_and_rejects_orphan_spend(self):
        third, _ = connect(self.chain, self.source, self.bob_owner)
        spend = signed_spend(self.alice, self.reward, [[self.carol, self.amount]])
        old, _ = connect(self.chain, third, self.bob_owner, transactions=[spend])
        replay = LedgerChain()
        replay.add(self.first_block)
        parent = self.first
        for tier in (1, 0, 0, 0):
            parent, block = connect(self.chain, parent, self.dan, tier)
            replay.add(block)
        self.assertEqual(self.chain.tip_id, replay.tip_id)
        self.assertNotEqual(self.chain.tip_id, old)
        self.assertEqual(self.chain.tip.state, replay.tip.state)
        self.assertLess(self.chain.tip.state.issued, self.amount)
        self.assertEqual([coin.owner for coin in self.chain.tip.state.coins.values()],
                         [self.alice_owner])
        with self.assertRaisesRegex(ValueError, "spent"):
            connect(self.chain, parent, self.dan, transactions=[spend])

    def test_near_cap_clips_settlement_and_preserves_input_state(self):
        state = LedgerState(CAP - 1, {}, self.alice_owner)
        parent = Entry(self.source_block, 2, 32, state)
        block = candidate(self.source, encode_payload(self.bob_owner, 4, []))
        result = self.chain._next_state(parent, block, block.header.block_id)
        self.assertEqual(result.issued, CAP)
        self.assertEqual(list(result.coins.values()), [Coin(self.alice_owner, 1, 5)])
        self.assertEqual(state.coins, {})

        capped_parent = Entry(block, 3, 48, result)
        next_block = candidate(block.header.block_id, encode_payload(self.carol, 4, []))
        capped = self.chain._next_state(capped_parent, next_block, next_block.header.block_id)
        self.assertEqual(capped.issued, CAP)
        self.assertEqual(capped.coins, result.coins)
        with self.assertRaises(TypeError):
            result.coins["new"] = Coin(self.bob_owner, 1, 5)

    def test_noncanonical_payload_and_invalid_tier(self):
        valid = encode_payload(self.bob_owner, 0, [])
        for payload in (valid.replace(b",", b", "), encode_payload(self.bob_owner, True, []),
                        encode_payload(self.bob_owner, 5, []), encode_payload("Bob", 0, [])):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.chain.add(candidate(self.source, payload))
            self.assertEqual(self.chain.tip_id, self.source)


if __name__ == "__main__":
    unittest.main()
