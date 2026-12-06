from base64 import b64encode
from hashlib import sha256
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

from maxsave.ledger import Coin, _apply_transaction, spend_message

from maxsave.hashed_address import ED25519, ML_DSA_65, encode_address
from maxsave.versioned_spend import VERSION, apply_v2, encode_unsigned
from maxsave.hashed_spend import signing_message


class MigrationTests(unittest.TestCase):
    def test_legacy_output_migrates_and_mldsa_spends_with_change(self):
        genesis = sha256(b"isolated migration").digest()
        legacy_key = Ed25519PrivateKey.generate()
        legacy_owner = legacy_key.public_key().public_bytes_raw().hex()
        pq_key = MLDSA65PrivateKey.generate()
        pq_public = pq_key.public_key().public_bytes_raw()
        pq_owner = encode_address(ML_DSA_65, pq_public)
        coins = {"reward": Coin(legacy_owner, 100, 10)}

        outputs = [[legacy_owner, 100]]
        legacy = ["reward", outputs, legacy_key.sign(spend_message("reward", outputs, genesis)).hex()]
        _apply_transaction(coins, legacy, 10, genesis)
        source, = coins

        outputs = [[pq_owner, 100]]
        unsigned = encode_unsigned(source, outputs)
        migrate = [VERSION, [source, outputs, legacy_key.sign(signing_message(genesis, ED25519, unsigned)).hex()]]
        before = dict(coins)
        with self.assertRaises(ValueError):
            _apply_transaction(coins, migrate, 11, genesis)
        self.assertEqual(coins, before)
        apply_v2(coins, migrate, 11, genesis)
        pq_coin, = coins
        self.assertEqual(coins[pq_coin].owner, pq_owner)

        recipient = encode_address(ML_DSA_65, MLDSA65PrivateKey.generate().public_key().public_bytes_raw())
        outputs = [[recipient, 60], [pq_owner, 40]]
        unsigned = encode_unsigned(pq_coin, outputs)
        signature = pq_key.sign(signing_message(genesis, ML_DSA_65, unsigned))
        witness = [b64encode(value).decode("ascii") for value in (pq_public, signature)]
        payment = [VERSION, [pq_coin, outputs, witness]]
        before = dict(coins)
        with self.assertRaises(ValueError):
            apply_v2(coins, payment, 12, bytes(32))
        self.assertEqual(coins, before)
        apply_v2(coins, payment, 12, genesis)
        self.assertEqual({coin.owner: coin.atoms for coin in coins.values()}, {recipient: 60, pq_owner: 40})

        after = dict(coins)
        with self.assertRaisesRegex(ValueError, "spent input"):
            apply_v2(coins, payment, 12, genesis)
        self.assertEqual(coins, after)
