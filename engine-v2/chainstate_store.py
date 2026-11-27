"""Atomic local snapshot storage, not a startup replay bypass."""
import hashlib
import os
import secrets
import sqlite3
from pathlib import Path
from chainstate_snapshot import encode_snapshot,decode_snapshot,MAX_SNAPSHOT_BYTES

# Conservative fingerprint of local implementation and native binary.
# This is cache invalidation, not executable authenticity verification.
def rules_fingerprint(executable):
    root=Path(__file__).resolve().parents[1]
    digest=hashlib.sha256(b"MSV-local-state-rules-v1\x00")
    for folder in ("engine-v2","maxsave"):
        for path in sorted((root/folder).rglob("*.py")):
            name=path.relative_to(root).as_posix().encode("utf8")
            digest.update(len(name).to_bytes(4,"big")+name)
            digest.update(hashlib.sha256(path.read_bytes()).digest())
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
        except BaseException:
            self.db.close()
            raise

    def save(self,journal):
        # Caller must own a fully independently validated live journal.
        chain=journal.chain
        entry=chain.entries[chain.tip]
        raw,mac=encode_snapshot(entry,chain.anchor_id,self.rules,self.secret)
        with self.db:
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
