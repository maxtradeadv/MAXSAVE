"""Incremental SQLite storage for standalone loopback nodes."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from .core import Block, GENESIS
from .peer import LocalPeer


_UNCHANGED = object()
_BLOCK_ROWS = "SELECT data FROM blocks ORDER BY sequence"


class BlockStoreBusy(OSError):
    """A transient SQLite lock prevented the block transaction from committing."""


def is_sqlite_busy(error):
    if not isinstance(error, sqlite3.OperationalError):
        return False
    code = getattr(error, "sqlite_errorcode", None)
    if code is not None:
        return (code & 0xff) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
    # Python 3.8 does not expose SQLite result codes on exceptions.
    return str(error).lower().startswith((
        "database is locked", "database is busy", "database table is locked",
        "database schema is locked",
    ))


class BlockStore:
    def __init__(self, path, *, genesis=GENESIS):
        self.path = Path(path)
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
                CREATE TABLE IF NOT EXISTS block_snapshot_epoch (
                    slot INTEGER PRIMARY KEY CHECK (slot = 1),
                    epoch BLOB NOT NULL
                )
            """)
            connection.execute("INSERT OR IGNORE INTO block_snapshot_epoch VALUES (1, randomblob(16))")
            # Appends preserve a validated prefix. Any other edit invalidates it.
            for event in ("UPDATE", "DELETE"):
                connection.execute(f"""
                    CREATE TRIGGER IF NOT EXISTS block_snapshot_after_{event.lower()}
                    AFTER {event} ON blocks
                    BEGIN
                        UPDATE block_snapshot_epoch SET epoch = randomblob(16) WHERE slot = 1;
                    END
                """)
            connection.execute("""
                CREATE TRIGGER IF NOT EXISTS block_snapshot_after_non_tail_insert
                AFTER INSERT ON blocks WHEN NEW.sequence < (SELECT MAX(sequence) FROM blocks)
                BEGIN
                    UPDATE block_snapshot_epoch SET epoch = randomblob(16) WHERE slot = 1;
                END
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

            connection.execute("""
                CREATE TABLE IF NOT EXISTS wallet_payment_failures (
                    submitted_at TEXT PRIMARY KEY,
                    data TEXT NOT NULL
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS wallet_payment_requests (
                    request_id TEXT PRIMARY KEY,
                    submitted_at TEXT NOT NULL UNIQUE,
                    recipient TEXT NOT NULL,
                    atoms TEXT NOT NULL,
                    outcome TEXT
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS block_seen (
                    block_id TEXT PRIMARY KEY,
                    received_at TEXT NOT NULL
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

    def queue_mining_payment(self, data, submitted_at, *, request_id=None):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            changed = connection.execute("""
                INSERT INTO mining_payment(slot, data, outcome, submitted_at) VALUES (1, ?, NULL, ?)
                ON CONFLICT(slot) DO UPDATE SET data = excluded.data, outcome = NULL,
                    next_index = 0, submitted_at = excluded.submitted_at
                WHERE mining_payment.outcome IS NOT NULL
            """, (data, submitted_at))
            if changed.rowcount != 1:
                raise ValueError("Masih ada transfer dalam antrean miner.")
            if request_id is not None:
                recipient, atoms = json.loads(data)[-1][1][0]
                recorded = connection.execute("""
                    INSERT OR IGNORE INTO wallet_payment_requests
                        (request_id, submitted_at, recipient, atoms)
                    VALUES (?, ?, ?, ?)
                """, (request_id, submitted_at, recipient, str(atoms)))
                if recorded.rowcount != 1:
                    raise ValueError("Permintaan transfer ini sudah tercatat.")

    @staticmethod
    def read_payment_request(path, *, request_id=None, submitted_at=None):
        if not path.is_file():
            return None
        with closing(sqlite3.connect(path)) as connection:
            exists = connection.execute("""
                SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'wallet_payment_requests'
            """).fetchone()
            if not exists:
                return None
            if request_id is not None:
                where, value = "request_id", request_id
            else:
                where, value = "submitted_at", submitted_at
            row = connection.execute(f"""
                SELECT r.request_id, r.submitted_at, r.recipient, r.atoms,
                       COALESCE(r.outcome, m.outcome)
                FROM wallet_payment_requests AS r
                LEFT JOIN mining_payment AS m ON m.submitted_at = r.submitted_at
                WHERE r.{where} = ?
            """, (value,)).fetchone()
        if row is None:
            return None
        request_id, submitted_at, recipient, atoms, outcome = row
        state = json.loads(outcome) if outcome else {"state": "queued", "stage": "miner"}
        return {"request_id": request_id, "submitted_at": submitted_at,
                "recipient": recipient, "atoms": atoms, **state}

    def reject_mining_payment(self, data, index, outcome):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            self._finish_payment(connection, data, index, outcome)
            stamp, = connection.execute("SELECT submitted_at FROM mining_payment WHERE slot = 1").fetchone()
            if stamp is not None:
                recipient, atoms = json.loads(data)[-1][1][0]
                failure = {**json.loads(outcome), "submitted_at": stamp,
                           "recipient": recipient, "atoms": str(atoms)}
                self._record_failed_payment(connection, failure)

    @staticmethod
    def _finish_payment(connection, data, index, outcome):
        changed = connection.execute("""
            UPDATE mining_payment SET outcome = ?, next_index = next_index + 1
            WHERE slot = 1 AND data = ? AND outcome IS NULL AND next_index = ?
        """, (outcome, data, index))
        if changed.rowcount != 1:
            raise ValueError("Antrean miner berubah. Coba lagi.")
        if outcome is not None:
            connection.execute("""
                UPDATE wallet_payment_requests SET outcome = ?
                WHERE submitted_at = (SELECT submitted_at FROM mining_payment WHERE slot = 1)
            """, (outcome,))

    def payment_outcome(self, submitted_at):
        """Find a completed payment even after the single queue slot is reused."""
        if submitted_at is None:
            return None
        with closing(sqlite3.connect(self.path)) as connection:
            failure = connection.execute(
                "SELECT data FROM wallet_payment_failures WHERE submitted_at = ?",
                (submitted_at,),
            ).fetchone()
            if failure is not None:
                return json.loads(failure[0])
            # Receipts predate request IDs; use the persisted submission timestamp.
            for data, in connection.execute(
                    "SELECT data FROM wallet_payment_receipts ORDER BY rowid DESC"):
                receipt = json.loads(data)
                if receipt.get("submitted_at") == submitted_at:
                    return receipt
        return None

    def payment_receipts(self, limit=10):
        with closing(sqlite3.connect(self.path)) as connection:
            return [data for data, in connection.execute(
                "SELECT data FROM wallet_payment_receipts ORDER BY rowid DESC LIMIT ?", (limit,)
            )]

    def payment_failures(self, limit=10):
        with closing(sqlite3.connect(self.path)) as connection:
            return [data for data, in connection.execute(
                "SELECT data FROM wallet_payment_failures ORDER BY submitted_at DESC LIMIT ?", (limit,)
            )]

    def record_failed_payment(self, failure):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            self._record_failed_payment(connection, failure)

    @staticmethod
    def _record_failed_payment(connection, failure):
        connection.execute("INSERT OR IGNORE INTO wallet_payment_failures VALUES (?, ?)",
                           (failure["submitted_at"], json.dumps(failure)))

    def block_dates(self, block_ids):
        if not block_ids:
            return {}
        placeholders = ",".join("?" for _ in block_ids)
        with closing(sqlite3.connect(self.path)) as connection:
            return dict(connection.execute(
                f"SELECT block_id, received_at FROM block_seen WHERE block_id IN ({placeholders})",
                block_ids,
            ))

    @staticmethod
    def _insert_block(connection, block):
        connection.execute("INSERT INTO blocks(data) VALUES (?)", (block.encode(),))
        connection.execute("INSERT OR IGNORE INTO block_seen VALUES (?, ?)",
                           (block.header.block_id.hex(), datetime.now(timezone.utc).isoformat()))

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
        """Read and validate only newly appended rows while the prefix remains valid."""
        snapshot, self._snapshot = self._snapshot, None
        file_stat = self.path.stat()
        identity = (file_stat.st_dev, file_stat.st_ino)
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("BEGIN")
            row = connection.execute("SELECT genesis_id FROM network_identity WHERE slot = 1").fetchone()
            if row != (self.genesis.header.block_id,):
                raise ValueError("Database belongs to a different MAXSAVE network.")
            has_epoch = connection.execute("""
                SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'block_snapshot_epoch'
            """).fetchone()
            epoch = (connection.execute("SELECT epoch FROM block_snapshot_epoch WHERE slot = 1").fetchone()
                     if has_epoch else None)
            peer, last_row = None, None
            if snapshot is not None and epoch is not None and snapshot[:2] == (identity, epoch):
                _, _, previous, validated = snapshot
                if previous is None or connection.execute(
                    "SELECT data FROM blocks WHERE sequence = ?", (previous[0],)
                ).fetchone() == (previous[1],):
                    last_row, peer = previous, validated
            if last_row is None:
                rows = connection.execute("SELECT sequence, data FROM blocks ORDER BY sequence").fetchall()
            else:
                rows = connection.execute("""
                    SELECT sequence, data FROM blocks WHERE sequence > ? ORDER BY sequence
                """, (last_row[0],)).fetchall()

        peer = self._replay(((data,) for _, data in rows), peer)
        self._snapshot = (identity, epoch, rows[-1] if rows else last_row, peer)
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
                self._insert_block(connection, block)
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
                for block in blocks:
                    self._insert_block(connection, block)
        except sqlite3.Error as exc:
            error_type = BlockStoreBusy if is_sqlite_busy(exc) else OSError
            raise error_type(f"block store commit failed: {exc}") from exc
