"""Content-addressed cold history. Archives are transport, never validation."""
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import tempfile

from pow_header_candidate import ResearchHeader
from pow_chain_candidate import ONLINE_ANCHOR
from archive_io import CHUNK, atomic, read_small
from rolling_state import canonical, block_id

SEGMENT = 10000
MAX_FRAME = 120 + 65536
MAX_FILE = SEGMENT*(MAX_FRAME+1024)
MAGIC = b"MSVARCH1"+ONLINE_ANCHOR
U32 = struct.Struct(">I")


def digest(path):
    result = sha256()
    with path.open("rb") as stream:
        for piece in iter(lambda:stream.read(CHUNK), b""):
            result.update(piece)
    return result.hexdigest()


def index_path(directory, end):
    if type(end) is not int or not 0 < end < 2**53 or end % SEGMENT:
        raise ValueError("invalid segment")
    return directory / ("%012d.json"%end)


def object_path(directory, name):
    block_id(name)
    return directory/(name+".zst")


def check_frame(frame, parent):
    if not 120<=len(frame)<=MAX_FRAME:
        raise ValueError("archive frame size")
    header = ResearchHeader.decode(frame[:120])
    if header.parent!=parent or header.payload_hash!=sha256(frame[120:]).digest():
        raise ValueError("archive linkage or payload")
    return header.block_id


def frames(path, meta):
    """Validate before consumption. The recipient must still verify every proof."""
    import zstandard as zstd
    if (path.stat().st_size!=meta["size"] or not 0<meta["size"]<=MAX_FILE or
            digest(path)!=meta["digest"]):
        raise ValueError("archive digest")
    parent = block_id(meta["parent"])
    decoder = zstd.ZstdDecompressor(max_window_size=1024)
    with path.open("rb") as stream:
        if stream.read(len(MAGIC))!=MAGIC:
            raise ValueError("archive genesis")
        for _ in range(SEGMENT):
            prefix = stream.read(4)
            if len(prefix)!=4:
                raise ValueError("short segment")
            size = U32.unpack(prefix)[0]
            if not 0<size<=MAX_FRAME+1024:
                raise ValueError("invalid compressed frame")
            piece = stream.read(size)
            if len(piece)!=size or not 120<=zstd.frame_content_size(piece)<=MAX_FRAME:
                raise ValueError("archive expansion")
            raw = decoder.decompress(piece,max_output_size=MAX_FRAME,allow_extra_data=False)
            parent = check_frame(raw,parent)
            yield raw
        if stream.read(1) or parent.hex()!=meta["tip"]:
            raise ValueError("archive end mismatch")


def archive(directory, end, parent, tip, source):
    """Publish only a complete, readable segment after the independent replay reaches end."""
    import zstandard as zstd
    pointer = index_path(directory,end)
    directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    cursor = parent
    compressor = zstd.ZstdCompressor(level=5, write_checksum=True)
    with tempfile.NamedTemporaryFile(dir=directory,delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(MAGIC)
            count = 0
            for frame in source:
                count += 1
                if count > SEGMENT:
                    raise ValueError("too many frames")
                cursor = check_frame(frame,cursor)
                piece = compressor.compress(frame)
                handle.write(U32.pack(len(piece)))
                handle.write(piece)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            if cursor!=tip or count!=SEGMENT:
                raise ValueError("incomplete segment")
            meta = dict(schema=1,genesis=ONLINE_ANCHOR.hex(),start=end-SEGMENT+1,end=end,
                        parent=parent.hex(),tip=tip.hex(),size=tmp.stat().st_size,digest=digest(tmp))
            for _ in frames(tmp,meta):
                pass
            os.replace(tmp,object_path(directory,meta["digest"]))
            atomic(pointer,canonical(meta))
            return meta
        finally:
            if tmp.exists():
                tmp.unlink()


def archive_journal(db,directory,end,tip):
    cursor = tip
    keys = []
    for _ in range(SEGMENT):
        keys.append(cursor)
        row = db.execute("SELECT raw FROM lab_blocks WHERE block_id=?",(cursor,)).fetchone()
        if not row:
            raise ValueError("incomplete local history")
        cursor = ResearchHeader.decode(row[0]).parent
    def source():
        for key in reversed(keys):
            raw,payload = db.execute("SELECT raw,payload FROM lab_blocks WHERE block_id=?",(key,)).fetchone()
            yield raw+payload
    return archive(directory,end,cursor,tip,source())


def offer(directory,end,offset=None,name=None):
    meta = json.loads(read_small(index_path(directory,end)))
    if offset is None:
        return meta
    if name!=meta["digest"] or not 0<=offset<meta["size"] or offset%CHUNK:
        raise ValueError("stale or malformed request")
    with object_path(directory,name).open("rb") as stream:
        stream.seek(offset)
        return dict(offset=offset,data=base64.b64encode(stream.read(CHUNK)).decode("ascii"))


class BadResume(ValueError):
    """The saved partial file was discarded. A fresh request can retry."""


def download(client,url,directory,end,parent,tip):
    """Parent and tip come from the caller's validated chain or pinned archive catalog."""
    meta = client.request(url,"archive?end=%d"%end)
    if not isinstance(meta, dict) or set(meta) != {
            "schema", "genesis", "end", "start", "parent", "tip", "size", "digest"}:
        raise ValueError("invalid segment manifest")
    if (meta["schema"]!=1 or meta["genesis"]!=ONLINE_ANCHOR.hex() or
            meta["end"]!=end or meta["start"]!=end-SEGMENT+1 or
            meta["parent"]!=parent.hex() or meta["tip"]!=tip.hex() or
            type(meta["size"]) is not int or not 0<meta["size"]<=MAX_FILE):
        raise ValueError("wrong archive bounds")
    pointer = index_path(directory,end)
    directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    dest = object_path(directory,meta["digest"])
    pending = dest.with_suffix(".part")
    if not dest.exists() or digest(dest)!=meta["digest"]:
        with pending.open("ab") as stream:
            offset = stream.tell()
            if offset>meta["size"] or (offset!=meta["size"] and offset%CHUNK):
                stream.truncate(0)
                offset=0
            resumed = offset > 0
            while offset<meta["size"]:
                page=client.request(url,"archive?end=%d&digest=%s&offset=%d"%(end,meta["digest"],offset))
                if (not isinstance(page, dict) or type(page.get("offset")) is not int
                        or not isinstance(page.get("data"), str)):
                    raise ValueError("invalid archive chunk")
                chunk=base64.b64decode(page["data"],validate=True)
                if page["offset"]!=offset or len(chunk)!=min(CHUNK,meta["size"]-offset):
                    raise ValueError("incomplete archive chunk")
                stream.write(chunk)
                offset+=len(chunk)
            stream.flush()
            os.fsync(stream.fileno())
        if digest(pending)!=meta["digest"]:
            pending.unlink()
            if resumed:
                raise BadResume("corrupt resumed download")
            raise ValueError("corrupt download")
        for _ in frames(pending,meta):
            pass
        os.replace(pending,dest)
    else:
        for _ in frames(dest,meta):
            pass
    atomic(pointer,canonical(meta))
    return meta
