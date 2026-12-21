import base64
import zlib
from urllib.error import HTTPError
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import mesh_release as release
from scripts.mesh_loopback_test import check_target


class IndependentStartup(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root / "home" / "public-release-v1.json"
        self.fixture = b"fixture"
        release.public_bytes.cache_clear()
        self.addCleanup(release.public_bytes.cache_clear)
        for override in (
            patch.object(release.release, "FILE", self.root / "missing.json"),
            patch.object(release.release, "PIN", hashlib.sha256(self.fixture).hexdigest()),
            patch.object(release, "cache_path", return_value=self.cache),
            patch.object(release, "CHUNK", 4),
            patch.object(release, "sleep"),
            patch.object(release, "monotonic", return_value=1),
        ):
            override.start()
            self.addCleanup(override.stop)
        sessions = patch("scripts.peer_transport.Sessions")
        self.sessions = sessions.start()
        self.addCleanup(sessions.stop)
        self.client = self.sessions.return_value

    def reply(self, url, route):
        offset = int(route.split("offset=")[1])
        payload = zlib.compress(self.fixture) if route.startswith(release.COMPACT) else self.fixture
        raw = payload[offset:offset+4]
        return dict(genesis=release.GENESIS.hex(), size=len(payload), offset=offset,
                    data=base64.b64encode(raw).decode())

    def test_only_initial_404_allows_legacy_transfer(self):
        def old(url, route):
            if route.startswith(release.COMPACT):
                raise HTTPError(route, 404, "legacy", {}, None)
            return self.reply(url, route)
        self.client.request.side_effect = old
        self.assertTrue(release.recover_release(["old"], 16384))
        self.assertEqual(self.cache.read_bytes(), self.fixture)

        def interrupted(route):
            if route.endswith("offset=0"):
                return self.reply("new", route)
            raise HTTPError(route, 404, "missing", {}, None)
        with self.assertRaises(HTTPError):
            release.fetch(interrupted, compact=True)

    def test_bounded_single_stream_and_pin(self):
        packed = zlib.compress(self.fixture)
        self.assertEqual(release.unpack(packed), self.fixture)
        for data in (packed[:-1], packed + packed, zlib.compress(b"wrong"), b"broken"):
            with self.assertRaises(ValueError):
                release.unpack(data)
        with patch.object(release, "LIMIT", 32):
            with self.assertRaisesRegex(ValueError, "boundary"):
                release.unpack(zlib.compress(bytes(2048)))

    def test_failed_source_then_cache_without_network(self):
        def request(url, route):
            if url == "first" and route.endswith("offset=4"):
                raise TimeoutError()
            return self.reply(url, route)
        self.client.request.side_effect = request
        self.assertTrue(release.recover_release(["first", "second"], 16384))
        self.assertEqual(self.cache.read_bytes(), self.fixture)
        self.client.close.assert_called_once()
        self.assertTrue(release.sleep.called)
        self.sessions.reset_mock()
        release.public_bytes.cache_clear()
        self.assertFalse(release.recover_release(["second"], 16384))
        self.sessions.assert_not_called()

    def test_refused_seeds_do_not_spend_payload_intervals(self):
        def request(url, route):
            if url != "live":
                raise ConnectionRefusedError()
            return self.reply(url, route)
        self.client.request.side_effect = request
        endpoints = [str(n) for n in range(7)] + ["live"]
        self.assertTrue(release.recover_release(endpoints, 16384))
        self.assertEqual(self.cache.read_bytes(), self.fixture)
        self.assertEqual(self.client.request.call_count, 7 + (len(zlib.compress(self.fixture))+3)//4)
        self.assertEqual(release.sleep.call_count, (len(zlib.compress(self.fixture))-1)//4)

    def test_wrong_content_never_written(self):
        def request(url, route):
            row = self.reply(url, route)
            if row["offset"] == 0:
                row["data"] = base64.b64encode(b"xxxx").decode()
            return row
        self.client.request.side_effect = request
        with self.assertRaisesRegex(ValueError, "pinned release"):
            release.recover_release(["first"], 1048576)
        self.assertFalse(self.cache.exists())
        self.client.close.assert_called_once()

    def test_missing_peers_preserve_existing_file(self):
        self.cache.parent.mkdir()
        self.cache.write_bytes(b"old")
        self.client.request.side_effect = OSError()
        with self.assertRaises(ValueError):
            release.recover_release(["first", "second"], 1048576)
        self.assertEqual(self.cache.read_bytes(), b"old")
        self.assertEqual(self.client.request.call_count, 2)

    def test_fixture_network_scope(self):
        check_target("socket.getaddrinfo", ("127.0.0.1", 7777), 7777)
        check_target("socket.connect", (None, ("127.0.0.1", 7777)), 7777)
        for event, args in [("socket.connect", (None, ("127.0.0.1", 8888))),
                            ("socket.getaddrinfo", ("github.com", 443)),
                            ("socket.sendto", (None, ("192.0.2.1", 7777)))]:
            with self.assertRaises(PermissionError):
                check_target(event, args, 7777)

    def test_complementary_sources_without_restarting(self):
        calls = []
        def read(url, route):
            offset = int(route.split("offset=")[1])
            calls.append((url, offset))
            if (offset // 4) % 2 != {"a": 0, "b": 1}[url]:
                raise TimeoutError()
            return self.reply(url, route)
        self.assertEqual(release.fetch_sources(["a", "a", "b"], read), self.fixture)
        self.assertEqual(calls, [("a", 0), ("b", 4), ("a", 8), ("b", 12)])

    def test_timeout_retries_same_range_and_preserves_pacing(self):
        calls = []
        def read(url, route):
            offset = int(route.split("offset=")[1])
            calls.append((url, offset))
            if url == "b":
                raise TimeoutError()
            return self.reply(url, route)
        self.client.request.side_effect = read
        self.assertTrue(release.recover_release(["a", "b"], 16384))
        self.assertEqual(calls, [("a", 0), ("b", 4), ("a", 4), ("a", 8), ("a", 12)])
        self.assertEqual(release.sleep.call_count, len(calls)-1)

    def test_mixed_corruption_restarts_single_source(self):
        calls = []
        def read(url, route):
            row = self.reply(url, route)
            calls.append((url, row["offset"]))
            if url == "b" and row["offset"] == 4:
                row["data"] = base64.b64encode(b"xxxx").decode()
            return row
        self.assertEqual(release.fetch_sources(["a", "b"], read), self.fixture)
        self.assertEqual(calls[-4:], [("a", i) for i in (0, 4, 8, 12)])

    def test_malformed_range_ignored_and_no_partial_cache(self):
        def read(url, route):
            row = self.reply(url, route)
            if url == "a" and row["offset"] == 0:
                return row
            return dict(row, offset=0 if row["offset"] else 4)
        self.client.request.side_effect = read
        with self.assertRaisesRegex(ValueError, "pinned release"):
            release.recover_release(["a", "b"], 1048576)
        self.assertFalse(self.cache.exists())
        self.assertLessEqual(self.client.request.call_count, 6)

    def test_late_legacy_peer_restarts_without_splicing_encodings(self):
        calls = []
        def read(url, route):
            offset = int(route.split("offset=")[1])
            compact = route.startswith(release.COMPACT)
            calls.append((url, compact, offset))
            if url == "legacy" and compact:
                raise HTTPError(route, 404, "legacy", {}, None)
            if url == "new" and offset:
                raise TimeoutError()
            return self.reply(url, route)
        self.assertEqual(release.fetch_sources(["new", "legacy"], read), self.fixture)
        self.assertEqual(calls, [("new", True, 0), ("legacy", True, 4), ("new", True, 4),
                                 ("legacy", True, 0), ("legacy", False, 0), ("legacy", False, 4)])

    def test_incompatible_encoders_restart_from_one_peer(self):
        def read(url, route):
            row = self.reply(url, route)
            if url == "a":
                if row["offset"]:
                    raise TimeoutError()
                row["size"] += 1
            return row
        self.assertEqual(release.fetch_sources(["a", "b"], read), self.fixture)
