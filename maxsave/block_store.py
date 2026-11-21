"""Incremental SQLite storage for standalone loopback nodes."""
from contextlib import closing
import sqlite3

from .core import Block
from .peer import LocalPeer


class BlockStore:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS blocks (
                    sequence INTEGER PRIMARY KEY,
                    data BLOB NOT NULL
                )
            """)

    def restore(self):
        with closing(sqlite3.connect(self.path)) as connection:
            return self._replay(connection)

    @staticmethod
    def _replay(connection):
        peer = LocalPeer()
        for data, in connection.execute("SELECT data FROM blocks ORDER BY sequence"):
            peer.add(Block.decode(data))
        return peer

    def import_branch(self, blocks):
        """Validate and append a parent-first branch in a single transaction."""
        with closing(sqlite3.connect(self.path, timeout=1)) as connection, connection:
            connection.execute("PRAGMA synchronous = FULL")
            connection.execute("BEGIN IMMEDIATE")
            peer = self._replay(connection)
            added = 0
            for block in blocks:
                block_id = block.header.block_id
                if peer.knows(block_id):
                    continue
                peer.add(block)
                connection.execute("INSERT INTO blocks(data) VALUES (?)", (block.encode(),))
                added += 1
        return peer, added

    def append(self, block):
        try:
            with closing(sqlite3.connect(self.path, timeout=1)) as connection, connection:
                connection.execute("PRAGMA synchronous = FULL")
                connection.execute("INSERT INTO blocks(data) VALUES (?)", (block.encode(),))
        except sqlite3.Error as exc:
            raise OSError("block store commit failed") from exc
