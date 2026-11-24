from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from maxsave.block_store import BlockStore
from maxsave.bootstrap import make_server
from maxsave.ledger import encode_payload
from maxsave.miner import search
from maxsave.network import (PUBLIC_TESTNET_GENESIS, PUBLIC_TESTNET_REWARD_ATOMS,
                             PUBLIC_TESTNET_TARGET)
from maxsave.public_miner import (BootstrapClient, BootstrapError, BootstrapUnavailable,
                                  GENESIS_HEX, MAX_RESPONSE_BYTES, main, mine)


ADDRESS = "01" * 32
RIVAL_ADDRESS = "02" * 32


@contextmanager
def running_server(server):
    with server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


class PublicMinerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = search(PUBLIC_TESTNET_GENESIS.header.block_id, encode_payload(RIVAL_ADDRESS, 0, ()),
                           PUBLIC_TESTNET_TARGET, attempts=1 << 21)
        cls.second = search(cls.first.header.block_id, encode_payload(ADDRESS, 0, ()),
                            PUBLIC_TESTNET_TARGET, attempts=1 << 21)

    def test_bootstrap_origin_rejects_remote_http_and_ambiguous_urls(self):
        self.assertEqual(BootstrapClient("https://example.test/").scheme, "https")
        self.assertEqual(BootstrapClient("http://localhost:18766").host, "127.0.0.1")
        self.assertEqual(BootstrapClient("http://[::1]:18766").host, "::1")
        for url in ("http://example.test", "http://192.168.0.2:18766", "http://2130706433",
                    "ftp://example.test", "https://name:password@example.test",
                    "https://example.test/path", "https://example.test?", "https://example.test#",
                    "https://example.test:0", "https://example.test:65536", "https://example.test\n/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                BootstrapClient(url)

    def test_client_does_not_follow_redirects_and_bounds_body(self):
        seen = []

        class Replies(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                seen.append(self.path)
                if len(seen) == 1:
                    self.send_response(302)
                    self.send_header("Location", "/unexpected")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(b" " * (MAX_RESPONSE_BYTES + 1))

        with running_server(ThreadingHTTPServer(("127.0.0.1", 0), Replies)) as url:
            client = BootstrapClient(url)
            with self.assertRaisesRegex(BootstrapError, "HTTP 302"):
                client.status()
            self.assertEqual(seen, ["/v1/status"])
            with self.assertRaisesRegex(BootstrapError, "batas ukuran"):
                client.status()

    def test_sync_revalidates_entire_batch_before_persisting(self):
        with TemporaryDirectory() as directory:
            store = BlockStore(Path(directory) / "blocks.sqlite3", genesis=PUBLIC_TESTNET_GENESIS)
            client = BootstrapClient("http://127.0.0.1:18766")
            encoded = self.second.encode()
            invalid = encoded[:-1] + bytes([encoded[-1] ^ 1])
            data = {"genesis": GENESIS_HEX, "parent": GENESIS_HEX, "height": 2,
                    "tip": self.second.header.block_id.hex(), "blocks": [self.first.encode().hex(), invalid.hex()]}
            original = store.restore()
            with patch.object(client, "_json", return_value=data):
                with self.assertRaisesRegex(BootstrapError, "divalidasi secara lokal"):
                    client.sync_batch(original, store)
            self.assertEqual(original.tip.height, 0)
            self.assertEqual(store.restore().accepted_blocks(), ())
            with patch.object(client, "_json", return_value={**data, "genesis": "0" * 64}):
                with self.assertRaisesRegex(BootstrapError, "Genesis"):
                    client.sync_batch(original, store)

    def test_miner_resyncs_stale_candidate_and_recovers_lost_ack(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            store = BlockStore(root / "replica.sqlite3", genesis=PUBLIC_TESTNET_GENESIS)
            with running_server(make_server(root / "bootstrap", port=0)) as url:
                client = BootstrapClient(url)
                submit = client.submit
                local_tips = []

                def race_and_lose_ack(block, height):
                    local_tip = store.restore().tip
                    self.assertEqual(local_tip.block.header.block_id, block.header.parent)
                    local_tips.append(local_tip.height)
                    if height == 1:
                        self.assertTrue(submit(self.first, 1))
                        return submit(block, height)
                    self.assertTrue(submit(block, height))
                    self.assertFalse(store.restore().knows(block.header.block_id))
                    raise BootstrapUnavailable("Lost acknowledgement after commit.")

                with ExitStack() as stack:
                    stack.enter_context(patch.object(client, "submit", side_effect=race_and_lose_ack))
                    stack.enter_context(patch("maxsave.public_miner.sleep"))
                    stack.enter_context(patch("maxsave.public_miner.randbits", return_value=0))
                    output = stack.enter_context(redirect_stdout(StringIO()))
                    stack.enter_context(redirect_stderr(StringIO()))
                    self.assertEqual(mine(client, store, ADDRESS, limit=1), 1)
                mined = json.loads(output.getvalue())
                self.assertEqual(local_tips, [0, 1])
                self.assertEqual((mined["height"], mined["reward_atoms"]), (2, PUBLIC_TESTNET_REWARD_ATOMS))
                self.assertEqual(mined["block"], self.second.header.block_id.hex())
                self.assertEqual(mined["balance"]["immature_atoms"], PUBLIC_TESTNET_REWARD_ATOMS)
                self.assertEqual(store.restore().tip.block, self.second)

    def test_cli_resumes_local_replica_and_counts_only_new_blocks(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            replica = root / "replica"
            with running_server(make_server(root / "bootstrap", port=0)) as url:
                args = ["--bootstrap", url, "--data-dir", str(replica), "--blocks", "1", ADDRESS]
                self.assertTrue(BootstrapClient(url).submit(self.first, 1))
                with redirect_stdout(StringIO()) as initial, redirect_stderr(StringIO()) as terminal:
                    main(args)
                first = json.loads(initial.getvalue())
                self.assertIn("Dibuat oleh Satoshi Sakurata", terminal.getvalue())
                self.assertEqual(first["height"], 2)
                self.assertFalse((replica / "wallet.pem").exists())
                with redirect_stdout(StringIO()) as resumed, redirect_stderr(StringIO()):
                    main(args)
                self.assertEqual(json.loads(resumed.getvalue())["height"], 3)
                self.assertEqual(BootstrapClient(url).status()["height"], 3)
            store = BlockStore(replica / "blocks.sqlite3", genesis=PUBLIC_TESTNET_GENESIS)
            self.assertEqual(store.restore().tip.height, 3)


if __name__ == "__main__":
    unittest.main()
