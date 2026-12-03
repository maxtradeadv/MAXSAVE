import unittest

from cpu_pow_benchmark import (
    MAX_TARGET, hash_batch, proof_digest, throughput, verification_us, verify,
)


class CpuPowBenchmarkTests(unittest.TestCase):
    def test_fixed_vectors_and_verification_target_boundary(self):
        vectors = {
            "sha256d": "dd84af7a0a2815e07c67bf186816fa6ee073a5c08db9fcfb8eb749bd46dc92b0",
            "scrypt-1024": "542b8a47d193e109f2e214c0a5707fdc75c3c041350478b26b17367da1bbff3a",
            "scrypt-16384": "9f901302d81410127b0e5af279f1afcdeab82e3e5c8a632b31d5f77c3dcca5ad",
        }
        for profile, expected in vectors.items():
            with self.subTest(profile=profile):
                self.assertEqual(proof_digest(profile, 42).hex(), expected)
                target = int(expected, 16)
                self.assertTrue(verify(profile, 42, target))
                self.assertFalse(verify(profile, 42, target - 1))

    def test_invalid_targets_and_nonces(self):
        for target in (-1, MAX_TARGET + 1, 1.5, True):
            with self.subTest(target=target), self.assertRaises(ValueError):
                verify("sha256d", 0, target)
        for nonce in (-1, 1 << 64):
            with self.subTest(nonce=nonce), self.assertRaises(OverflowError):
                proof_digest("sha256d", nonce)

    def test_batch_and_metrics(self):
        self.assertEqual(hash_batch(("sha256d", 0, 10))[0], 10)
        rate, _ = throughput("sha256d", 20, 2)
        self.assertGreater(rate, 0)
        self.assertGreater(verification_us("sha256d", 3), 0)


if __name__ == "__main__":
    unittest.main()
