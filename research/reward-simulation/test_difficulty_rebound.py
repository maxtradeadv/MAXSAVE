import unittest

from difficulty_rebound import rebound


class ReboundTests(unittest.TestCase):
    def test_immediate_rebound_has_no_eased_blocks(self):
        self.assertEqual(rebound(1, 1000, 1000), (0, 0))

    def test_tenfold_rule_two_intermediate_targets(self):
        count, seconds = rebound(1, 1000, 10)
        self.assertEqual(count, 2)
        self.assertAlmostEqual(seconds, 13.2)
        low_count, low_seconds = rebound(0.0001, 1000, 10)
        self.assertEqual(low_count, count)
        self.assertAlmostEqual(low_seconds, 132000)

    def test_gradual_rebound_admits_more_eased_blocks(self):
        count, seconds = rebound(1, 1000, 2)
        self.assertEqual(count, 9)
        self.assertAlmostEqual(seconds, 122.64)

    def test_invalid_inputs(self):
        for arguments in ((0, 1000, 2), (1, 0, 2), (1, 1000, 1)):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                rebound(*arguments)


if __name__ == "__main__":
    unittest.main()
