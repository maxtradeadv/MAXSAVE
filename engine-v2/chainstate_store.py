"""Atomic local snapshot storage, not a startup replay bypass."""
import hashlib
import hmac
import os
import secrets
import sqlite3
from pathlib import Path
from chainstate_snapshot import encode_snapshot,decode_snapshot,MAX_SNAPSHOT_BYTES

# Conservative fingerprint of local implementation and native binary.
# This is cache invalidation, not executable authenticity verification.
def rules_fingerprint(executable, *, root=None, legacy=False):
    import sys
    if root is None and getattr(sys, "frozen", False):
        # Frozen modules have no source tree. Bind the cache to the whole build.
        digest = hashlib.sha256(b"MSV-desktop-rules-v1\x00")
        if legacy:
            digest.update(b"legacy")
        for file in (sys.executable, executable):
            with open(file, "rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
        return digest.digest()
    root=Path(__file__).resolve().parents[1] if root is None else Path(root)
    digest=hashlib.sha256(b"MSV-local-state-rules-v1\x00" if legacy else b"MSV-local-state-rules-v2\x00")
    for folder in ("engine-v2","maxsave"):
        for path in sorted((root/folder).rglob("*.py")):
            relative=path.relative_to(root).as_posix()
            # Exclude only the isolated display index and its test. Mixed
            # validator/transport modules remain conservatively bound.
            if not legacy and relative in ("engine-v2/monitor_index.py", "engine-v2/test_monitor_index.py"):
                continue
            name=relative.encode("utf8")
            digest.update(len(name).to_bytes(4,"big")+name)
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    upgrade_config = root / "maxsave" / "online-wallet-upgrade.mjs"
    digest.update(hashlib.sha256(upgrade_config.read_bytes()).digest())
    native=hashlib.sha256()
    with Path(executable).open("rb") as handle:
        for chunk in iter(lambda:handle.read(65536),b""):native.update(chunk)
    digest.update(native.digest())
    return digest.digest()

def local_secret(directory):
    path=Path(directory)/"chainstate.key"
    try:fd=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    except FileExistsError:pass
    else:
        with os.fdopen(fd,"wb") as handle:
            handle.write(secrets.token_bytes(32))
            handle.flush()
            os.fsync(handle.fileno())
    if path.is_symlink() or not path.is_file() or (os.name!="nt" and path.stat().st_mode&0o077):
        raise ValueError("unsafe chainstate key")
    with path.open("rb") as handle:secret=handle.read(33)
    if len(secret)!=32:raise ValueError("invalid chainstate key")
    return secret

class ChainstateStore:
    def __init__(self,directory,rules):
        if type(rules) is not bytes or len(rules)!=32:raise ValueError("invalid rules fingerprint")
        directory=Path(directory)
        directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.secret=local_secret(directory)
        self.rules=rules
        self.db=sqlite3.connect(str(directory/"chainstate.sqlite3"),timeout=5)
        try:
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("CREATE TABLE IF NOT EXISTS snapshot (id INTEGER PRIMARY KEY CHECK(id=1), genesis BLOB NOT NULL, tip BLOB NOT NULL, height INTEGER NOT NULL, rules BLOB NOT NULL, raw BLOB NOT NULL, mac BLOB NOT NULL)")
            self.db.execute("CREATE TABLE IF NOT EXISTS snapshot_binding (id INTEGER PRIMARY KEY CHECK(id=1), count INTEGER NOT NULL, digest BLOB NOT NULL, tag BLOB NOT NULL)")
        except BaseException:
            self.db.close()
            raise

    def journal_binding(self,journal):
        """Commit to exact ordered local journal bytes and verified branch metadata.

        Streaming audit, not a substitute for independently verifying the journal.
        Include side branches and the local chain identity configuration.
        """
        chain=journal.chain
        digest=hashlib.sha256(b"MSV-local-journal-binding-v1\x00")
        def feed(raw):
            digest.update(len(raw).to_bytes(8,"big"))
            digest.update(raw)
        config=journal.db.execute("SELECT config FROM lab_identity WHERE id=1").fetchone()[0]
        feed(config.encode("utf8"))
        count=0
        for seq,ident,raw,payload in journal.db.execute("SELECT seq,block_id,raw,payload FROM lab_blocks ORDER BY seq"):
            if ident not in chain.entries:raise ValueError("unverified journal entry")
            entry=chain._header_entry(ident)
            feed(str(seq).encode("ascii"))
            feed(ident)
            feed(raw)
            feed(payload)
            feed(entry.parent)
            for value in (entry.height,entry.timestamp,entry.target,entry.cumulative_work):
                feed(str(value).encode("ascii"))
            count+=1
        if count+1!=len(chain.entries):raise ValueError("journal entry count mismatch")
        feed(chain.tip)
        return count,digest.digest()

    def save_bound(self,journal):
        """Store snapshot and authenticated journal binding in one transaction."""
        chain=journal.chain
        entry=chain.entries[chain.tip]
        count,digest=self.journal_binding(journal)
        raw,mac=encode_snapshot(entry,chain.anchor_id,self.rules,self.secret)
        tag=hmac.digest(self.secret,b"MSV-local-bound-state-v1\x00"+self.rules+chain.anchor_id+entry.block_id+count.to_bytes(8,"big")+digest+mac,"sha256")
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO snapshot VALUES (1,?,?,?,?,?,?)",(chain.anchor_id,entry.block_id,entry.height,self.rules,raw,mac))
            self.db.execute("INSERT OR REPLACE INTO snapshot_binding VALUES (1,?,?,?)",(count,digest,tag))

    def load_bound(self,journal):
        """Audit against an already verified journal; never bypass replay."""
        try:
            chain=journal.chain
            entry=chain._header_entry(chain.tip)
            count,digest=self.journal_binding(journal)
            row=self.db.execute("SELECT b.count,b.digest,b.tag,s.mac FROM snapshot_binding b JOIN snapshot s ON s.id=b.id WHERE b.id=1").fetchone()
            if row is None or row[:2]!=(count,digest):return None
            tag=hmac.digest(self.secret,b"MSV-local-bound-state-v1\x00"+self.rules+chain.anchor_id+entry.block_id+count.to_bytes(8,"big")+digest+row[3],"sha256")
            if not hmac.compare_digest(tag,row[2]):return None
            return self.load(genesis=chain.anchor_id,tip=entry.block_id,height=entry.height)
        except (sqlite3.Error,ValueError,TypeError,OverflowError,KeyError,RecursionError):return None

    def save(self,journal):
        # Caller must own a fully independently validated live journal.
        chain=journal.chain
        entry=chain.entries[chain.tip]
        raw,mac=encode_snapshot(entry,chain.anchor_id,self.rules,self.secret)
        with self.db:
            self.db.execute("DELETE FROM snapshot_binding")
            self.db.execute("INSERT OR REPLACE INTO snapshot VALUES (1,?,?,?,?,?,?)",(chain.anchor_id,entry.block_id,entry.height,self.rules,raw,mac))

    def load(self,*,genesis,tip,height):
        # Caller supplies expected identity; never infer chain authority from cache.
        try:
            row=self.db.execute("SELECT raw,mac FROM snapshot WHERE id=1 AND genesis=? AND tip=? AND height=? AND rules=? AND length(raw)<=?",(genesis,tip,height,self.rules,MAX_SNAPSHOT_BYTES)).fetchone()
            if row is None:return None
            return decode_snapshot(row[0],row[1],genesis=genesis,tip=tip,rules=self.rules,secret=self.secret,height=height)
        except (sqlite3.Error,ValueError,TypeError,OverflowError,RecursionError):return None

    def close(self):self.db.close()
    def __enter__(self):return self
    def __exit__(self,*args):self.close()


def runtime_checkpoint(directory,executable,enabled):
    """Opt-in local context, created under the owning journal writer lock."""
    if not enabled:return None
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    return local_secret(directory),rules_fingerprint(executable)
