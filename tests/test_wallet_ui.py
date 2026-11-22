from http.client import HTTPConnection
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from maxsave.wallet import Wallet
from maxsave.wallet_ui import make_server


class WalletUiTests(unittest.TestCase):
    def test_http_wallet_flow_and_cross_origin_rejection(self):
        with TemporaryDirectory() as directory, make_server(Path(directory), 0) as server:
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
            thread.start()
            connection = HTTPConnection(server.authority, timeout=5)
            try:
                connection.request("GET", "/")
                page = connection.getresponse()
                self.assertEqual(page.status, 200)
                token = re.search(rb'name="maxsave-session" content="([^"]+)"',
                                  page.read()).group(1).decode()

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
                recipient = Wallet.generate().address
                spend = {"password": password, "recipient": recipient, "atoms": "1"}
                self.assertEqual(request("send", spend)[0], 400)
                spend["password"] = replacement
                self.assertEqual(request("send", spend, session_token="")[0], 403)
                self.assertEqual(request("send", spend, "http://example.test")[0], 403)
                self.assertEqual(request("status", {})[1], after)
                status, sent = request("send", spend)
                self.assertEqual((status, sent["height"]), (200, 5))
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
            finally:
                connection.close()
                server.shutdown()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
