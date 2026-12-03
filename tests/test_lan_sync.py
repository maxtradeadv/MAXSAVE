from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest

from maxsave.block_store import BlockStore
from maxsave.lan_sync import relay_lan
from maxsave.miner import mine_on_tip
from maxsave.network import TESTNET_GENESIS
from maxsave.peer import HOST, LocalPeer
from maxsave.transfer_proof import inspect_block
from maxsave.wallet import Wallet
from maxsave.wallet_ui import WalletSession


class LanSyncTests(unittest.TestCase):
    def test_signed_transfer_is_retried_after_receiver_returns(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            genesis = TESTNET_GENESIS
            sender_store = BlockStore(path / "sender.sqlite3", genesis=genesis)
            receiver_store = BlockStore(path / "receiver.sqlite3", genesis=genesis)
            sender = LocalPeer(genesis=genesis)
            receiver = LocalPeer(genesis=genesis)
            payer, payee = Wallet.generate(), Wallet.generate()
            for _ in range(3):
                mine_on_tip(sender, payer.address, tier=1, persist=sender_store.append)

            delivered, disconnected = Event(), Event()
            batches = []
            sync_status = {}

            def update(**status):
                sync_status.clear()
                sync_status.update(status)

            def report(message):
                if "tertunda" in message:
                    disconnected.set()
                if "blok diterima" in message:
                    batches.append(int(message.split()[1]))
                    delivered.set()

            with ExitStack() as relay:
                with receiver.listen(host=HOST, vpn=True, allowed_source=HOST,
                                     persist=receiver_store.append) as port:
                    relay.enter_context(relay_lan(
                        sender_store.path, HOST, port, genesis=genesis,
                        interval=0.02, report=report, vpn=True, update=update,
                    ))
                    self.assertTrue(delivered.wait(5))
                    self.assertEqual(sync_status, {"state": "delivered", "height": 3,
                                                   "confirmation": "active"})
                    delivered.clear()
                    self.assertEqual(receiver.tip, sender.tip)

                self.assertTrue(disconnected.wait(5))
                self.assertEqual(sync_status, {"state": "retrying"})
                stale = receiver_store.restore()
                self.assertEqual(stale.tip, sender.tip)
                spend = payer.transfer(sender.tip, payee.address, 1, genesis_id=sender.genesis_id)
                block = mine_on_tip(sender, payer.address, transactions=[spend],
                                    persist=sender_store.append)
                block_hex = block.header.block_id.hex()
                with self.assertRaisesRegex(ValueError, "belum ada"):
                    inspect_block(stale, block_hex)

                with stale.listen(port, host=HOST, vpn=True, allowed_source=HOST,
                                  persist=receiver_store.append):
                    self.assertTrue(delivered.wait(5))
                    self.assertEqual(sync_status, {"state": "delivered", "height": 4,
                                                   "confirmation": "active"})

            restored = receiver_store.restore()
            self.assertEqual(batches, [3, 1])
            self.assertEqual(restored.tip, sender.tip)
            self.assertEqual(inspect_block(restored, block_hex), inspect_block(sender, block_hex))
            self.assertEqual(payee.balance(restored.tip).spendable_next_block, 1)

    def test_committed_block_can_wake_relay_before_next_poll(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sender.sqlite3"
            store = BlockStore(path, genesis=TESTNET_GENESIS)
            sender = store.restore()
            recipient = LocalPeer(genesis=TESTNET_GENESIS)
            address = Wallet.generate().address
            mine_on_tip(sender, address, persist=store.append)
            delivered = Event()

            with recipient.listen() as port:
                with relay_lan(path, HOST, port, genesis=TESTNET_GENESIS, interval=60,
                               report=lambda message: delivered.set()) as wake:
                    self.assertTrue(delivered.wait(5))
                    delivered.clear()
                    mine_on_tip(sender, address, persist=store.append)
                    wake()
                    self.assertTrue(delivered.wait(5))
                    self.assertEqual(recipient.tip, sender.tip)

    def test_relay_reports_known_sender_tip_on_inactive_branch(self):
        with TemporaryDirectory() as directory:
            store = BlockStore(Path(directory) / "sender.sqlite3", genesis=TESTNET_GENESIS)
            sender = store.restore()
            receiver = LocalPeer(genesis=TESTNET_GENESIS)
            first = mine_on_tip(sender, Wallet.generate().address, persist=store.append)
            other = mine_on_tip(receiver, Wallet.generate().address)
            delivered = Event()
            statuses = []

            def update(**status):
                statuses.append(status)
                delivered.set()

            with receiver.listen() as port:
                with relay_lan(store.path, HOST, port, genesis=TESTNET_GENESIS, interval=60,
                               update=update, report=lambda _: None) as wake:
                    self.assertTrue(delivered.wait(5))
                    self.assertEqual(statuses[-1], {"state": "delivered", "height": 1,
                                                    "confirmation": "inactive"})
                    self.assertTrue(receiver.knows(first.header.block_id))
                    self.assertEqual(receiver.tip.block, other)

                    delivered.clear()
                    mine_on_tip(sender, Wallet.generate().address, persist=store.append)
                    wake()
                    self.assertTrue(delivered.wait(5))
                    self.assertEqual(statuses[-1], {"state": "delivered", "height": 2,
                                                    "confirmation": "active"})
                    self.assertEqual(receiver.tip, sender.tip)

    def test_receive_only_wallet_rejects_chain_writes(self):
        with TemporaryDirectory() as directory:
            session = WalletSession(Path(directory), receive_only=True)
            for action in ("mine", "send"):
                with self.subTest(action=action), self.assertRaisesRegex(ValueError, "hanya menerima"):
                    session.call(action, {})


if __name__ == "__main__":
    unittest.main()
