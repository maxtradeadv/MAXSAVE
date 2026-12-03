import socket
import unittest
from unittest.mock import Mock, patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from maxsave.core import FORMAT, MAX_PAYLOAD
from maxsave.ledger import encode_payload
from maxsave.peer import ACTIVE_MARKER, HOST, LENGTH, MAGIC, REJECTED, LocalPeer, _receive, send_block
from test_core import candidate
from test_ledger import owner


class LocalPeerTests(unittest.TestCase):
    def setUp(self):
        self.left = LocalPeer()
        self.right = LocalPeer()
        self.miner = owner(Ed25519PrivateKey.generate())
        self.other = owner(Ed25519PrivateKey.generate())

    def add_block(self, peer, miner, tier=0):
        block = candidate(peer.tip.block.header.block_id, encode_payload(miner, tier, []))
        peer.add(block)
        return block

    def test_two_peers_converge_on_heavier_branch_and_ledger_state(self):
        first = self.add_block(self.left, self.miner)
        self.add_block(self.right, self.other)
        with self.left.listen() as left_port, self.right.listen() as right_port:
            self.assertEqual(self.left.send_active_branch(right_port), 1)
            self.assertEqual(self.right.tip.state.pending_miner, self.other)
            self.assertTrue(self.right.knows(first.header.block_id))
            self.assertEqual(self.left.confirm_active_tip(right_port), "inactive")
            self.add_block(self.left, self.miner, 4)
            self.assertEqual(self.left.send_active_branch(right_port), 1)
            self.assertEqual(self.left.tip, self.right.tip)
            self.assertEqual(self.left.confirm_active_tip(right_port), "active")
            self.assertGreater(self.right.tip.state.issued, 0)
            self.assertEqual(self.right.send_active_branch(left_port), 0)
            self.assertEqual(self.left.tip, self.right.tip)
            self.add_block(self.right, self.other)
            self.assertEqual(self.left.confirm_active_tip(right_port), "active")

    def test_legacy_peer_cannot_confirm_active_tip(self):
        with patch("maxsave.peer.socket.create_connection") as connect:
            connection = connect.return_value.__enter__.return_value
            connection.recv.return_value = REJECTED
            self.assertEqual(self.left.confirm_active_tip(18765), "unknown")
            connection.sendall.assert_called_once_with(ACTIVE_MARKER + self.left.genesis_id)

    def test_rejects_invalid_ledger_pow_and_unknown_parent(self):
        root = self.right.tip.block.header.block_id
        valid_payload = encode_payload(self.miner, 0, [])
        with self.right.listen() as port:
            for block in (
                candidate(root, encode_payload(self.miner, 5, [])),
                candidate(root, valid_payload, valid=False),
                candidate(bytes(32), valid_payload),
            ):
                with self.subTest(block=block):
                    self.assertFalse(send_block(port, block))
                    self.assertEqual(self.right.tip.height, 0)
            self.assertTrue(send_block(port, candidate(root, valid_payload)))
        self.assertEqual(self.right.tip.height, 1)

    def test_rejects_malformed_frames_and_keeps_serving(self):
        root = self.right.tip.block.header.block_id
        with self.right.listen() as port:
            for frame in (
                bytes(len(MAGIC)),
                MAGIC + LENGTH.pack(FORMAT.size + MAX_PAYLOAD + 1),
                MAGIC + LENGTH.pack(FORMAT.size) + b"short",
            ):
                with self.subTest(frame=frame), socket.create_connection((HOST, port), timeout=2) as connection:
                    connection.sendall(frame)
                    connection.shutdown(socket.SHUT_WR)
                    self.assertEqual(connection.recv(1), REJECTED)
            block = candidate(root, encode_payload(self.miner, 0, []))
            self.assertTrue(send_block(port, block))
            self.assertTrue(send_block(port, block))
        self.assertEqual(self.right.tip.height, 1)


    def test_partial_frame_uses_one_total_deadline(self):
        stream = Mock(spec=socket.socket)
        stream.recv.side_effect = [b"a", b"b"]
        with patch("maxsave.peer.monotonic", side_effect=[4.0, 4.75, 5.0]):
            with self.assertRaisesRegex(TimeoutError, "deadline"):
                _receive(stream, 3, deadline=5.0)
        self.assertEqual(stream.recv.call_count, 2)
        self.assertEqual([call.args[0] for call in stream.settimeout.call_args_list],
                         [1.0, 0.25])

    def test_listener_recovers_after_incomplete_frame_timeout(self):
        root = self.right.tip.block.header.block_id
        block = candidate(root, encode_payload(self.miner, 0, []))
        with patch("maxsave.peer.FRAME_TIMEOUT", 0.1), self.right.listen() as port:
            with socket.create_connection((HOST, port), timeout=2) as connection:
                connection.sendall(MAGIC + LENGTH.pack(FORMAT.size))
                self.assertEqual(connection.recv(1), REJECTED)
            self.assertEqual(self.right.tip.height, 0)
            self.assertTrue(send_block(port, block))
        self.assertEqual(self.right.tip.height, 1)


if __name__ == "__main__":
    unittest.main()
