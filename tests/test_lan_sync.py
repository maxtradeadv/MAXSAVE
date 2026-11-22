from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest

from maxsave.block_store import BlockStore
from maxsave.lan_sync import relay_lan, relay_peer
from maxsave.local import mine_saved, receive_transaction, wallet_writer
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

    def test_wallets_queue_transfers_while_miners_hold_the_writer_locks(self):
        genesis = TESTNET_GENESIS
        with TemporaryDirectory() as directory, ExitStack() as stack:
            paths = [Path(directory) / name for name in ("first", "second")]
            wallets = [WalletSession(path, network="testnet") for path in paths]
            credentials = {"password": "test-password", "confirmation": "test-password"}
            addresses = [wallet.call("create", credentials)["address"] for wallet in wallets]
            stores = [BlockStore(path / "blocks.sqlite3", genesis=genesis) for path in paths]
            peers = [store.restore() for store in stores]

            for address in addresses:
                for _ in range(4):
                    block = mine_on_tip(peers[0], address, tier=1, persist=stores[0].append)
                    peers[1].add(block, persist=stores[1].append)

            for path in paths:
                stack.enter_context(wallet_writer(path))

            ports = [stack.enter_context(peer.listen(
                persist=store.append, allowed_source=HOST,
                receive_transaction=lambda data, peer=peer, store=store:
                    receive_transaction(peer, store, data),
            )) for peer, store in zip(peers, stores)]

            for sender, receiver in ((0, 1), (1, 0)):
                response = wallets[sender].call("send", {
                    **credentials, "recipient": addresses[receiver], "atoms": "1",
                })
                self.assertTrue(response["queued"])
                self.assertEqual(response["pending_transfer"]["recipient"], addresses[receiver])
                pending, = stores[sender].queued_transactions()
                with self.assertRaisesRegex(ValueError, "menunggu blok"):
                    wallets[sender].call("send", {
                        **credentials, "recipient": addresses[receiver], "atoms": "2",
                    })

                relayed = Event()

                def transactions():
                    if stores[receiver].queued_transactions() == [pending]:
                        relayed.set()
                    return stores[sender].queued_transactions()

                with relay_peer(lambda: peers[sender], HOST, ports[receiver],
                                interval=0.02, transactions=transactions, transactions_only=True):
                    self.assertTrue(relayed.wait(5))
                self.assertEqual(stores[receiver].queued_transactions(), [pending])
                result = mine_saved(peers[receiver], stores[receiver], addresses[receiver])
                self.assertEqual(result["confirmed_transfer"]["recipient"], addresses[receiver])
                self.assertEqual(peers[receiver].send_active_branch(ports[sender]), 1)
                mine_saved(peers[sender], stores[sender], addresses[sender])
                self.assertFalse(stores[sender].queued_transactions())
                self.assertEqual(peers[sender].send_active_branch(ports[receiver]), 1)

    def test_wallet_only_peer_can_queue_without_mining(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            wallet = WalletSession(path, receive_only=True, network="testnet", submit_to_peer=True)
            credentials = {"password": "test-password", "confirmation": "test-password"}
            address = wallet.call("create", credentials)["address"]
            store = BlockStore(path / "blocks.sqlite3", genesis=TESTNET_GENESIS)
            peer = store.restore()
            for _ in range(4):
                mine_on_tip(peer, address, tier=1, persist=store.append)

            with wallet_writer(path):
                response = wallet.call("send", {
                    **credentials, "recipient": Wallet.generate().address, "atoms": "1",
                })
                self.assertTrue(response["queued"])
                self.assertEqual(store.restore().tip, peer.tip)
                self.assertEqual(len(store.queued_transactions(address)), 1)

    def test_receive_only_wallet_rejects_chain_writes(self):
        with TemporaryDirectory() as directory:
            session = WalletSession(Path(directory), receive_only=True)
            for action in ("mine", "send"):
                with self.subTest(action=action), self.assertRaisesRegex(ValueError, "hanya menerima"):
                    session.call(action, {})


if __name__ == "__main__":
    unittest.main()
