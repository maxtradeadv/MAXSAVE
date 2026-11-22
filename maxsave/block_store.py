"""Incremental SQLite storage for standalone loopback nodes."""
from contextlib import closing
import sqlite3

from .core import Block
from .peer import LocalPeer


_UNCHANGED = object()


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

            connection.execute("""
                CREATE TABLE IF NOT EXISTS pending_transfer (
                    slot INTEGER PRIMARY KEY CHECK (slot = 1),
                    data TEXT NOT NULL
                )
            """)

            connection.execute("""
                CREATE TABLE IF NOT EXISTS wallet_reward_policy (
                    slot INTEGER PRIMARY KEY CHECK (slot = 1),
                    cutoff INTEGER NOT NULL
                )
            """)

    def reward_cutoff(self):
        with closing(sqlite3.connect(self.path)) as connection:
            row = connection.execute("SELECT cutoff FROM wallet_reward_policy WHERE slot = 1").fetchone()
        return row[0] if row else None

    def pending(self):
        with closing(sqlite3.connect(self.path)) as connection:
            row = connection.execute("SELECT data FROM pending_transfer WHERE slot = 1").fetchone()
        return row[0] if row else None

    def clear_pending(self):
        with closing(sqlite3.connect(self.path, timeout=1)) as connection, connection:
            connection.execute("DELETE FROM pending_transfer WHERE slot = 1")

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

    def append(self, block, *, pending=None, reward_cutoff=_UNCHANGED):
        try:
            with closing(sqlite3.connect(self.path, timeout=1)) as connection, connection:
                connection.execute("PRAGMA synchronous = FULL")
                if pending is not None:
                    removed = connection.execute(
                        "DELETE FROM pending_transfer WHERE slot = 1 AND data = ?", (pending,),
                    )
                    if removed.rowcount != 1:
                        raise ValueError("Antrean transfer berubah. Coba tambang lagi.")
                if reward_cutoff is None:
                    connection.execute("DELETE FROM wallet_reward_policy WHERE slot = 1")
                elif reward_cutoff is not _UNCHANGED:
                    connection.execute(
                        "INSERT OR REPLACE INTO wallet_reward_policy(slot, cutoff) VALUES (1, ?)",
                        (reward_cutoff,),
                    )
                connection.execute("INSERT INTO blocks(data) VALUES (?)", (block.encode(),))
        except sqlite3.Error as exc:
            raise OSError("block store commit failed") from exc
