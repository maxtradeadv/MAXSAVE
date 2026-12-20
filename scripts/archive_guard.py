"""Separate, opt-in, single-checkpoint replica for the local archive follower."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys
from time import sleep
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"engine-v2")]
from scripts.check_progress import inspect_progress, no_replay
from chainstate_store import rules_fingerprint
from rolling_state import encode, resume, unpack, INTERVAL, LIMIT, block_id
from archive_io import read_small
import ledger_snapshot
import rolling_archive as archive
from pow_header_candidate import ResearchHeader

FILE = "archive-guard.sqlite3"


def decode(blob, secret, rules):
    chain = resume(blob, secret, rules, no_replay)
    if not chain.head.height or chain.head.height % INTERVAL:
        raise ValueError("guard is not at a checkpoint")
    return chain


def load(db, secret, rules):
    row = db.execute("SELECT data FROM checkpoint WHERE id=1 AND length(data)<=?", (LIMIT+32,)).fetchone()
    if not row or not isinstance(row[0], bytes):
        raise ValueError("missing or oversized guard checkpoint")
    return decode(row[0], secret, rules), row[0]


def compare(old, new):
    h = old.head.height
    if h > new.head.height:
        raise ValueError("checkpoint rollback detected")
    if old.tip not in new.entries or new.entries[old.tip].height != h:
        raise ValueError("branch conflict or guard outside retained history")
    if h == new.head.height and encode(old, old.tip) != encode(new, new.tip):
        raise ValueError("checkpoint state conflict")
    return h < new.head.height


def replicate(db, store, progress, candidate, *, initialize=False):
    if not candidate or candidate.head.height != progress.head.height//INTERVAL*INTERVAL:
        raise ValueError("no consistent candidate")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if initialize:
            db.execute("CREATE TABLE checkpoint(id INTEGER PRIMARY KEY CHECK(id=1), data BLOB NOT NULL)")
        else:
            previous, _ = load(db, store.secret, store.rules)
            if not compare(previous, candidate):
                return False
        blob, = store.db.execute("SELECT data FROM slots WHERE name='candidate'").fetchone()
        db.execute("INSERT OR REPLACE INTO checkpoint VALUES(1,?)", (blob,))
        saved, check = load(db, store.secret, store.rules)
        if saved.tip != candidate.tip or check != blob:
            raise ValueError("guard readback failed")
    return True


def segment_tip(root, chain, end):
    """Link any suffix beyond the checkpoint context through bounded staging."""
    if chain.head.height-end < len(chain.window):
        return chain.ancestor_header(chain.tip, end).block_id
    uri = (root/"archive-audit"/"audit.sqlite3").as_uri()+"?mode=ro"
    cursor = chain.tip
    expected = chain.head.height
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        rows = db.execute("SELECT height,frame FROM spool WHERE height>? AND height<=? "
                          "AND length(frame)<=? ORDER BY height DESC", (end, expected, archive.MAX_FRAME))
        for height, frame in rows:
            parent = ResearchHeader.decode(frame[:120]).parent
            if height != expected or archive.check_frame(frame, parent) != cursor:
                raise ValueError("unlinked staging frame")
            cursor, expected = parent, expected-1
    if expected != end:
        raise ValueError("missing staging history")
    return cursor


def mirror(root, chain, directory, count):
    """Walk backwards from an authenticated boundary, never trust a remote index."""
    end = chain.head.height//archive.SEGMENT*archive.SEGMENT
    if not end:
        raise ValueError("no completed segment at this checkpoint")
    source = root/"public-rolling"/"archive"
    dest = directory/"archive"
    if source.is_symlink() or dest.is_symlink() or source.resolve() == dest.resolve():
        raise ValueError("unsafe segment path")
    tip = segment_tip(root, chain, end)
    for _ in range(min(count, end//archive.SEGMENT)):
        meta = archive.offer(source, end)
        if (not isinstance(meta, dict) or meta.get("schema") != 1
                or meta.get("genesis") != chain.anchor_id.hex()
                or meta.get("start") != end-archive.SEGMENT+1 or meta.get("end") != end
                or meta.get("tip") != tip.hex() or type(meta.get("size")) is not int):
            raise ValueError("segment does not match authenticated tip")
        parent = block_id(meta["parent"])
        if end == archive.SEGMENT and parent != chain.anchor_id:
            raise ValueError("wrong first parent")
        obj = archive.object_path(source,meta["digest"])
        if obj.is_symlink() or not obj.is_file():
            raise ValueError("unsafe archive object")
        pointer = archive.index_path(dest,end)
        if pointer.is_symlink():
            raise ValueError("unsafe segment index")
        if pointer.exists():
            current = archive.offer(dest,end)
            if (current.get("tip") != tip.hex() or current.get("parent") != parent.hex()
                    or current.get("end") != end or current.get("start") != meta["start"]
                    or current.get("genesis") != chain.anchor_id.hex() or current.get("schema") != 1):
                raise ValueError("conflicting replica segment")
            existing = archive.object_path(dest,current["digest"])
            if existing.is_symlink() or not existing.is_file():
                raise ValueError("unsafe replica object")
            for _frame in archive.frames(existing,current):
                pass
        else:
            # Regenerate the canonical public object. Never copy arbitrary files or fields.
            archive.archive(dest,end,parent,tip,archive.frames(obj,meta))
        tip, end = parent, end-archive.SEGMENT


def export(db, root, native, directory, segments):
    key = root/"chainstate"/"chainstate.key"
    if key.is_symlink() or not key.is_file() or (os.name != "nt" and key.stat().st_mode & 0o077):
        raise ValueError("missing or unsafe local key")
    secret = read_small(key, 32)
    if len(secret) != 32:
        raise ValueError("invalid key")
    chain, blob = load(db, secret, rules_fingerprint(native))
    if segments and chain.head.height >= archive.SEGMENT:
        mirror(root, chain, directory, segments)
    raw = unpack(blob[32:])
    header = ledger_snapshot.describe(chain, raw)
    path = directory/ledger_snapshot.FILE
    if path.is_symlink():
        raise ValueError("unsafe public snapshot")
    if path.exists():
        previous = read_small(path, LIMIT+len(header))
        old_height, _, _, _ = ledger_snapshot.HEADER.unpack(previous[:len(header)])
        if previous == header+raw:
            return chain.head.height
        if old_height >= chain.head.height:
            raise ValueError("refusing to replace newer or conflicting public snapshot")
    ledger_snapshot.publish(directory, header, raw)
    if read_small(path, LIMIT+len(header)) != header+raw:
        raise ValueError("public snapshot readback failed")
    from scripts.state_commitment import commitment
    print("replica state", chain.head.height, commitment(chain), flush=True)
    return chain.head.height


def replicate_once(root, native, folder, public, segments=0):
    """Publish only after comparing local progress to the external high-water mark."""
    if public is None or not 0 <= segments <= 16:
        raise ValueError("invalid replica options")
    operate(root, native, folder, "update", public)
    return operate(root, native, folder, "export", public, segments)


def operate(root, native, folder, action, public=None, segments=0):
    if not 0 <= segments <= 16 or (segments and action != "export"):
        raise ValueError("select 0..16 segments for export only")
    root, folder = root.resolve(strict=True), folder.resolve(strict=True)
    if (root/"archive-audit"/"mismatch").exists():
        raise ValueError("archive quarantined")
    locations = [root, folder]
    if public is not None:
        locations.append(public.resolve(strict=True))
    for a in locations:
        if not a.is_dir() or any(a in b.parents for b in locations) or locations.count(a) > 1:
            raise ValueError("use separate existing directories for source, private guard and export")
    path = folder/FILE
    if path.is_symlink():
        raise ValueError("unsafe guard path")
    if action == "init":
        if path.exists():
            raise FileExistsError(path)
        # Build privately, then link without overwriting any concurrent initializer.
        with TemporaryDirectory(dir=folder) as tmp:
            staged = Path(tmp)/FILE
            with closing(sqlite3.connect(str(staged))) as db:
                db.execute("PRAGMA synchronous=FULL")
                def initialize(store, chain, candidate):
                    replicate(db, store, chain, candidate, initialize=True)
                _, height, _ = inspect_progress(root, native, archive=True, on_verified=initialize)
            if os.name != "nt":
                staged.chmod(0o600)
            os.link(staged, path)
            if hasattr(os, "O_DIRECTORY"):
                fd = os.open(str(folder), os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            return height
    if not path.is_file():
        raise ValueError("guard missing, check the independent volume")
    with closing(sqlite3.connect(path.as_uri()+"?mode=rw", uri=True, timeout=2)) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger'").fetchone():
            raise ValueError("unexpected guard trigger")
        if action == "export":
            if public is None:
                raise ValueError("specify an empty export directory")
            with db:
                db.execute("BEGIN IMMEDIATE")
                return export(db, root, native, public, segments)
        def verified(store, chain, candidate):
            replicate(db, store, chain, candidate)
        _, height, _ = inspect_progress(root, native, archive=True, on_verified=verified)
        return height


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["init","update","watch","export","replicate","watch-replica"])
    p.add_argument("--root", type=Path, default=Path.home()/".maxsave-archive")
    p.add_argument("--native", type=Path, required=True)
    p.add_argument("--guard", type=Path, required=True)
    p.add_argument("--public", type=Path)
    p.add_argument("--segments", type=int, default=0, help="Include up to 16 latest completed segments")
    a = p.parse_args()
    replica = a.action in ("replicate", "watch-replica")
    if (a.action == "export" or replica) != bool(a.public):
        p.error("--public is required for export and replication only")
    last = None
    while True:
        if replica:
            height = replicate_once(a.root, a.native, a.guard, a.public, a.segments)
        else:
            height = operate(a.root, a.native, a.guard, a.action, a.public, a.segments)
        if height != last:
            print("archive guard", a.action, height, flush=True)
            last = height
        if a.action not in ("watch", "watch-replica"):
            return
        sleep(300)


if __name__ == "__main__":
    main()
