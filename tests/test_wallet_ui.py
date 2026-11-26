from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Event, Thread
from uuid import uuid4
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from maxsave.block_store import BlockStore
from maxsave.ledger import DISCOVERY_TIERS
from maxsave.local import MINER_LOCK, mine_saved, prepare_mining_payment, wallet_writer
from maxsave.miner import mine_on_tip
from maxsave.transfer_proof import inspect_block, recent_wallet_outputs
from maxsave.wallet import Wallet
from maxsave.wallet_ui import TransferQueue, WalletSession, make_server


class WalletUiTests(unittest.TestCase):
    def test_worker_recovers_completed_payment_after_queue_slot_reuse(self):
        with TemporaryDirectory() as directory:
            session = WalletSession(Path(directory), network="local")
            queue = TransferQueue(session, lambda: None)
            from unittest.mock import Mock
            store = Mock()
            store.mining_payment.return_value = ("new-data", None, 0, "new")
            for outcome in ({"state": "succeeded", "height": 7},
                            {"state": "failed", "error": "Input sudah berubah."}):
                store.payment_outcome.return_value = outcome
                self.assertEqual(queue._mine_payment(store, "address", "old-data", "old"),
                                 outcome)
                store.payment_outcome.assert_called_with("old")
            store.payment_outcome.return_value = None
            with self.assertRaisesRegex(ValueError, "Antrean miner berubah"):
                queue._mine_payment(store, "address", "old-data", "old")


    def test_full_fragmented_balance_is_sendable_but_one_atom_more_is_not(self):
        with TemporaryDirectory() as directory:
            wallet = WalletSession(Path(directory), network="testnet")
            password = Wallet.generate().address
            recipient = Wallet.generate().address
            address = wallet.call("create", {"password": password, "confirmation": password})["address"]
            store = BlockStore(wallet.store_path, genesis=wallet.genesis)
            peer = store.restore()
            blocks = [mine_on_tip(peer, address, tier=1) for _ in range(350)]
            store.append_batch(blocks)

            before = wallet.call("status", {})
            available = int(before["spendable_next_block_atoms"])
            self.assertGreater(available, 0)
            self.assertGreater(int(before["immature_atoms"]), 0)
            self.assertGreater(len(peer.tip.state.coins), 256)
            fields = {"password": password, "recipient": recipient}
            with self.assertRaisesRegex(ValueError, "tidak cukup"):
                wallet.call("send", {**fields, "atoms": str(available + 1)})
            self.assertEqual(wallet.call("status", {}), before)
            self.assertEqual(store.restore().tip, peer.tip)

            result = wallet.call("send", {**fields, "atoms": str(available)})
            self.assertEqual(result["confirmed_transfer"]["atoms"], str(available))
            self.assertEqual(result["spendable_next_block_atoms"], "0")
            self.assertEqual(result["recipient_balance"]["spendable_next_block_atoms"], str(available))
            self.assertGreater(int(result["immature_atoms"]), 0)
            restored = store.restore()
            receipt = inspect_block(restored, result["last_block"])
            self.assertEqual([(row["recipient"], row["atoms"]) for row in receipt["outputs"]],
                             [(recipient, available)])

            with self.assertRaisesRegex(ValueError, "tidak cukup"):
                wallet.call("send", {**fields, "atoms": "1"})
            self.assertEqual(store.restore().tip, restored.tip)

    def test_signed_full_balance_survives_wallet_restart_and_miner_includes_it(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            wallet = WalletSession(path, network="testnet")
            password = Wallet.generate().address
            recipient = Wallet.generate().address
            address = wallet.call("create", {"password": password, "confirmation": password})["address"]
            store = wallet.store()
            peer = store.restore()
            store.append_batch(mine_on_tip(peer, address, tier=1) for _ in range(350))
            before = wallet.call("status", {})
            available = before["spendable_next_block_atoms"]
            queue = TransferQueue(wallet, lambda: None)
            fields = {"password": password, "recipient": recipient, "atoms": available}
            with wallet_writer(path, lock_name=MINER_LOCK), wallet_writer(path):
                try:
                    accepted = queue.submit(fields)
                    self.assertEqual((accepted["state"], accepted["stage"]), ("queued", "signing"))
                    self.assertEqual(accepted["recipient"], recipient)
                    self.assertEqual(accepted["atoms"], available)
                    deadline = monotonic() + 5
                    while store.mining_payment() is None and monotonic() < deadline:
                        sleep(0.02)
                    payment = store.mining_payment()
                    self.assertIsNotNone(payment)
                    self.assertIsNone(payment[1])
                    self.assertEqual(payment[2], 0)
                    self.assertGreater(len(json.loads(payment[0])), 1)
                    self.assertNotIn(password, payment[0])
                finally:
                    queue.close()

                restarted = TransferQueue(wallet, lambda: None)
                pending = restarted.status()
                self.assertEqual((pending["state"], pending["stage"]), ("queued", "miner"))
                self.assertEqual(pending["submitted_at"], accepted["submitted_at"])
                while store.mining_payment(queued_only=True) is not None:
                    mine_saved(peer, store, address)
                outcome = restarted.status()

            self.assertEqual(outcome["state"], "succeeded")
            self.assertEqual(outcome["atoms"], available)
            self.assertEqual(outcome["submitted_at"], accepted["submitted_at"])
            snapshot = wallet.call("status", {})
            self.assertEqual(snapshot["payment_receipts"], [outcome])
            self.assertEqual(snapshot["recent_outputs"], [])
            restored = store.restore()
            self.assertEqual(recent_wallet_outputs(restored, recipient), [{
                "height": outcome["height"], "block": outcome["block"], "atoms": available,
            }])
            restarted._job = {**accepted, "state": "failed", "error": "simulated stale worker error"}
            self.assertEqual(restarted.status(), outcome)
            receipt = inspect_block(restored, outcome["block"])
            self.assertEqual([(row["recipient"], row["atoms"]) for row in receipt["outputs"]],
                             [(recipient, int(available))])
            self.assertIn(outcome["block"], store.block_dates([outcome["block"]]))
            self.assertIsNone(store.mining_payment(queued_only=True))

    def test_wallet_server_resumes_legacy_signed_payment_when_miner_stops(self):
        # The queue scenario requires mature funds independent of the lottery.
        fixed_reward = patch("maxsave.ledger.discovery_tier", return_value=DISCOVERY_TIERS[1])
        with TemporaryDirectory() as directory, fixed_reward:
            path = Path(directory)
            wallet = WalletSession(path, network="discovery")
            password = Wallet.generate().address
            wallet.call("create", {"password": password, "confirmation": password})
            wallet.call("mine", {"blocks": 6})
            store = wallet.store()
            peer = store.restore()
            recipient = Wallet.generate().address
            atoms = 1
            package = prepare_mining_payment(peer, store, wallet.unlock(password), recipient, atoms)
            store.queue_mining_payment(package, None)

            with make_server(path, 0, receive_only=True, network="discovery") as receiver:
                receiver.transfer_queue.resume()
                self.assertIsNone(receiver.transfer_queue._worker)
                self.assertEqual(store.mining_payment(queued_only=True), (package, None, 0, None))

            with make_server(path, 0, network="discovery") as restarted:
                delivered = Event()
                restarted.wake_relay = delivered.set
                thread = Thread(target=restarted.serve_forever, kwargs={"poll_interval": 0.05})
                with patch("maxsave.wallet_ui.open_wallet", side_effect=AssertionError("key reopened")):
                    try:
                        with wallet_writer(path, lock_name=MINER_LOCK):
                            thread.start()
                            with closing(HTTPConnection(restarted.authority, timeout=5)) as connection:
                                connection.request("GET", "/")
                                response = connection.getresponse()
                                self.assertEqual(response.status, 200)
                                response.read()
                            self.assertEqual(restarted.transfer_queue.status()["stage"], "miner")
                            self.assertEqual(store.restore().tip.height, peer.tip.height)
                        self.assertTrue(delivered.wait(5))
                        result = restarted.transfer_queue.status()
                        self.assertEqual(result["state"], "succeeded")
                        self.assertEqual(result["recipient"], recipient)
                        self.assertEqual(result["atoms"], str(atoms))
                        self.assertIsNone(result["submitted_at"])
                        self.assertEqual(result["height"], peer.tip.height + 1)
                        self.assertEqual([json.loads(row) for row in store.payment_receipts()], [result])
                        self.assertIsNone(store.mining_payment(queued_only=True))
                    finally:
                        if thread.ident is not None:
                            restarted.shutdown()
                            thread.join()

    def test_requested_payment_survives_restart_and_reports_reorg(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            request_id = str(uuid4())
            recipient = Wallet.generate().address
            password = Wallet.generate().address
            fields = {"request_id": request_id, "recipient": recipient,
                      "atoms": "1", "password": password}
            with make_server(path, 0, network="discovery") as server:
                session = server.session
                session.call("create", {"password": password, "confirmation": password})
                session.call("mine", {"blocks": 10})
                branch = session.store().restore()
                with wallet_writer(path, lock_name=MINER_LOCK):
                    queued = server.transfer_queue.submit(fields)
                    self.assertEqual(server.transfer_queue.submit(fields)["submitted_at"],
                                     queued["submitted_at"])
                    deadline = monotonic() + 5
                    while server.session.store().mining_payment() is None and monotonic() < deadline:
                        sleep(0.02)
                    self.assertIsNotNone(server.session.store().mining_payment())
                deadline = monotonic() + 5
                while server.transfer_queue.status(request_id)["state"] == "queued" and monotonic() < deadline:
                    sleep(0.02)
                saved = server.transfer_queue.status(request_id)
                self.assertEqual(saved["state"], "succeeded")

            with make_server(path, 0, network="discovery") as server:
                self.assertEqual(server.transfer_queue.submit(fields), saved)
                self.assertEqual(server.transfer_queue.status(request_id), saved)
                self.assertEqual(len(server.session.store().payment_receipts()), 1)
                with self.assertRaisesRegex(ValueError, "ID permintaan"):
                    server.transfer_queue.submit({**fields, "atoms": "2"})
                server.session.store().append_batch(
                    mine_on_tip(branch, recipient, tier=0) for _ in range(2)
                )

                snapshot = server.session.call("status", {})
                self.assertEqual(snapshot["payment_receipts"], [])
                self.assertEqual(snapshot["reorged_payments"][0]["block"], saved["block"])
                thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
                thread.start()
                try:
                    with closing(HTTPConnection(server.authority, timeout=5)) as connection:
                        headers = {"Origin": "http://" + server.authority,
                                   "X-MAXSAVE-Session": server.token,
                                   "Content-Type": "application/json"}
                        connection.request("POST", "/api/send-status",
                                           json.dumps({"request_id": request_id}), headers)
                        response = connection.getresponse()
                        self.assertEqual(response.status, 200)
                        self.assertEqual(json.loads(response.read())["send_job"],
                                         {**saved, "state": "reorged"})
                finally:
                    server.shutdown()
                    thread.join()

    def test_http_wallet_flow_and_cross_origin_rejection(self):
        with TemporaryDirectory() as directory, make_server(Path(directory), 0) as server:
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
            thread.start()
            connection = HTTPConnection(server.authority, timeout=5)
            try:
                connection.request("GET", "/")
                page = connection.getresponse()
                self.assertEqual(page.status, 200)
                self.assertEqual(page.getheader("Cache-Control"), "no-store")
                html = page.read()
                self.assertIn(b">Riwayat transaksi</h2>", html)
                self.assertNotIn(b"Transfer masuk dan kembalian", html)
                token = re.search(rb'name="maxsave-session" content="([^"]+)"',
                                  html).group(1).decode()

                def request(action, data, origin=None, *, session_token=token):
                    connection.request("POST", "/api/" + action, json.dumps(data),
                                       {"Origin": origin or "http://" + server.authority,
                                        "X-MAXSAVE-Session": session_token,
                                        "Content-Type": "application/json"})
                    response = connection.getresponse()
                    return response.status, json.loads(response.read())

                password = Wallet.generate().address
                fields = {"password": password, "confirmation": password}
                self.assertEqual(request("create", fields, "http://example.test")[0], 403)
                self.assertEqual(request("status", {}), (200, {"wallet_exists": False}))
                self.assertEqual(request("sync", {}), (200, {"sync": None}))
                self.assertEqual(request("sync", {}, "http://example.test")[0], 403)
                server.relay_status = {"state": "waiting"}
                self.assertEqual(request("status", {})[1]["sync"], {"state": "waiting"})
                server.relay_status = {"state": "delivered", "height": 4}
                self.assertEqual(request("sync", {})[1]["sync"], server.relay_status)
                status, wallet = request("create", fields)
                self.assertEqual(status, 200)
                self.assertEqual(wallet["height"], 0)
                self.assertEqual(wallet["miner_data_dir"], str(Path(directory).resolve()))
                self.assertIn(wallet["miner_platform"], ("posix", "windows"))
                self.assertEqual(request("create", fields)[0], 409)
                status, mined = request("mine", {"blocks": 4})
                self.assertEqual((status, mined["height"]), (200, 4))
                self.assertGreater(int(mined["spendable_next_block_atoms"]), 0)
                replacement = Wallet.generate().address
                rotation = {"password": password, "replacement": replacement}
                self.assertEqual(request("password", {**rotation, "confirmation": "wrong"})[0],
                                 400)
                self.assertEqual(request("password", {**rotation, "confirmation": replacement}),
                                 (200, {"password_changed": True}))
                status, after = request("status", {})
                self.assertEqual(status, 200)
                self.assertEqual(after["address"], mined["address"])
                self.assertEqual(after["spendable_next_block_atoms"],
                                 mined["spendable_next_block_atoms"])
                relayed = Event()
                server.wake_relay = relayed.set
                recipient = Wallet.generate().address
                spend = {"password": password, "recipient": recipient, "atoms": "1"}
                self.assertEqual(request("send", spend)[0], 400)
                for rejected_password in (password, Wallet.generate().address):
                    with self.subTest(password_kind="old or arbitrary"):
                        self.assertEqual(request("open", {"password": rejected_password})[0], 400)
                        rejected, diagnostic = request("send-queue", {**spend, "password": rejected_password})
                        self.assertEqual((rejected, diagnostic["code"]), (400, "invalid_wallet_password"))
                        self.assertEqual(request("send-status", {}), (200, {"send_job": None}))
                        self.assertEqual(request("status", {})[1], after)
                self.assertEqual(request("open", {"password": replacement})[0], 200)
                spend["password"] = replacement
                stale_status, stale_error = request("send", spend, session_token="")
                self.assertEqual((stale_status, stale_error["code"]), (403, "session_expired"))
                foreign_status, foreign_error = request("send", spend, "http://example.test")
                self.assertEqual(foreign_status, 403)
                self.assertNotIn("code", foreign_error)
                with wallet_writer(Path(directory)):
                    with patch("maxsave.wallet_ui.wallet_writer",
                               side_effect=lambda path, **_: wallet_writer(path)):
                        busy, diagnostic = request("send", spend)
                self.assertEqual((busy, diagnostic["code"]), (409, "writer_busy"))
                self.assertFalse(relayed.is_set())
                self.assertEqual(request("status", {})[1], after)
                status, sent = request("send", spend)
                self.assertEqual((status, sent["height"]), (200, 5))
                self.assertTrue(relayed.is_set())
                self.assertEqual(int(sent["spendable_next_block_atoms"]),
                                 int(mined["spendable_next_block_atoms"]) - 1)
                self.assertEqual(int(sent["immature_atoms"]), int(mined["immature_atoms"]) * 2)
                self.assertEqual(sent["recipient_balance"]["spendable_next_block_atoms"], "1")
                after = request("status", {})[1]
                self.assertEqual(after["spendable_next_block_atoms"], sent["spendable_next_block_atoms"])
                self.assertIsNone(after["pending_transfer"])
                status, confirmed = request("mine", {"blocks": 1})
                self.assertEqual((status, confirmed["height"]), (200, 6))
                self.assertEqual(int(confirmed["spendable_next_block_atoms"]),
                                 int(sent["spendable_next_block_atoms"]) + int(sent["immature_atoms"]))

                def wait_for_job(state, stage=None):
                    deadline = monotonic() + 5
                    while monotonic() < deadline:
                        _, snapshot = request("status", {})
                        job = snapshot.get("send_job", {})
                        if job.get("state") == state and (stage is None or job.get("stage") == stage):
                            return snapshot
                        sleep(0.02)
                    self.fail(f"transfer job did not reach {state}")

                before_queue = request("status", {})[1]
                with wallet_writer(Path(directory)):
                    with server.session_lock:
                        accepted, envelope = request("send-queue", spend)
                        self.assertEqual(accepted, 202)
                        self.assertEqual(envelope["send_job"]["stage"], "signing")
                        self.assertEqual(envelope["send_job"]["recipient"], recipient)
                        submitted_at = envelope["send_job"]["submitted_at"]
                        status, job_status = request("send-status", {})
                        self.assertEqual((status, job_status["send_job"]["state"]), (200, "queued"))
                        self.assertIn(job_status["send_job"]["stage"], ("signing", "miner"))
                    self.assertEqual(request("send-queue", spend)[0], 400)
                    queued = wait_for_job("queued", stage="miner")
                    self.assertEqual(queued["send_job"]["submitted_at"], submitted_at)
                    self.assertEqual(queued["height"], before_queue["height"])
                    self.assertEqual(queued["spendable_next_block_atoms"],
                                     before_queue["spendable_next_block_atoms"])
                    self.assertNotIn("password", queued["send_job"])
                    self.assertEqual(queued["reserved_transfer_atoms"], "1")
                    self.assertEqual(int(queued["available_after_reservation_atoms"]),
                                     int(before_queue["spendable_next_block_atoms"]) - 1)
                saved = wait_for_job("succeeded")
                self.assertEqual(request("send-status", {})[1]["send_job"], saved["send_job"])
                self.assertEqual(saved["height"], before_queue["height"] + 1)
                self.assertEqual(saved["send_job"]["height"], saved["height"])
                self.assertEqual(saved["send_job"]["atoms"], "1")
                self.assertEqual(saved["send_job"]["submitted_at"], submitted_at)
                self.assertNotIn("reserved_transfer_atoms", saved)
                self.assertEqual(saved["payment_receipts"], [saved["send_job"]])
                self.assertEqual(saved["recent_outputs"], [])

                excess = str(int(saved["spendable_next_block_atoms"]) + 1)
                rejected, diagnostic = request("send-queue", {
                    **spend, "atoms": excess, "password": "",
                })
                self.assertEqual((rejected, diagnostic["code"]), (400, "insufficient_spendable_balance"))
                self.assertEqual(diagnostic["available_atoms"], saved["spendable_next_block_atoms"])
                self.assertEqual(diagnostic["requested_atoms"], excess)
                self.assertIn("Saldo siap kirim tidak cukup.", diagnostic["error"])
                self.assertEqual(request("status", {})[1], saved)

                with wallet_writer(Path(directory)):
                    self.assertEqual(request("send-queue", spend)[0], 202)
                    reserved = wait_for_job("queued", stage="miner")
                    self.assertEqual(reserved["reserved_transfer_atoms"], "1")
                    store = server.session.store()
                    payment = store.mining_payment(queued_only=True)
                    store.reject_mining_payment(payment[0], payment[2], json.dumps({
                        "state": "failed", "error": "Input sudah berubah.",
                    }))
                    released = wait_for_job("failed")
                    self.assertNotIn("reserved_transfer_atoms", released)
                    self.assertEqual(released["spendable_next_block_atoms"],
                                     reserved["spendable_next_block_atoms"])
                    self.assertEqual(released["payment_receipts"], saved["payment_receipts"])
                    self.assertEqual(released["failed_payments"][0]["state"], "failed")
                    self.assertNotIn("block", released["failed_payments"][0])
                    self.assertEqual(len(released["failed_payments"]), 1)
            finally:
                connection.close()
                server.shutdown()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
