from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest

from maxsave.block_store import BlockStore
from maxsave.lan_sync import relay_lan, relay_peer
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
                    self.assertEqual(sync_status, {"state": "delivered", "height": 3})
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

            restored = receiver_store.restore()
            self.assertEqual(batches, [3, 1])
            self.assertEqual(sync_status, {"state": "delivered", "height": 4})
            self.assertEqual(restored.tip, sender.tip)
            self.assertEqual(inspect_block(restored, block_hex), inspect_block(sender, block_hex))
            self.assertEqual(payee.balance(restored.tip).spendable_next_block, 1)

    def test_live_miners_exchange_and_extend_the_shared_tip(self):
        genesis = TESTNET_GENESIS
        with TemporaryDirectory() as directory, ExitStack() as stack:
            stores = [BlockStore(Path(directory) / name, genesis=genesis)
                      for name in ("first.sqlite3", "second.sqlite3")]
            first, second = [store.restore() for store in stores]
            first_port = stack.enter_context(first.listen(persist=stores[0].append, allowed_source=HOST))
            second_port = stack.enter_context(second.listen(persist=stores[1].append, allowed_source=HOST))

            first_address, second_address = Wallet.generate().address, Wallet.generate().address
            for _ in range(3):
                mine_on_tip(first, first_address, persist=stores[0].append)
            mine_on_tip(second, second_address, persist=stores[1].append)

            first_delivery, second_delivery = Event(), Event()
            stack.enter_context(relay_peer(lambda: first, HOST, second_port, source=HOST,
                                           interval=0.02, report=lambda _: first_delivery.set()))
            self.assertTrue(first_delivery.wait(5))
            self.assertEqual(first.tip, second.tip)

            block = mine_on_tip(second, second_address, persist=stores[1].append)
            stack.enter_context(relay_peer(lambda: second, HOST, first_port, source=HOST,
                                           interval=0.02, report=lambda _: second_delivery.set()))
            self.assertTrue(second_delivery.wait(5))
            self.assertEqual(first.tip.block, block)
            self.assertEqual(stores[0].restore().tip, stores[1].restore().tip)

    def test_receive_only_wallet_rejects_chain_writes(self):
        with TemporaryDirectory() as directory:
            session = WalletSession(Path(directory), receive_only=True)
            for action in ("mine", "send"):
                with self.subTest(action=action), self.assertRaisesRegex(ValueError, "hanya menerima"):
                    session.call(action, {})


if __name__ == "__main__":
    unittest.main()
