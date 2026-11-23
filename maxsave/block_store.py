"""Incremental SQLite storage for standalone loopback nodes."""
from contextlib import closing
import sqlite3

from .core import Block, GENESIS
from .peer import LocalPeer


_UNCHANGED = object()
_BLOCK_ROWS = "SELECT data FROM blocks ORDER BY sequence"


class BlockStore:
    def __init__(self, path, *, genesis=GENESIS):
        self.path = path
        self.genesis = genesis
        self._snapshot = None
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
                CREATE TABLE IF NOT EXISTS mining_payment (
                    slot INTEGER PRIMARY KEY CHECK (slot = 1),
                    data TEXT NOT NULL,
                    outcome TEXT,
                    next_index INTEGER NOT NULL DEFAULT 0
                )
            """)

            columns = {column[1] for column in connection.execute("PRAGMA table_info(mining_payment)")}
            if "submitted_at" not in columns:
                connection.execute("ALTER TABLE mining_payment ADD COLUMN submitted_at TEXT")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS wallet_payment_receipts (
                    block_id TEXT PRIMARY KEY,
                    data TEXT NOT NULL
                )
            """)

            if row is None:
                existing = connection.execute("SELECT 1 FROM blocks LIMIT 1").fetchone()
                if existing and genesis_id != GENESIS.header.block_id:
                    raise ValueError("Use a separate data directory for the isolated testnet.")
                connection.execute("INSERT INTO network_identity VALUES (1, ?)", (genesis_id,))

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

    def mining_payment(self, *, queued_only=False):
        if queued_only:
            with closing(sqlite3.connect(self.path)) as connection:
                return connection.execute(
                    "SELECT data, outcome, next_index, submitted_at FROM mining_payment WHERE slot = 1 AND outcome IS NULL"
                ).fetchone()
        return self.read_mining_payment(self.path)

    @staticmethod
    def read_mining_payment(path):
        if not path.is_file():
            return None
        with closing(sqlite3.connect(path)) as connection:
            columns = {column[1] for column in connection.execute("PRAGMA table_info(mining_payment)")}
            if columns:
                timestamp = "submitted_at" if "submitted_at" in columns else "NULL"
                return connection.execute(
                    f"SELECT data, outcome, next_index, {timestamp} FROM mining_payment WHERE slot = 1"
                ).fetchone()
        return None

    def queue_mining_payment(self, data, submitted_at):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            changed = connection.execute("""
                INSERT INTO mining_payment(slot, data, outcome, submitted_at) VALUES (1, ?, NULL, ?)
                ON CONFLICT(slot) DO UPDATE SET data = excluded.data, outcome = NULL,
                    next_index = 0, submitted_at = excluded.submitted_at
                WHERE mining_payment.outcome IS NOT NULL
            """, (data, submitted_at))
            if changed.rowcount != 1:
                raise ValueError("Masih ada transfer dalam antrean miner.")

    def reject_mining_payment(self, data, index, outcome):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            self._finish_payment(connection, data, index, outcome)

    @staticmethod
    def _finish_payment(connection, data, index, outcome):
        changed = connection.execute("""
            UPDATE mining_payment SET outcome = ?, next_index = next_index + 1
            WHERE slot = 1 AND data = ? AND outcome IS NULL AND next_index = ?
        """, (outcome, data, index))
        if changed.rowcount != 1:
            raise ValueError("Antrean miner berubah. Coba lagi.")

    def payment_receipts(self, limit=10):
        with closing(sqlite3.connect(self.path)) as connection:
            return [data for data, in connection.execute(
                "SELECT data FROM wallet_payment_receipts ORDER BY rowid DESC LIMIT ?", (limit,)
            )]

    def _block_rows(self):
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("BEGIN")
            row = connection.execute("SELECT genesis_id FROM network_identity WHERE slot = 1").fetchone()
            if row != (self.genesis.header.block_id,):
                raise ValueError("Database belongs to a different MAXSAVE network.")
            return connection.execute(_BLOCK_ROWS).fetchall()

    def restore(self):
        # Release SQLite's read lock before validating the saved snapshot.
        return self._replay(self._block_rows())

    def restore_cached(self, *, for_write=False):
        """Reuse validated history for a sequential reader of this store."""
        rows = self._block_rows()
        snapshot, self._snapshot = self._snapshot, None
        if snapshot is not None and rows[:len(snapshot[0])] == snapshot[0]:
            previous, peer = snapshot
            self._replay(rows[len(previous):], peer)
        else:
            peer = self._replay(rows)
        self._snapshot = (rows, peer)
        return peer.copy() if for_write else peer

    def _replay(self, rows, peer=None):
        if peer is None:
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

    def append(self, block, *, pending=None, reward_cutoff=_UNCHANGED, mining_payment=None, receipt=None):
        self.append_batch((block,), pending=pending, reward_cutoff=reward_cutoff,
                          mining_payment=mining_payment, receipt=receipt)

    def append_batch(self, blocks, *, pending=None, reward_cutoff=_UNCHANGED, mining_payment=None, receipt=None):
        """Commit blocks and wallet bookkeeping together."""
        try:
            with closing(sqlite3.connect(self.path, timeout=5)) as connection, connection:
                connection.execute("PRAGMA synchronous = FULL")
                if pending is not None:
                    removed = connection.execute(
                        "DELETE FROM pending_transfer WHERE slot = 1 AND data = ?", (pending,),
                    )
                    if removed.rowcount != 1:
                        raise ValueError("Antrean transfer berubah. Coba tambang lagi.")
                if mining_payment is not None:
                    self._finish_payment(connection, *mining_payment)
                if receipt is not None:
                    connection.execute("INSERT INTO wallet_payment_receipts VALUES (?, ?)", receipt)
                if reward_cutoff is None:
                    connection.execute("DELETE FROM wallet_reward_policy WHERE slot = 1")
                elif reward_cutoff is not _UNCHANGED:
                    connection.execute(
                        "INSERT OR REPLACE INTO wallet_reward_policy(slot, cutoff) VALUES (1, ?)",
                        (reward_cutoff,),
                    )
                connection.executemany("INSERT INTO blocks(data) VALUES (?)",
                                       ((block.encode(),) for block in blocks))
        except sqlite3.Error as exc:
            raise OSError(f"block store commit failed: {exc}") from exc
