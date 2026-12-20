"""Formatter coverage only. Native verification is exercised by release preparation."""
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import prepare_release_bundle as bundle


class ReviewFilesTest(unittest.TestCase):
    def test_consistent_rotation_and_reject_misalignment(self):
        old = bundle.pinned.read_release(bundle.advance.GENESIS)
        count = old["cursor"]
        side = len(old["backupOrder"]) - count
        current = json.loads(json.dumps(old))
        for i in range(60):
            entry = list(old["entries"][count-1])
            entry[:2] = [f"{i:064x}", current["tip"]]
            current["tip"] = current["lastId"] = entry[0]
            current["entries"].insert(count+i, entry)
            current["frames"].insert(count+i, old["frames"][count-1])
        current["cursor"] += 60
        current["backupOrder"] = [j if j<count else j+60 for j in old["backupOrder"]]
        current["backupOrder"].extend(range(count, count+60))
        raw = json.dumps(current).encode()
        files = bundle.review_files(old, raw)
        digest = hashlib.sha256(raw).hexdigest()
        for name in ("engine-v2/release_checkpoint.py","research/mobile-miner/chainstate-cache.mjs"):
            self.assertIn(digest.encode(), files[name])
            self.assertIn(str(count+60).encode(), files[name])
            self.assertIn(str(count+60+side).encode(), files[name])
        meta = json.loads(files["tests/release_expectations.json"])
        self.assertEqual(meta["height"],meta["previousHeight"]+60)
        self.assertEqual(meta["previousPin"],bundle.pinned.PIN)
        current["cursor"] -= 1
        with self.assertRaises(ValueError):
            bundle.review_files(old, json.dumps(current).encode())

    def test_not_due_never_starts_native(self):
        with patch.object(sys,"argv",["prepare","--native","unused","unused-review-dir"]), \
                patch.object(bundle.advance,"ready_height",return_value=None), \
                patch.object(bundle.advance,"build_native") as native:
            bundle.main()
            native.assert_not_called()
