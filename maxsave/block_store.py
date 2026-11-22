"""Incremental SQLite storage for standalone loopback nodes."""
from contextlib import closing
import sqlite3

from .core import Block, GENESIS
from .peer import LocalPeer


_UNCHANGED = object()
_BLOCK_ROWS = "SELECT data FROM blocks ORDER BY sequence"


class BlockStoreBusy(OSError):
    """SQLite could not acquire a lock before the write timeout."""


class BlockStore:
    def __init__(self, path, *, genesis=GENESIS):
        self.path = path
        self.genesis = genesis
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS network_identity (
                    slot INTEGER PRIMARY KEY CHECK (slot = 1),
                    genesis_id BLOB NOT NULL
                )
            """)
            row = connection.execute("SELECT genesis_id FROM network_identity WHERE slot = 1").fetchone()
            genesis_id = genesis.header.block_id
            if row is not None and row[0] != genesis_id:
                raise ValueError("Database belongs to a different MAXSAVE network.")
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

            connection.execute("""
                CREATE TABLE IF NOT EXISTS queued_transactions (
                    data BLOB PRIMARY KEY,
                    owner TEXT
                )
            """)

            if row is None:
                existing = connection.execute("SELECT 1 FROM blocks LIMIT 1").fetchone()
                if existing and genesis_id != GENESIS.header.block_id:
                    raise ValueError("Use a separate data directory for the isolated testnet.")
                connection.execute("INSERT INTO network_identity VALUES (1, ?)", (genesis_id,))

    def enable_concurrent_reads(self):
        with closing(sqlite3.connect(self.path)) as connection:
            mode, = connection.execute("PRAGMA journal_mode = WAL").fetchone()
        if mode != "wal":
            raise OSError(f"could not enable SQLite WAL mode: {mode}")

    def reward_cutoff(self):
        with closing(sqlite3.connect(self.path)) as connection:
            row = connection.execute("SELECT cutoff FROM wallet_reward_policy WHERE slot = 1").fetchone()
        return row[0] if row else None

    def pending(self):
        with closing(sqlite3.connect(self.path)) as connection:
            row = connection.execute("SELECT data FROM pending_transfer WHERE slot = 1").fetchone()
        return row[0] if row else None

    def queued_transactions(self, owner=None):
        with closing(sqlite3.connect(self.path)) as connection:
            if owner is not None:
                rows = connection.execute(
                    "SELECT data FROM queued_transactions WHERE owner = ? ORDER BY rowid", (owner,)
                )
            else:
                rows = connection.execute("SELECT data FROM queued_transactions ORDER BY rowid")
            return [data for data, in rows]

    def queue_transaction(self, data, owner=None):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if owner is not None and connection.execute(
                "SELECT 1 FROM queued_transactions WHERE owner = ?", (owner,)
            ).fetchone():
                raise ValueError("Wallet masih memiliki transfer menunggu blok.")
            if connection.execute("SELECT 1 FROM queued_transactions WHERE data = ?", (data,)).fetchone():
                if owner is not None:
                    connection.execute("UPDATE queued_transactions SET owner = ? WHERE data = ?", (owner, data))
                return
            if connection.execute("SELECT COUNT(*) FROM queued_transactions").fetchone()[0] >= 64:
                raise ValueError("Antrean transfer penuh.")
            connection.execute("INSERT INTO queued_transactions(data, owner) VALUES (?, ?)", (data, owner))

    def discard_transactions(self, transactions):
        if transactions:
            with closing(sqlite3.connect(self.path)) as connection, connection:
                connection.executemany("DELETE FROM queued_transactions WHERE data = ?",
                                       [(data,) for data in transactions])

    def clear_pending(self):
        with closing(sqlite3.connect(self.path, timeout=1)) as connection, connection:
            connection.execute("DELETE FROM pending_transfer WHERE slot = 1")

    def restore(self):
        with closing(sqlite3.connect(self.path)) as connection:
            rows = connection.execute(_BLOCK_ROWS).fetchall()
        # Release SQLite's read lock before validating the saved snapshot.
        return self._replay(rows)

    def _replay(self, rows):
        peer = LocalPeer(genesis=self.genesis)
        for data, in rows:
            peer.add(Block.decode(data))
        return peer

    def import_branch(self, blocks):
        """Validate and append a parent-first branch in a single transaction."""
        with closing(sqlite3.connect(self.path, timeout=1)) as connection, connection:
            connection.execute("PRAGMA synchronous = FULL")
            connection.execute("BEGIN IMMEDIATE")
            peer = self._replay(connection.execute(_BLOCK_ROWS))
            added = 0
            for block in blocks:
                block_id = block.header.block_id
                if peer.knows(block_id):
                    continue
                peer.add(block)
                connection.execute("INSERT INTO blocks(data) VALUES (?)", (block.encode(),))
                added += 1
        return peer, added

    def append(self, block, *, pending=None, queued=None, reward_cutoff=_UNCHANGED):
        try:
            with closing(sqlite3.connect(self.path, timeout=5)) as connection, connection:
                connection.execute("PRAGMA synchronous = FULL")
                if pending is not None:
                    removed = connection.execute(
                        "DELETE FROM pending_transfer WHERE slot = 1 AND data = ?", (pending,),
                    )
                    if removed.rowcount != 1:
                        raise ValueError("Antrean transfer berubah. Coba tambang lagi.")
                if queued is not None:
                    connection.execute("DELETE FROM queued_transactions WHERE data = ?", (queued,))
                if reward_cutoff is None:
                    connection.execute("DELETE FROM wallet_reward_policy WHERE slot = 1")
                elif reward_cutoff is not _UNCHANGED:
                    connection.execute(
                        "INSERT OR REPLACE INTO wallet_reward_policy(slot, cutoff) VALUES (1, ?)",
                        (reward_cutoff,),
                    )
                connection.execute("INSERT INTO blocks(data) VALUES (?)", (block.encode(),))
        except sqlite3.Error as exc:
            message = f"block store commit failed: {exc}"
            code = getattr(exc, "sqlite_errorcode", 0) & 0xff
            # Python 3.8 exposes the SQLite diagnostic text without an error code.
            if code in (5, 6) or (
                not code and str(exc) in ("database is locked", "database table is locked")
            ):
                raise BlockStoreBusy(message) from exc
            raise OSError(message) from exc
