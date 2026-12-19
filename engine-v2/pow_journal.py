"""SQLite journal of validated research blocks, single writer, no live ledger."""
import sqlite3
from pathlib import Path
from pow_chain_candidate import ConsensusChain
from pow_header_candidate import ResearchHeader

class IndexedConsensusChain(ConsensusChain):
    # Storage-only optimization: return the same branch ancestor as the base walker.
    def ancestor(self,parent,height):
        from disk_entries import DiskEntries
        if isinstance(self.entries,DiskEntries):
            return self.entries[self.entries.ancestor_id(parent,height)]
        return super().ancestor(parent,height)

    def ancestor_header(self,parent,height):
        from disk_entries import DiskEntries
        if isinstance(self.entries,DiskEntries):
            return self.entries.metadata(self.entries.ancestor_id(parent,height))
        return super().ancestor_header(parent,height)

    def _header_entry(self,key):
        from disk_entries import DiskEntries
        if isinstance(self.entries,DiskEntries):return self.entries.metadata(key)
        return self.entries[key]

    def active_path(self):
        entry=self._header_entry(self.tip)
        path=[]
        while entry.height:
            path.append(entry.block_id)
            entry=self._header_entry(entry.parent)
        return tuple(reversed(path))

    def emission_elapsed(self,parent):
        # Same median rule as ConsensusChain; only header metadata is needed.
        times=[]
        entry=parent
        for _ in range(11):
            times.append(entry.timestamp)
            if entry.height==0:break
            entry=self._header_entry(entry.parent)
        times.sort()
        return max(0,times[(len(times)-1)//2]-self._header_entry(self.anchor_id).timestamp)

class ResearchJournal:
    def __init__(self,path,anchor_id,anchor_time,initial_target,backend,*,pow_limit,max_entries=None,check_same_thread=True,disk_index=False,checkpoint=None,checkpoint_interval=0,replay_progress=None,chain_type=IndexedConsensusChain,release_resume=False):
        # Preserve the original identity and HMAC input for existing databases.
        # Only the default disk index can grow up to SQLite's signed rowid limit.
        identity_limit = 10000 if max_entries is None else max_entries
        if max_entries is None:
            max_entries = (1 << 63)-1 if disk_index else identity_limit
        self.chain=chain_type(anchor_id,anchor_time,initial_target,backend,
                                 pow_limit=pow_limit,max_entries=max_entries)
        self.db=sqlite3.connect(str(Path(path)),timeout=5,check_same_thread=check_same_thread)
        try:
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("CREATE TABLE IF NOT EXISTS lab_identity (id INTEGER PRIMARY KEY CHECK(id=1), config TEXT NOT NULL)")
            self.db.execute("CREATE TABLE IF NOT EXISTS lab_blocks (seq INTEGER PRIMARY KEY, block_id BLOB UNIQUE NOT NULL, raw BLOB NOT NULL, payload BLOB NOT NULL)")
            config="maxsave-v2:"+":".join(map(str,(anchor_id.hex(),anchor_time,initial_target,pow_limit,identity_limit)))
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO lab_identity VALUES (1,?)",(config,))
                if self.db.execute("SELECT config FROM lab_identity WHERE id=1").fetchone()!=(config,):
                    raise ValueError("lab identity mismatch")
            if disk_index:
                from disk_entries import DiskEntries
                self.db.execute("PRAGMA temp_store=FILE")
                store=DiskEntries(self.db)
                store[anchor_id]=self.chain.entries[anchor_id]
                self.chain.entries=store
            self.db.execute("CREATE TABLE IF NOT EXISTS peer_outbox (block_id BLOB PRIMARY KEY, FOREIGN KEY(block_id) REFERENCES lab_blocks(block_id))")
            self.db.execute("CREATE TABLE IF NOT EXISTS peer_progress (url TEXT PRIMARY KEY, seq INTEGER NOT NULL, block_id BLOB NOT NULL)")
            self.db.execute("CREATE TABLE IF NOT EXISTS peer_delivery_ack (url TEXT NOT NULL, block_id BLOB NOT NULL, PRIMARY KEY(url,block_id))")
            # Coin sequences belong to the relay, never to lab_blocks.seq.
            self.db.execute("CREATE TABLE IF NOT EXISTS coin_prefix (url TEXT NOT NULL, seq INTEGER NOT NULL, block_id BLOB NOT NULL REFERENCES lab_blocks(block_id), PRIMARY KEY(url,seq))")
            self.checkpoint=None
            after=0
            if checkpoint is not None:
                if not disk_index:raise ValueError("checkpoint requires disk index")
                from branch_checkpoint import BranchCheckpoint
                self.checkpoint=BranchCheckpoint(self.db,*checkpoint)
                after=self.checkpoint.restore(self.chain)
            self.release_sequence=0
            if release_resume and checkpoint is not None and not after:
                from release_checkpoint import restore_local_prefix
                self.release_sequence=restore_local_prefix(self)
                after=self.release_sequence
            self.restored_sequence=after
            self._replay(after,replay_progress)
            self.checkpoint_interval=checkpoint_interval
            self.last_checkpoint_sequence=0 if self.release_sequence else after
            self.last_checkpoint_height=self.chain.entries[self.chain.tip].height
            self.maybe_checkpoint()
        except BaseException:
            self.db.close()
            raise

    def _replay(self,after=0,progress=None):
        # Historical reception time is not trusted storage metadata.
        # Replay checks proof and branch rules; caller supplies no wall-clock gate.
        for seq,block_id,raw,payload in self.db.execute("SELECT seq,block_id,raw,payload FROM lab_blocks WHERE seq>? ORDER BY seq",(after,)):
            header=ResearchHeader.decode(raw)
            if header.block_id!=block_id:
                raise ValueError("journal block identity mismatch")
            self.chain.accept(raw,payload,local_time=header.timestamp)
            if progress is not None:
                progress(seq)

    def accept(self,raw,payload,*,local_time,enqueue=False):
        header=ResearchHeader.decode(raw)
        previous=self.chain.tip
        already=header.block_id in self.chain.entries
        # Model mutation is rolled back if durable commit fails.
        entry=self.chain.accept(raw,payload,local_time=local_time)
        if already:
            if enqueue:
                with self.db:self.db.execute("INSERT OR IGNORE INTO peer_outbox VALUES (?)",(entry.block_id,))
            return entry
        try:
            with self.db:
                self.db.execute("INSERT INTO lab_blocks(block_id,raw,payload) VALUES (?,?,?)",
                                (entry.block_id,raw,payload))
                if enqueue:self.db.execute("INSERT INTO peer_outbox VALUES (?)",(entry.block_id,))
        except BaseException:
            self.chain.entries.pop(entry.block_id,None)
            self.chain.tip=previous
            raise
        self.maybe_checkpoint()
        return entry

    def coin_prefix(self, url):
        # A transport hint only. Resolve IDs against the validated local journal.
        rows = self.db.execute(
            "SELECT c.seq,c.block_id FROM coin_prefix c JOIN lab_blocks b ON b.block_id=c.block_id "
            "WHERE c.url=? ORDER BY c.seq", (url,))
        known = set()
        last = 0
        for seq, ident in rows:
            if seq != last + 1 or ident in known:
                return None
            known.add(ident)
            last = seq
        if not last or ident not in self.chain.entries:
            return None
        raw, payload = self.db.execute("SELECT raw,payload FROM lab_blocks WHERE block_id=?", (ident,)).fetchone()
        return last, ident, raw + payload, known

    def record_coin_page(self, url, page):
        with self.db:
            self.db.executemany("INSERT INTO coin_prefix VALUES (?,?,?)",
                                ((url, seq, ident) for seq, ident in page))

    def reset_coin_prefix(self, url):
        with self.db:
            self.db.execute("DELETE FROM coin_prefix WHERE url=?", (url,))

    def load_peer_progress(self,url):
        row=self.db.execute("SELECT seq,block_id FROM peer_progress WHERE url=?",(url,)).fetchone()
        if row is None:return None
        seq,ident=row
        if type(seq) is not int or not 1<=seq<1<<63 or type(ident) is not bytes or len(ident)!=32 or ident not in self.chain.entries:return None
        raw=self.db.execute("SELECT raw,payload FROM lab_blocks WHERE block_id=?",(ident,)).fetchone()
        return (seq,ident,raw[0]+raw[1]) if raw is not None else None

    def save_peer_progress(self,url,seq,ident):
        if type(seq) is not int or not 1<=seq<1<<63 or ident not in self.chain.entries:raise ValueError("unverified peer progress")
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO peer_progress VALUES (?,?,?)",(url,seq,ident))

    def pending_delivery(self,limit=8):
        return self.db.execute("SELECT b.block_id,b.raw,b.payload FROM peer_outbox o JOIN lab_blocks b ON b.block_id=o.block_id ORDER BY b.seq LIMIT ?",(limit,)).fetchall()

    def enqueue_deliveries(self, block_ids):
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO peer_outbox VALUES (?)",
                                ((block_id,) for block_id in block_ids))

    def pending_peer_delivery(self,url,limit=8):
        return self.db.execute("SELECT b.block_id,b.raw,b.payload FROM peer_outbox o JOIN lab_blocks b ON b.block_id=o.block_id WHERE NOT EXISTS (SELECT 1 FROM peer_delivery_ack a WHERE a.url=? AND a.block_id=b.block_id) ORDER BY b.seq LIMIT ?",(url,limit)).fetchall()

    def acknowledge_peer_delivery(self,url,block_id):
        with self.db:
            if self.db.execute("SELECT 1 FROM peer_outbox WHERE block_id=?",(block_id,)).fetchone() is not None:
                self.db.execute("INSERT OR IGNORE INTO peer_delivery_ack VALUES (?,?)",(url,block_id))

    def finish_peer_deliveries(self,urls):
        # Only the current operator-configured set is required. Old URL records
        # are discarded; endpoint acknowledgements are transport hints only.
        urls=tuple(dict.fromkeys(urls))
        if not 1<=len(urls)<=8:raise ValueError("invalid delivery peer set")
        marks=",".join("?" for _ in urls)
        with self.db:
            self.db.execute("DELETE FROM peer_delivery_ack WHERE url NOT IN ("+marks+")",urls)
            self.db.execute("DELETE FROM peer_outbox WHERE block_id IN (SELECT block_id FROM peer_delivery_ack GROUP BY block_id HAVING COUNT(*)=?)",(len(urls),))
            self.db.execute("DELETE FROM peer_delivery_ack WHERE block_id NOT IN (SELECT block_id FROM peer_outbox)")

    def acknowledge_delivery(self,block_id):
        # Delivery acknowledgement is not active-chain confirmation.
        with self.db:self.db.execute("DELETE FROM peer_outbox WHERE block_id=?",(block_id,))

    def save_checkpoint(self):
        if self.checkpoint is not None:self.checkpoint.save(self.chain)

    def maybe_checkpoint(self,*,force=False):
        if self.checkpoint is None or not self.checkpoint_interval:return
        import logging
        try:
            seq=self.db.execute("SELECT COALESCE(MAX(seq),0) FROM lab_blocks").fetchone()[0]
            if seq<=self.last_checkpoint_sequence:return
            height=self.chain.entries[self.chain.tip].height
            crossed=height//self.checkpoint_interval > self.last_checkpoint_height//self.checkpoint_interval
            if not force and not crossed and seq-self.last_checkpoint_sequence<self.checkpoint_interval:return
            # Save only after successful journal commit; failure is cache-only.
            self.save_checkpoint()
            self.last_checkpoint_sequence=seq
            self.last_checkpoint_height=height
        except (sqlite3.Error,ValueError,TypeError,OverflowError,OSError):
            logging.getLogger(__name__).warning("Local checkpoint write failed; journal retained",exc_info=True)
            # Avoid retrying a failed expensive save for every subsequent block.
            if 'seq' in locals():self.last_checkpoint_sequence=seq
            if 'height' in locals():self.last_checkpoint_height=height

    def close(self):
        self.db.close()
    def __enter__(self):
        return self
    def __exit__(self,*exc):
        try:
            if exc[0] is None or exc[0] is KeyboardInterrupt:self.maybe_checkpoint(force=True)
        finally:self.close()
