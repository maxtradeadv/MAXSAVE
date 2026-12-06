from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

from replay_online import GENESIS, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT, IndexedConsensusChain
from maxsave.hashed_address import ED25519, ML_DSA_65, encode_address
from maxsave.hashed_spend import signing_message
from maxsave.ledger import Coin, LedgerState, encode_payload
from maxsave.online_payments import Basket
from maxsave.public_mempool import validated_packages
from maxsave.pq_wallet import SpendWallet
from maxsave.wallet import FragmentedBalance, Wallet
from maxsave.versioned_spend import VERSION, apply_v2, encode_unsigned
from pow_chain_candidate import Entry


class OnlineActivationTests(unittest.TestCase):
    def test_online_block_and_mempool_use_the_same_activation_boundary(self):
        chain = IndexedConsensusChain(GENESIS, GENESIS_TIME, INITIAL_TARGET,
                                      lambda key, raw: bytes(32), pow_limit=POW_LIMIT)
        legacy_key = Ed25519PrivateKey.generate()
        legacy_owner = legacy_key.public_key().public_bytes_raw().hex()
        public = MLDSA65PrivateKey.generate().public_key().public_bytes_raw()
        recipient = encode_address(ML_DSA_65, public)
        source = "01" * 32 + ":reward"
        outputs = [[recipient, 42]]
        signature = legacy_key.sign(signing_message(GENESIS, ED25519, encode_unsigned(source, outputs))).hex()
        transaction = [VERSION, [source, outputs, signature]]
        payload = encode_payload(legacy_owner, 0, [transaction])
        state = LedgerState(0, {source: Coin(legacy_owner, 42, 1)}, legacy_owner)
        block_id = sha256(payload).digest()

        def parent_at(height):
            # The production reward path sees an elapsed time of zero in this fixture.
            return Entry(b"p" * 32, GENESIS, height, GENESIS_TIME, INITIAL_TARGET, 1, state)

        def select(parent):
            return validated_packages(
                parent, [[transaction]], GENESIS, legacy_owner,
                apply_transaction=chain.validate_mempool_transaction,
            )

        with patch.object(chain, "settled_reward", return_value=("-", 0, 0)):
            with self.assertRaisesRegex(ValueError, "inactive"):
                chain.next_state(parent_at(99), payload, block_id)
            self.assertEqual(select(parent_at(99)), [])
            with patch("pow_chain_candidate.ONLINE_WALLET_ACTIVATION_HEIGHT", 100):
                with self.assertRaisesRegex(ValueError, "inactive"):
                    chain.next_state(parent_at(98), payload, block_id)
                self.assertEqual(select(parent_at(98)), [])
                updated = chain.next_state(parent_at(99), payload, block_id)
                self.assertEqual(list(updated.coins.values()), [Coin(recipient, 42, 100)])
                self.assertEqual(select(parent_at(99)), [transaction])
        self.assertIn(source, state.coins)

    def test_fragmented_mldsa_wallet_respects_payload_budget(self):
        wallet = SpendWallet(MLDSA65PrivateKey.generate())
        recipient = "01" * 32
        coins = {f"{index:064x}:0": Coin(wallet.address, 10, 1) for index in range(9)}
        state = LedgerState(0, coins, recipient)
        parent = Entry(b"p" * 32, GENESIS, 99, GENESIS_TIME, INITIAL_TARGET, 1, state)
        self.assertEqual(wallet.balance(parent).spendable_next_block, 90)
        with self.assertRaises(FragmentedBalance) as raised:
            wallet.transfer(parent, recipient, 85, genesis_id=GENESIS)
        self.assertEqual(raised.exception.limit, 80)
        spend = wallet.transfer(parent, recipient, 75, genesis_id=GENESIS)
        self.assertLessEqual(len(encode_payload(recipient, 0, [spend])), 65536)
        apply_v2(coins, spend, 100, GENESIS)
        self.assertEqual(sum(coin.atoms for coin in coins.values() if coin.owner == wallet.address), 15)

    def test_basket_gates_migration_and_keeps_submission_idempotent(self):
        wallet = Wallet.generate()
        pq_wallet = SpendWallet(MLDSA65PrivateKey.generate())
        coins = {"01" * 32 + ":reward": Coin(wallet.address, 100, 1)}
        state = LedgerState(0, coins, wallet.address)
        parent = Entry(b"p" * 32, GENESIS, 9, GENESIS_TIME, INITIAL_TARGET, 1, state)
        with TemporaryDirectory() as directory:
            basket = Basket(Path(directory) / "basket.sqlite3")
            with self.assertRaisesRegex(ValueError, "belum aktif"):
                basket.submit(wallet, parent, pq_wallet.address, 75, "migration", GENESIS,
                              activation_height=11)
            self.assertEqual(basket.pending(), [])
            job = basket.submit(wallet, parent, pq_wallet.address, 75, "migration", GENESIS,
                                activation_height=10)
            self.assertEqual(basket.submit(wallet, parent, pq_wallet.address, 75, "migration", GENESIS,
                                           activation_height=10), job)
            package, = basket.pending()
            transaction, = package
            self.assertEqual(transaction[0], VERSION)
            apply_v2(coins, transaction, 10, GENESIS)
            self.assertCountEqual(coins.values(), [Coin(pq_wallet.address, 75, 10), Coin(wallet.address, 25, 10)])
