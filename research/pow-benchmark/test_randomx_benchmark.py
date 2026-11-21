import unittest

from randomx_benchmark import REFERENCE, check_digest


class RandomXBenchmarkTests(unittest.TestCase):
    def test_accepts_pinned_calculated_digest(self):
        check_digest(f"Calculated result: {REFERENCE}\nReference result:  {REFERENCE}\n")

    def test_rejects_missing_wrong_and_multiple_calculated_digests(self):
        line = f"Calculated result: {REFERENCE}\n"
        for output in ("", f"Reference result:  {REFERENCE}\n",
                       f"Calculated result: {'0' * 64}\n", line + line):
            with self.subTest(output=output), self.assertRaises(ValueError):
                check_digest(output)


if __name__ == "__main__":
    unittest.main()
