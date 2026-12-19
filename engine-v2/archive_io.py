"""Atomic local files and public archive ranges only."""
import os
from pathlib import Path
import tempfile
from rolling_state import block_id

CHUNK = 256*1024


def atomic(path, data):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.replace(temp, path)
            if hasattr(os, "O_DIRECTORY"):
                fd = os.open(str(path.parent), os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        finally:
            if temp.exists():
                temp.unlink()


def read_small(path, limit=16384):
    with Path(path).open("rb") as stream:
        data = stream.read(limit+1)
    if not 0 < len(data) <= limit:
        raise ValueError("invalid file size")
    return data


def serve(root, route, query):
    from urllib.parse import parse_qs
    from rolling_archive import offer
    if route=="ledger-snapshot":
        from ledger_snapshot import serve as snapshot_range
        return snapshot_range(root,query)
    if route!="archive":
        raise ValueError("unknown resource")
    args = parse_qs(query, strict_parsing=True, keep_blank_values=True, max_num_fields=3)
    if "end" not in args or any(len(v)!=1 for v in args.values()):
        raise ValueError("invalid archive query")
    end = int(args.pop("end")[0])
    offset = digest = None
    if args:
        if set(args) != {"offset","digest"}:
            raise ValueError("invalid range")
        offset, digest = int(args["offset"][0]), args["digest"][0]
        block_id(digest)
    return offer(root/"archive",end,offset,digest)
