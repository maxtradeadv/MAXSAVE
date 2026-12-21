"""Process death while publishing the desktop mesh bootstrap cache."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts import mesh_release


# Run every phase in a fresh interpreter to exclude in-memory cache hits.
CHILD = """
import base64
import os
from pathlib import Path
import sys
from unittest.mock import patch

from scripts import mesh_release as release

cache = Path(sys.argv[1])
phase = sys.argv[2]
raw = release.checked(release.release.FILE.read_bytes())
packed = release.compressed(raw)
release.release.FILE = cache.parent / "absent.json"
release.cache_path = lambda: cache
replace = os.replace


def publish(source, destination):
    if Path(destination) != cache:
        return replace(source, destination)
    if Path(source).read_bytes() != raw:
        raise RuntimeError("unexpected staged bytes")
    if phase == "before":
        os._exit(74)
    replace(source, destination)
    if phase == "after":
        os._exit(75)


def reply(url, route):
    if not route.startswith(release.COMPACT):
        raise RuntimeError("expected compact transfer")
    offset = int(route[len(release.COMPACT):])
    data = packed[offset:offset + release.CHUNK]
    return dict(offset=offset, size=len(packed), genesis=release.GENESIS.hex(),
                data=base64.b64encode(data).decode("ascii"))


with patch("scripts.peer_transport.Sessions") as sessions, patch.object(release, "sleep"):
    os.replace = publish
    sessions.return_value.request.side_effect = reply
    downloaded = release.recover_release(["fixture"], 524288)
    if phase == "offline":
        sessions.assert_not_called()
    if downloaded != (phase == "retry") or release.public_bytes() != raw:
        raise RuntimeError("unexpected restart state")
"""


class ReleaseCrash(unittest.TestCase):
    def phase(self, path, name, expected=0):
        result = subprocess.run([sys.executable, "-B", "-c", CHILD, str(path), name],
                                cwd=mesh_release.ROOT, timeout=30)
        self.assertEqual(result.returncode, expected, name)

    def test_restart_before_and_after_cache_replace(self):
        expected = mesh_release.checked(mesh_release.release.FILE.read_bytes())
        for stage, code in (("before", 74), ("after", 75)):
            with self.subTest(stage=stage), TemporaryDirectory() as directory:
                path = Path(directory) / "public-release-v1.json"
                path.write_bytes(b"stale")
                self.phase(path, stage, code)
                if stage == "before":
                    self.assertEqual(path.read_bytes(), b"stale")
                    self.phase(path, "retry")
                self.assertEqual(path.read_bytes(), expected)
                self.phase(path, "offline")
