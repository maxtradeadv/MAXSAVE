"""Active-branch replay checkpoints for local test peers."""
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .core import Block, FORMAT, GENESIS, MAX_PAYLOAD
from .peer import LENGTH, LocalPeer


MARKER = b"MSVSNAPSHOT\x01" + GENESIS.header.block_id
ALL_BLOCKS_MARKER = b"MSVSNAPSHOT\x02" + GENESIS.header.block_id


def save_checkpoint(peer, path, *, replace=True):
    _write_checkpoint(path, MARKER[:-32] + peer.genesis_id, peer.active_blocks(), replace=replace)


def save_accepted_blocks(path, blocks, *, genesis=GENESIS):
    _write_checkpoint(path, ALL_BLOCKS_MARKER[:-32] + genesis.header.block_id, blocks)


def _write_checkpoint(path, marker, blocks, *, replace=True):
    path = Path(path)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(marker)
            stream.write(LENGTH.pack(len(blocks)))
            for block in blocks:
                data = block.encode()
                stream.write(LENGTH.pack(len(data)))
                stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            if replace:
                temporary.replace(path)
            else:
                os.link(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def _read(stream, count):
    data = stream.read(count)
    if len(data) != count:
        raise ValueError("truncated checkpoint")
    return data


def load_checkpoint(path, *, genesis=GENESIS):
    """Validate and replay the checkpoint into a fresh peer."""
    peer = LocalPeer(genesis=genesis)
    active_marker = MARKER[:-32] + peer.genesis_id
    all_marker = ALL_BLOCKS_MARKER[:-32] + peer.genesis_id
    with Path(path).open("rb") as stream:
        marker = _read(stream, len(MARKER))
        if marker not in (active_marker, all_marker):
            raise ValueError("invalid checkpoint marker")
        count, = LENGTH.unpack(_read(stream, LENGTH.size))
        for _ in range(count):
            size, = LENGTH.unpack(_read(stream, LENGTH.size))
            if not FORMAT.size <= size <= FORMAT.size + MAX_PAYLOAD:
                raise ValueError("invalid checkpoint block size")
            block = Block.decode(_read(stream, size))
            if marker == active_marker:
                peer.add_on_tip(block)
            else:
                peer.add(block)
        if stream.read(1):
            raise ValueError("unexpected trailing checkpoint bytes")
    return peer
