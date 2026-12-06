from hashlib import sha256
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

from maxsave.hashed_address import (
    BECH32M, CHARSET, ED25519, HRP, ML_DSA_65, _expand_hrp, _polymod,
    check_public_key, decode_address, encode_address,
)
from maxsave.hashed_spend import signing_message, verify_spend


def with_checksum(words, checksum_constant=BECH32M):
    check = _polymod(_expand_hrp(HRP) + words + [0] * 6) ^ checksum_constant
    suffix = [(check >> shift) & 31 for shift in range(25, -1, -5)]
    return HRP + "1" + "".join(CHARSET[word] for word in words + suffix)


class HashedAddressTests(unittest.TestCase):
    def test_ed25519_address_vector_and_key_binding(self):
        key = bytes(range(32))
        address = encode_address(ED25519, key)
        self.assertEqual(address, "msv1pqa9y6dahshj9yfm45n9v7pqp0m44r3ztn885szgs9py23pdlguesnsx8e0")
        self.assertEqual(decode_address(address), (ED25519, sha256(b"MAXSAVE-ADDRESS\0\1" + key).digest()))
        self.assertEqual(check_public_key(address, key), ED25519)
        with self.assertRaisesRegex(ValueError, "does not match"):
            check_public_key(address, bytes(32))

    def test_rejects_wrong_checksum_network_version_and_padding(self):
        address = encode_address(ED25519, bytes(32))
        words = [CHARSET.index(character) for character in address[len(HRP) + 1:-6]]
        invalid = {
            "typo": address[:-1] + CHARSET[(CHARSET.index(address[-1]) + 1) % 32],
            "network": "xyz" + address[3:],
            "uppercase": address.upper(),
            "bech32": with_checksum(words, 1),
            "version": with_checksum([3] + words[1:]),
            "padding": with_checksum(words[:-1] + [words[-1] | 1]),
        }
        for label, value in invalid.items():
            with self.subTest(label=label), self.assertRaises(ValueError):
                decode_address(value)


class SpendAuthenticationTests(unittest.TestCase):
    def test_signatures_bind_the_owner_network_and_unsigned_spend(self):
        genesis = sha256(b"disposable network").digest()
        spend = b'[["input"],[["recipient",1]]]'
        for version, private_key_class in (
            (ED25519, Ed25519PrivateKey), (ML_DSA_65, MLDSA65PrivateKey),
        ):
            with self.subTest(version=version):
                key = private_key_class.generate()
                public_key = key.public_key().public_bytes_raw()
                address = encode_address(version, public_key)
                signature = key.sign(signing_message(genesis, version, spend))
                verify_spend(address, public_key, signature, genesis, spend)
                impostor = private_key_class.generate().public_key().public_bytes_raw()
                invalid = [
                    (impostor, signature, genesis, spend),
                    (public_key, signature[:-1], genesis, spend),
                    (public_key, bytes([signature[0] ^ 1]) + signature[1:], genesis, spend),
                    (public_key, signature, bytes(32), spend),
                    (public_key, signature, genesis, spend + b" "),
                ]
                for case in invalid:
                    with self.assertRaises(ValueError):
                        verify_spend(address, *case)

    def test_mldsa65_seed_restore(self):
        key = MLDSA65PrivateKey.generate()
        seed = key.private_bytes_raw()
        self.assertEqual(len(seed.hex()), 64)
        restored = MLDSA65PrivateKey.from_seed_bytes(seed)
        self.assertEqual(restored.public_key().public_bytes_raw(), key.public_key().public_bytes_raw())
