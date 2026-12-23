"""Snapshot a miner journal or stage a checked copy for offline replay."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import time


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024*1024), b""):
            result.update(block)
    return result.hexdigest()


def check(path):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("SQLite integrity failure")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Invalid references")
        if db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view')").fetchone():
            raise ValueError("Unexpected journal schema")
        count, first, last = db.execute("SELECT count(*), min(seq), max(seq) FROM lab_blocks").fetchone()
        if count and (first != 1 or last != count):
            raise ValueError("Incomplete journal sequence")
        pending = db.execute("SELECT count(*) FROM peer_outbox").fetchone()[0]
        if db.execute("SELECT 1 FROM peer_outbox o LEFT JOIN lab_blocks b ON b.block_id=o.block_id "
                      "WHERE b.block_id IS NULL LIMIT 1").fetchone():
            raise ValueError("Missing outgoing block")
        return dict(sequence=last or 0, pending=pending)


def stage(source, destination, expected=None):
    """Destination must be new. Only the final hard link publishes a usable file."""
    if source.is_symlink() or not source.is_file():
        raise ValueError("Expected a regular database")
    source = source.resolve()
    destination = destination.absolute()
    destination.mkdir(mode=0o700)
    target = destination / ("v2.sqlite3" if expected is not None else "snapshot.sqlite3")
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        path = Path(tmp).resolve()/"copy.sqlite3"
        if expected is None:
            deadline = time.monotonic()+120

            def progress(status, remaining, total):
                if time.monotonic() > deadline:
                    raise TimeoutError("Snapshot exceeded 120 seconds")

            with closing(sqlite3.connect(source.as_uri()+"?mode=ro", uri=True, timeout=2)) as src, \
                    closing(sqlite3.connect(str(path))) as dst:
                src.backup(dst, pages=256, progress=progress)
                if dst.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                    raise ValueError("Snapshot is not self-contained")
        else:
            shutil.copyfile(source, path)
            if digest(path) != expected:
                raise ValueError("Snapshot digest mismatch")
        result = check(path)
        os.chmod(path, 0o600)
        with path.open("rb+") as stream:
            os.fsync(stream.fileno())
        result["sha256"] = digest(path)
        os.link(path, target)
    if os.name == "posix":
        for directory in (destination, destination.parent):
            fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("new_directory", type=Path)
    parser.add_argument("--restore-sha256", help="Digest recorded separately at backup time")
    options = parser.parse_args()
    print(json.dumps(stage(options.source, options.new_directory, options.restore_sha256)))
