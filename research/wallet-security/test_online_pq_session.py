from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import Mock, patch

from maxsave.ledger import Coin, LedgerState
from maxsave.local import create_wallet, _save_address
from maxsave.online_wallet import OnlineSession, InvalidWalletPassword, node
from maxsave.pq_wallet import WALLET_FILENAME, address_for, create_wallet as create_pq_wallet
from maxsave.versioned_spend import apply_v2
from pow_chain_candidate import Entry


class OnlinePQSessionTests(unittest.TestCase):
    def test_reopen_mldsa_wallet_and_gate_spending_on_verified_height(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            legacy = create_wallet(path / "wallet.pem", b"legacy password")
            _save_address(path / "wallet.pem", legacy.address)
            legacy_key = (path / "wallet.pem").read_bytes()
            legacy_metadata = (path / "wallet-public.json").read_bytes()

            pq = create_pq_wallet(path, b"pq test password")
            address = address_for(pq)
            session = OnlineSession(path, pq_wallet=True)
            session.worker = Mock()  # Supply a known verified tip without contacting a relay.
            self.assertEqual(session.call("status", {})["wallet_file"], WALLET_FILENAME)
            opened = session.call("open", {"password": "pq test password"})
            self.assertEqual(opened["address"], address)
            self.assertTrue(opened["pq_wallet"])
            with self.assertRaises(InvalidWalletPassword):
                session.unlock("wrong password")

            coins = {"ab" * 32 + ":0": Coin(address, 100, 1)}
            tip = Entry(b"t" * 32, bytes(32), 19, 100, 100, 100,
                        LedgerState(100, coins, legacy.address))
            session._save_balance(address, tip, [])
            request = {"recipient": legacy.address, "atoms": "30", "request_id": "pq payment",
                       "password": "pq test password"}
            self.assertFalse(session.call("status", {})["transfer_available"])
            with self.assertRaisesRegex(ValueError, "belum aktif"):
                session.call("send-queue", request)
            self.assertEqual(session.basket.pending(), [])

            with patch("pow_chain_candidate.ONLINE_WALLET_ACTIVATION_HEIGHT", 20):
                self.assertTrue(session.call("status", {})["transfer_available"])
                queued = session.call("send-queue", request)
                self.assertEqual(queued["send_job"]["state"], "queued")
                self.assertEqual(queued["wallet_status"]["available_after_reservation_atoms"], "70")
                [payment] = session.basket.pending()
                updated = dict(coins)
                apply_v2(updated, payment[0], 20, node.GENESIS)
                self.assertCountEqual(updated.values(), [Coin(legacy.address, 30, 20), Coin(address, 70, 20)])
                session.verified_at = monotonic() - 60
                self.assertFalse(session.call("status", {})["transfer_available"])

            self.assertEqual(session.call("password", {
                "password": "pq test password", "replacement": "new pq test password",
                "confirmation": "new pq test password",
            }), {"password_changed": True})
            self.assertEqual(session.unlock("new pq test password").address, address)
            self.assertEqual((path / "wallet.pem").read_bytes(), legacy_key)
            self.assertEqual((path / "wallet-public.json").read_bytes(), legacy_metadata)
            session.close()

    def test_checkpoint_preserves_mldsa_owners_only_with_active_rules(self):
        from chainstate_snapshot import encode_snapshot, decode_snapshot

        with TemporaryDirectory() as directory:
            key = create_pq_wallet(Path(directory), b"checkpoint password")
            address = address_for(key)
        state = LedgerState(100, {"01" * 32 + ":0": Coin(address, 100, 20)}, "02" * 32)
        tip = Entry(b"t" * 32, bytes(32), 20, 100, 100, 100, state)
        context = dict(genesis=node.GENESIS, rules=b"r" * 32, secret=b"s" * 32)
        raw, mac = encode_snapshot(tip, **context)
        with self.assertRaises(ValueError):
            decode_snapshot(raw, mac, tip=tip.block_id, height=20, **context)
        with patch("pow_chain_candidate.ONLINE_WALLET_ACTIVATION_HEIGHT", 20):
            restored = decode_snapshot(raw, mac, tip=tip.block_id, height=20, **context)
        self.assertEqual(restored, state)
