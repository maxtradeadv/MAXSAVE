from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from functools import lru_cache
from http.client import HTTPConnection
import json
from pathlib import Path
import socket
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch

from maxsave import bootstrap
from maxsave.block_store import BlockStore
from maxsave.core import Block
from maxsave.ledger import encode_payload
from maxsave.miner import search
from maxsave.network import PUBLIC_TESTNET_GENESIS, PUBLIC_TESTNET_MAX_BLOCKS, PUBLIC_TESTNET_TARGET


GENESIS = PUBLIC_TESTNET_GENESIS.header.block_id
OCTET_STREAM = {"Content-Type": "application/octet-stream"}


@lru_cache(maxsize=16)
def candidate(parent, owner="11" * 32):
    block = search(parent, encode_payload(owner, 0, []), target=PUBLIC_TESTNET_TARGET,
                   attempts=1 << 20)
    if block is None:
        raise AssertionError("public testnet fixture nonce search exhausted")
    return block


@contextmanager
def running(directory):
    with bootstrap.make_server(directory, port=0) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def request(server, method, path, body=None, headers=None):
    connection = HTTPConnection(*server.server_address, timeout=3)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, json.loads(response.read()), response.headers
    finally:
        connection.close()


def post(server, block):
    return request(server, "POST", "/v1/blocks", block.encode(), OCTET_STREAM)


