import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from maxsave.testnet_benchmark import benchmark


@unittest.skipUnless(os.name == "posix", "POSIX subprocess pipes and signals")
class ReconnectBenchmarkTests(unittest.TestCase):
    def test_repeated_restarts_send_only_new_blocks(self):
        with TemporaryDirectory() as directory:
            result = benchmark(Path(directory), initial=5, rounds=2, offline_blocks=3)
        self.assertEqual(result["initial_sync"]["blocks"], 5)
        self.assertEqual(result["final_height"], 11)
        self.assertEqual([row["restored_height"] for row in result["reconnects"]], [5, 8])
        for row in result["reconnects"]:
            self.assertEqual(row["catch_up"]["blocks"], 3)
            self.assertEqual(row["repeat"]["blocks"], 0)
        self.assertGreater(result["database_bytes"], 0)


    def test_signed_workload_preserves_balances_across_restart(self):
        with TemporaryDirectory() as directory:
            result = benchmark(Path(directory), initial=5, rounds=1, offline_blocks=3,
                               signed=True)
        self.assertEqual(result["transfers"], 5)
        self.assertEqual(result["utxos"], 12)
        self.assertEqual(result["reconnects"][0]["catch_up"]["blocks"], 3)


if __name__ == "__main__":
    unittest.main()
