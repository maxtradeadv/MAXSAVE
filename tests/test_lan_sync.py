from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Event
import unittest

from maxsave.block_store import BlockStore
from maxsave.lan_sync import relay_lan
from maxsave.miner import mine_on_tip
from maxsave.peer import HOST, LocalPeer
from maxsave.wallet import Wallet
from maxsave.wallet_ui import WalletSession


class LanSyncTests(unittest.TestCase):
    def test_signed_transfer_is_retried_after_receiver_returns(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            sender_store = BlockStore(path / "sender.sqlite3")
            receiver_store = BlockStore(path / "receiver.sqlite3")
            sender, receiver = LocalPeer(), LocalPeer()
            payer, payee = Wallet.generate(), Wallet.generate()
            for _ in range(3):
                mine_on_tip(sender, payer.address, tier=1, persist=sender_store.append)
            spend = payer.transfer(sender.tip, payee.address, 1)
            mine_on_tip(sender, payer.address, transactions=[spend], persist=sender_store.append)

            with socket.socket() as probe:
                probe.bind((HOST, 0))
                port = probe.getsockname()[1]
            offline, delivered = Event(), Event()

            def report(message):
                if "tertunda" in message:
                    offline.set()
                if "blok diterima" in message:
                    delivered.set()

            with relay_lan(sender_store.path, HOST, port, interval=0.02, report=report):
                self.assertTrue(offline.wait(3))
                with receiver.listen(port, persist=receiver_store.append):
                    self.assertTrue(delivered.wait(5))
                with receiver.listen(port, persist=receiver_store.append):
                    self.assertEqual(sender.send_active_branch(port), 0)
            restored = receiver_store.restore()
            self.assertEqual(restored.tip, sender.tip)
            self.assertEqual(payee.balance(restored.tip).spendable_next_block, 1)

    def test_receive_only_wallet_rejects_chain_writes(self):
        with TemporaryDirectory() as directory:
            session = WalletSession(Path(directory), receive_only=True)
            for action in ("mine", "send"):
                with self.subTest(action=action), self.assertRaisesRegex(ValueError, "hanya menerima"):
                    session.call(action, {})


if __name__ == "__main__":
    unittest.main()