class BootstrapTests(unittest.TestCase):
    def test_status_page_and_restart_share_the_canonical_chain(self):
        with TemporaryDirectory() as directory:
            with running(directory) as server:
                code, status, headers = request(server, "GET", "/v1/status")
                self.assertEqual(code, 200)
                self.assertEqual(status, {"protocol": bootstrap.PROTOCOL, "genesis": GENESIS.hex(),
                                          "height": 0, "tip": GENESIS.hex(),
                                          "max_height": PUBLIC_TESTNET_MAX_BLOCKS})
                self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
                self.assertEqual(headers["Cache-Control"], "no-store")

                parent = GENESIS
                blocks = []
                for height in range(1, 11):
                    block = candidate(parent)
                    parent = block.header.block_id
                    blocks.append(block)
                    code, status, _ = post(server, block)
                    self.assertEqual((code, status["height"], status["tip"]),
                                     (200, height, parent.hex()))

                code, page, _ = request(server, "GET", f"/v1/blocks?after={GENESIS.hex()}")
                first_page = blocks[:bootstrap.BLOCK_BATCH_SIZE]
                self.assertEqual(code, 200)
                self.assertEqual(page, {"genesis": GENESIS.hex(), "height": 10, "tip": parent.hex(),
                                        "parent": GENESIS.hex(),
                                        "blocks": [block.encode().hex() for block in first_page]})
                cursor = first_page[-1].header.block_id.hex()
                code, page, _ = request(server, "GET", f"/v1/blocks?after={cursor}")
                self.assertEqual((code, page["parent"], page["blocks"]),
                                 (200, cursor, [block.encode().hex() for block in blocks[8:]]))
                self.assertEqual(request(server, "GET", f"/v1/blocks?after={parent.hex()}")[1]["blocks"], [])

            with running(directory) as server:
                self.assertEqual(request(server, "GET", "/v1/status")[1], status)
                self.assertEqual(post(server, blocks[0])[:2], (200, status))
            store = BlockStore(Path(directory) / "blocks.sqlite3", genesis=PUBLIC_TESTNET_GENESIS)
            self.assertEqual(store.restore().active_blocks(), tuple(blocks))

    def test_invalid_stale_and_over_limit_submissions_do_not_change_tip(self):
        with TemporaryDirectory() as directory, patch.object(bootstrap, "PUBLIC_TESTNET_MAX_BLOCKS", 1):
            with running(directory) as server:
                first = candidate(GENESIS)
                other = candidate(GENESIS, "22" * 32)
                invalid = replace(first, header=replace(first.header, target=first.header.target + 1))
                self.assertEqual(post(server, PUBLIC_TESTNET_GENESIS)[0], 400)
                self.assertEqual(post(server, invalid)[0], 400)
                self.assertEqual(post(server, first)[0], 200)
                stale_code, stale, _ = post(server, other)
                self.assertEqual(stale_code, 409)
                self.assertIn("current tip", stale["error"])
                reusing_header = Block(first.header, b"wrong body")
                self.assertEqual(post(server, reusing_header)[0], 400)
                over_limit = candidate(first.header.block_id)
                cap_code, cap, _ = post(server, over_limit)
                self.assertEqual(cap_code, 409)
                self.assertIn("height limit", cap["error"])
                self.assertEqual(post(server, first)[0], 200)
                self.assertEqual(request(server, "GET", f"/v1/blocks?after={other.header.block_id.hex()}")[0], 409)
                code, status, _ = request(server, "GET", "/v1/status")
                self.assertEqual((code, status["height"], status["tip"]), (200, 1, first.header.block_id.hex()))

    def test_request_contract_rejects_malformed_query_and_body_headers(self):
        with TemporaryDirectory() as directory, running(directory) as server:
            self.assertEqual(request(server, "GET", "/missing")[0], 404)
            for query in ("", "?after=invalid", f"?after={GENESIS.hex()}&after={GENESIS.hex()}"):
                with self.subTest(query=query):
                    self.assertEqual(request(server, "GET", "/v1/blocks" + query)[0], 400)

            for headers in ({}, {**OCTET_STREAM, "Transfer-Encoding": "chunked"},
                            {**OCTET_STREAM, "Content-Length": str(bootstrap.MAX_BLOCK_BYTES + 1)}):
                with self.subTest(headers=headers):
                    self.assertEqual(request(server, "POST", "/v1/blocks", headers=headers)[0], 400)
            self.assertEqual(request(server, "POST", "/v1/blocks", b"abc", OCTET_STREAM)[0], 400)

    def test_competing_concurrent_posts_commit_only_one_candidate(self):
        with TemporaryDirectory() as directory:
            competitors = (candidate(GENESIS), candidate(GENESIS, "22" * 32))
            with running(directory) as server, ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda block: post(server, block), competitors))
                self.assertEqual(sorted(result[0] for result in results), [200, 409])
                index = next(index for index, result in enumerate(results) if result[0] == 200)
                accepted = competitors[index]
                status = request(server, "GET", "/v1/status")[1]
                self.assertEqual((status["height"], status["tip"]), (1, accepted.header.block_id.hex()))
            store = BlockStore(Path(directory) / "blocks.sqlite3", genesis=PUBLIC_TESTNET_GENESIS)
            self.assertEqual(store.restore().active_blocks(), (accepted,))

    def test_loopback_binding_and_database_writer_are_exclusive(self):
        with TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "loopback"):
                bootstrap.make_server(directory, host="0.0.0.0", port=0)
            with bootstrap.make_server(directory, port=0), self.assertRaises(sqlite3.OperationalError):
                bootstrap.make_server(directory, port=0)
            with bootstrap.make_server(directory, port=0) as server:
                self.assertEqual(server.status()["height"], 0)

    def test_concurrency_limit_recovers_after_absolute_request_deadline(self):
        started = Event()
        setup = bootstrap.Handler.setup

        def record_start(handler):
            setup(handler)
            started.set()

        with TemporaryDirectory() as directory:
            with patch.object(bootstrap, "MAX_CONCURRENT_REQUESTS", 1), \
                 patch.object(bootstrap, "REQUEST_TIMEOUT", 1), \
                 patch.object(bootstrap.Handler, "setup", record_start), running(directory) as server:
                with socket.create_connection(server.server_address, timeout=3) as slow:
                    slow.sendall(b"GET /v1/status HTTP/1.1\r\nHost: localhost\r\n")
                    self.assertTrue(started.wait(2))
                    with socket.create_connection(server.server_address, timeout=3) as overflow:
                        with overflow.makefile("rb") as response:
                            self.assertIn(b"503", response.readline())
                            self.assertIn(b"Retry-After: 1", response.read())
                    self.assertEqual(slow.recv(1), b"")
                self.assertTrue(server._slots.acquire(timeout=2))
                server._slots.release()
                self.assertEqual(request(server, "GET", "/v1/status")[0], 200)


if __name__ == "__main__":
    unittest.main()
