from dataclasses import replace
import unittest

from maxsave.core import (
    Block, Chain, GENESIS, Header, LOCAL_TARGET, MAX_PAYLOAD, MAX_TARGET, sha256d,
)


def candidate(parent, label, target=LOCAL_TARGET, valid=True):
    payload_hash = sha256d(label)
    for nonce in range(10000):
        header = Header(parent, payload_hash, target, nonce)
        if (int.from_bytes(header.block_id, "big") <= target) == valid:
            return Block(header, label)
    raise AssertionError("no test nonce in bounded range")


class CoreTests(unittest.TestCase):
    def test_header_encoding_vector_and_roundtrip(self):
        header = Header(bytes(range(32)), b"X" * 32, 1, 0x0102030405060708)
        expected = (b"MSVLOCAL" + bytes(range(32)) + b"X" * 32
                    + bytes(31) + b"\x01" + bytes(range(1, 9)))
        self.assertEqual(header.encode(), expected)
        self.assertEqual(Header.decode(expected), header)
        for invalid in (expected[:-1], expected + b"x", b"x" + expected[1:],
                        expected[:72] + bytes(32) + expected[104:]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Header.decode(invalid)

    def test_serialized_block_connects_and_rejects_size_limits(self):
        chain = Chain()
        block = candidate(chain.tip_id, b"local payload")
        data = block.encode()
        self.assertEqual(Block.decode(data), block)
        self.assertEqual(chain.add(Block.decode(data)), block.header.block_id)
        for invalid in (data[:111], data + bytes(MAX_PAYLOAD)):
            with self.subTest(size=len(invalid)), self.assertRaises(ValueError):
                Block.decode(invalid)

    def test_rejects_invalid_blocks_and_duplicate_is_idempotent(self):
        chain = Chain()
        root = chain.tip_id
        block = candidate(root, b"valid")
        for invalid in (
            Block(block.header, b"modified"),
            Block(block.header, bytes(MAX_PAYLOAD + 1)),
            candidate(bytes(32), b"unknown"),
            candidate(root, b"easy", target=MAX_TARGET),
            candidate(root, b"bad nonce", valid=False),
            Block(replace(block.header, nonce=1 << 64), block.payload),
        ):
            with self.subTest(header=invalid.header), self.assertRaises(ValueError):
                chain.add(invalid)
            self.assertEqual(chain.tip_id, root)
        self.assertEqual(chain.add(GENESIS), root)
        tip = chain.add(block)
        self.assertEqual(chain.add(block), tip)
        self.assertEqual(chain.tip.height, 1)
        self.assertEqual(chain.tip.total_work, 16)

    def test_equal_work_keeps_tip_and_heavier_shorter_fork_wins(self):
        hard_target = (1 << 249) - 1

        def local_rule(parent):
            return hard_target if parent.block.payload == b"fork" else LOCAL_TARGET

        chain = Chain(local_rule)
        root = chain.tip_id
        first = chain.add(candidate(root, b"first"))
        fork = chain.add(candidate(root, b"fork"))
        self.assertEqual(chain.tip_id, first)
        second = chain.add(candidate(first, b"second"))
        third = chain.add(candidate(second, b"third"))
        self.assertEqual(chain.tip_id, third)
        heavy = chain.add(candidate(fork, b"heavy", target=hard_target))
        self.assertEqual(chain.tip_id, heavy)
        self.assertEqual(chain.tip.height, 2)
        self.assertEqual(chain.tip.total_work, 144)


if __name__ == "__main__":
    unittest.main()
