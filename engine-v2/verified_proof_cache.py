"""Opt-in local authenticated RandomX result cache, never a network trust anchor.

Protects against cache database modification without access to the local secret.
Not protection against same-user malware, hostile executables or full rollback.
All header, branch, transaction and emission rules still execute on replay.
"""
import hashlib
import hmac
import os
import secrets
import sqlite3
from pathlib import Path

class VerifiedProofCache:
    def __init__(self, directory, executable):
        directory=Path(directory)
        directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        key_path=directory/"proof-cache.key"
        try:
            fd=os.open(str(key_path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd,"wb") as handle:
                handle.write(secrets.token_bytes(32))
                handle.flush()
                os.fsync(handle.fileno())
        if key_path.is_symlink() or (os.name!="nt" and key_path.stat().st_mode&0o077):
            raise ValueError("unsafe proof cache key permissions")
        with key_path.open("rb") as handle:self.secret=handle.read(33)
        if len(self.secret)!=32:raise ValueError("invalid proof cache key")
        with Path(executable).open("rb") as handle:
            digest=hashlib.sha256()
            for chunk in iter(lambda:handle.read(65536),b""):digest.update(chunk)
        self.domain=b"MSV-local-RandomX-proof-v1\x00"+digest.digest()
        self.db=sqlite3.connect(str(directory/"proof-cache.sqlite3"),timeout=5)
        try:
            self.db.execute("CREATE TABLE IF NOT EXISTS proofs (id BLOB PRIMARY KEY, digest BLOB NOT NULL, mac BLOB NOT NULL)")
        except BaseException:
            self.db.close()
            raise
        self.hits=0
        self.misses=0

    def _id(self,key,raw):
        if type(key) is not bytes or len(key)!=32 or type(raw) is not bytes or len(raw)!=120:
            raise ValueError("invalid proof cache input")
        return hashlib.sha256(self.domain+key+raw).digest()

    def _mac(self,ident,digest):
        return hmac.digest(self.secret,self.domain+ident+digest,"sha256")

    def resolve(self,key,raw,backend):
        ident=self._id(key,raw)
        try:
            row=self.db.execute("SELECT digest,mac FROM proofs WHERE id=?",(ident,)).fetchone()
            if row is not None:
                digest,mac=row
                if type(digest) is bytes and len(digest)==32 and type(mac) is bytes and hmac.compare_digest(mac,self._mac(ident,digest)):
                    self.hits+=1
                    return digest
        except sqlite3.Error:
            pass
        self.misses+=1
        digest=backend(key,raw)
        if type(digest) is not bytes or len(digest)!=32:
            raise ValueError("invalid native digest")
        try:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO proofs VALUES (?,?,?)",(ident,digest,self._mac(ident,digest)))
        except sqlite3.Error:
            pass
        return digest

    def close(self):self.db.close()
