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
        for index in range(offset, min(offset+8, 182)):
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

    def test_watch_skips_idle_backup_and_selects_latest_common_boundary(self):
        calls, sleeps = [], []
        counts = iter([None, 119, 198])
        def request(url, path):
            self.assertEqual(path, "status")
            calls.append(url)
            status = dict(genesis=release.GENESIS.hex(), database_ok=True, emission_version=4)
            if url == release.URL:
                count = next(counts)
                if count is None:
                    raise TimeoutError()
                return dict(status, cached_blocks=count)
            return dict(status, journal_sequence=188, local_height=185)
        target = release.wait_for_height(self.start, request, 300, sleeps.append)
        self.assertEqual(sleeps,[300,300])
        self.assertEqual(calls,[release.URL]*3+[release.PUBLIC_BACKUP_URL])
        self.assertEqual(target,180)
        result = release.advance(self.start,self.request,self.build,self.verify,target)
        self.assertEqual(release.height(json.loads(result)),180)
        self.assertEqual(len(self.calls),180)

    def test_bulk_transport_only_changes_number_of_reads(self):
        seen = []
        def read(url, route):
            seen.append((url, route))
            if not route.endswith("&limit=60"):
                return self.request(url, route)
            start = int(route.split("=")[1].split("&")[0])
            rows = []
            for after in range(start, start+60, 8):
                rows.extend(self.request(url, "blocks?after="+str(after))["blocks"])
            return dict(blocks=rows[:60])

        statuses = {url: {"block_page_limit": 60}
                    for url in (release.URL, release.PUBLIC_BACKUP_URL)}
        raw = release.advance(self.start, read, self.build, self.verify, 180, statuses)
        self.assertEqual(len(seen), 6)
        self.assertEqual(len(self.calls), 180)
        self.assertEqual(raw, release.advance(self.start, self.request, self.build, self.verify, 180))
        with self.assertRaises(ValueError):
            release.advance(self.start, lambda *_: dict(blocks=[{}]*61),
                            self.build, self.verify, 180, statuses)

    def test_guards_before_rebuild(self):
        for target in [60,61,True,4140]:
            with self.assertRaises(ValueError):
                release.advance(self.start,self.request,self.build,self.verify,target)
        with self.assertRaises(ValueError):
            release.ready_height(self.start,lambda *_:dict(genesis="00"*32))
        self.assertFalse(self.calls)

    def test_output_never_replaces_another_candidate(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"candidate.json"
            release.write_candidate(path,b"first")
            with self.assertRaises(FileExistsError):
                release.write_candidate(path,b"second")
            self.assertEqual(path.read_bytes(),b"first")
            self.assertEqual(list(path.parent.iterdir()),[path])

    def test_atomic_candidate_publication_keeps_last_good_file(self):
        import tempfile
        def make(target):
            return release.advance(self.start,self.request,self.build,self.verify,target)
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            path=directory/"candidate-latest.json"
            with patch.object(release,"ready_height",return_value=120):
                self.assertTrue(release.publish_once(self.start,self.request,directory,make))
                first=path.read_bytes()
                self.assertFalse(release.publish_once(self.start,self.request,directory,self.fail))
            with patch.object(release,"ready_height",return_value=180):
                with self.assertRaises(TimeoutError):
                    release.publish_once(self.start,self.request,directory,
                                         lambda _: (_ for _ in ()).throw(TimeoutError()))
                self.assertEqual(path.read_bytes(),first)
                self.assertTrue(release.publish_once(self.start,self.request,directory,make))
            self.assertEqual(release.height(json.loads(path.read_bytes())),180)
