"""Active-branch replay checkpoints for local test peers."""
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .core import Block, FORMAT, GENESIS, MAX_PAYLOAD
from .peer import LENGTH, LocalPeer


MARKER = b"MSVSNAPSHOT\x01" + GENESIS.header.block_id


def save_checkpoint(peer, path):
    path = Path(path)
    blocks = peer.active_blocks()
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(MARKER)
            stream.write(LENGTH.pack(len(blocks)))
            for block in blocks:
                data = block.encode()
                stream.write(LENGTH.pack(len(data)))
                stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def _read(stream, count):
    data = stream.read(count)
    if len(data) != count:
        raise ValueError("truncated checkpoint")
    return data


def load_checkpoint(path):
    """Validate and replay the checkpoint into a fresh peer."""
    peer = LocalPeer()
    with Path(path).open("rb") as stream:
        if _read(stream, len(MARKER)) != MARKER:
            raise ValueError("invalid checkpoint marker")
        count, = LENGTH.unpack(_read(stream, LENGTH.size))
        for _ in range(count):
            size, = LENGTH.unpack(_read(stream, LENGTH.size))
            if not FORMAT.size <= size <= FORMAT.size + MAX_PAYLOAD:
                raise ValueError("invalid checkpoint block size")
            peer.add_on_tip(Block.decode(_read(stream, size)))
        if stream.read(1):
            raise ValueError("unexpected trailing checkpoint bytes")
    return peer
