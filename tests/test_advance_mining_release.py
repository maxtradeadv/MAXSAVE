"""Release preparation uses the real ledger with a test-only proof backend."""
import base64
import json
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import advance_mining_release as release


class AdvanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = release.read_release(release.GENESIS)
        by_id = {r[0]: (r[1], f) for r, f in zip(data["entries"], data["frames"])}
        path = []
        tip = data["tip"]
        while tip in by_id:
            tip, frame = by_id[tip]
            path.append(frame)
        cls.path = path[::-1]
        cls.build = staticmethod(runpy.run_path(str(ROOT/"scripts/build-mining-checkpoint.py"))["build"])

    def setUp(self):
        self.calls = []
        self.start = json.loads(self.build(self.path[:60], self.verify, 60, list(range(60))))
        self.calls.clear()

    def verify(self, key, raw):
        self.calls.append(raw)
        return bytes(32)

    def request(self, url, route):
        offset = int(route.split("=")[1])
        blocks = []
        for index in range(offset, min(offset+8, 122)):
            data = self.path[index]
            header = release.ResearchHeader.decode(base64.b64decode(data)[:120])
            blocks.append(dict(seq=index+1, data=data, id=header.block_id.hex()))
        return dict(blocks=blocks)

    def test_next_boundary_rebuilds_from_raw_frames(self):
        self.start["entries"][-1][7] = "0"
        result = release.advance(self.start, self.request, self.build, self.verify)
        self.assertEqual(len(self.calls), 120)
        self.assertEqual(result, self.build(self.path[:120], self.verify, 120, list(range(120))))
        self.assertEqual(release.height(json.loads(result)), 120)

    def test_reject_bad_backup_before_replay(self):
        for mode in ("gap", "empty", "duplicate", "wrong_id", "bad_boundary"):
            def request(url, route):
                page = self.request(url, route)
                if url == release.PUBLIC_BACKUP_URL:
                    rows = page["blocks"]
                    if mode == "gap":
                        rows[1]["seq"] += 1
                    elif mode == "empty":
                        rows.clear()
                    elif mode == "duplicate":
                        rows[1] = dict(rows[0], seq=rows[1]["seq"])
                    elif mode == "wrong_id":
                        rows[1]["id"] = "00"*32
                    else:
                        rows[0] = dict(rows[1], seq=rows[0]["seq"])
                return page
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                release.advance(self.start, request, self.build, self.verify)
            self.assertFalse(self.calls)

    def test_unverified_or_oversize_state_cannot_be_published(self):
        def reject(*args):
            raise ValueError("invalid proof")
        with self.assertRaisesRegex(ValueError, "invalid proof"):
            release.advance(self.start, self.request, self.build, reject)
        with patch.object(release, "LIMIT", 1), self.assertRaisesRegex(ValueError, "limit"):
            release.advance(self.start, self.request, self.build, self.verify)
