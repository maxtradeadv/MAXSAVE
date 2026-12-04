import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch, Mock
from maxsave.online_wallet import OnlineSession
from maxsave.wallet import Wallet
from maxsave.ledger import LedgerState, Coin
from types import SimpleNamespace

class OnlineWalletSecurity(unittest.TestCase):
    def test_stale_and_wrong_identity_never_sign(self):
        with tempfile.TemporaryDirectory() as folder:
            session=OnlineSession(Path(folder))
            sender=Wallet.generate()
            recipient=Wallet.generate()
            session.tip=SimpleNamespace(height=10,state=LedgerState(10,{"a"*64+":reward":Coin(sender.address,10,1)},sender.address))
            session.snapshot["balance_verified"]=True
            session.verified_address=sender.address
            session.authenticated_address=sender.address
            session.verified_at=100
            session.unlock=Mock(return_value=sender)
            data={"atoms":"1","recipient":recipient.address,"request_id":"test","password":"test"}
            with patch("maxsave.online_wallet._default_address",return_value=sender.address):
                with patch("maxsave.online_wallet.time.monotonic",return_value=121):
                    with self.assertRaisesRegex(ValueError,"diverifikasi"):session.call("send-queue",data)
                session.unlock.assert_not_called()
                with patch("maxsave.online_wallet.time.monotonic",return_value=101):
                    session.unlock.return_value=recipient
                    with self.assertRaisesRegex(ValueError,"Identitas"):session.call("send-queue",data)
                self.assertEqual(session.basket.pending(),[])
                session._invalidate(sync_state="retrying")
                self.assertFalse(session.snapshot["balance_verified"])
    def test_verified_full_balance_transfer(self):
        with tempfile.TemporaryDirectory() as folder:
            session=OnlineSession(Path(folder))
            sender,recipient=Wallet.generate(),Wallet.generate()
            session.tip=SimpleNamespace(height=10,state=LedgerState(10,{"a"*64+":reward":Coin(sender.address,10,1)},sender.address))
            # Real basket uses dataclasses.replace; use actual consensus Entry.
            from pow_chain_candidate import Entry
            session.tip=Entry(bytes(32),bytes(32),10,100,100,100,session.tip.state)
            session.snapshot["balance_verified"]=True
            session.verified_address=sender.address
            session.authenticated_address=sender.address
            session.verified_at=100
            session.unlock=Mock(return_value=sender)
            with patch("maxsave.online_wallet._default_address",return_value=sender.address),patch("maxsave.online_wallet.time.monotonic",return_value=101):
                result=session.call("send-queue",{"atoms":"10","recipient":recipient.address,"request_id":"full","password":"test"})
            self.assertEqual(result["send_job"]["state"],"queued")
            self.assertEqual(session.snapshot["reserved_transfer_atoms"],"10")

    def test_receive_address_requires_password_derived_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            session=OnlineSession(Path(folder))
            session.wallet_path.write_bytes(b"fixture")
            with patch("maxsave.online_wallet._default_address",return_value="a"*64):
                result=session.call("status",{})
                self.assertTrue(result["needs_open"])
                self.assertNotIn("address",result)
                self.assertFalse(result["transfer_available"])
                self.assertIsNone(session.worker)

    def test_transfer_reservation_and_release_are_returned_with_job(self):
        from maxsave.online_wallet import node
        from pow_chain_candidate import Entry

        with tempfile.TemporaryDirectory() as folder:
            session = OnlineSession(Path(folder))
            sender, recipient = Wallet.generate(), Wallet.generate()
            balance = LedgerState(10, {"a" * 64 + ":reward": Coin(sender.address, 10, 1)}, sender.address)
            tip = Entry(bytes(32), bytes(32), 10, 100, 100, 100, balance)
            session.authenticated_address = sender.address
            session.unlock = Mock(return_value=sender)
            session.wallet_path.write_bytes(b"fixture")
            session.worker = Mock()
            session._save_balance(sender.address, tip, [])
            request = {"atoms": "3", "recipient": recipient.address, "request_id": "reserve", "password": "test"}

            with patch("maxsave.online_wallet._default_address", return_value=sender.address):
                queued = session.call("send-queue", request)
                self.assertEqual(queued["wallet_status"]["miner_data_dir"], str(Path(folder).resolve()))
                self.assertEqual(queued["send_job"]["state"], "queued")
                self.assertEqual(queued["wallet_status"]["spendable_next_block_atoms"], "10")
                self.assertEqual(queued["wallet_status"]["reserved_transfer_atoms"], "3")
                self.assertEqual(queued["wallet_status"]["available_after_reservation_atoms"], "7")

                session._invalidate(sync_state="retrying")
                offline = session.call("status", {})
                self.assertFalse(offline["transfer_available"])
                self.assertEqual(offline["available_after_reservation_atoms"], "7")
                self.assertEqual(session.call("send-status", request)["send_job"]["state"], "queued")

                # A verified alternate branch funds the wallet with a different UTXO.
                replacement = replace(balance, coins={"b" * 64 + ":reward": Coin(sender.address, 10, 1)})
                new_tip = replace(tip, block_id=b"b" * 32, state=replacement)
                chain = SimpleNamespace(entries={new_tip.block_id: new_tip}, tip=new_tip.block_id, active_path=lambda: ())
                jobs = session.basket.reconcile(sender.address, chain, None, node.GENESIS)
                session._save_balance(sender.address, new_tip, jobs)
                failed = session.call("send-status", request)
                self.assertEqual(failed["send_job"]["state"], "failed")
                self.assertEqual(failed["wallet_status"]["failed_payments"], [failed["send_job"]])
                self.assertIsNone(failed["wallet_status"]["reserved_transfer_atoms"])
                self.assertEqual(failed["wallet_status"]["spendable_next_block_atoms"], "10")
                self.assertNotIn("available_after_reservation_atoms", failed["wallet_status"])
