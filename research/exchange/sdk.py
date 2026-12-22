"""Trusted in-process integration API. Optional loopback adapter in http_api.py. No private-key storage."""
import json
import sqlite3
from pathlib import Path
from types import MappingProxyType
import time
from hashlib import sha256
from uuid import uuid4
from contextlib import contextmanager, closing

if __package__:
    from . import exchange as observer
else:
    import exchange as observer
from maxsave.public_mempool import package_bytes
from maxsave.ledger import _payload
from maxsave.versioned_spend import transaction_id, transaction_fields, validate_owner
from pow_header_candidate import ResearchHeader
from maxsave.versioned_spend import apply_versioned_transaction
from pow_chain_candidate import ONLINE_WALLET_ACTIVATION_HEIGHT


def project(blocks, owners, genesis):
    """Project the complete locally verified active path, including custody change."""
    owned, deposits, included = set(), {}, {}
    previous = None
    for height, (block, payload) in enumerate(blocks, 1):
        miner, _, transactions = _payload(payload)
        if previous in owners:
            owned.add(block.hex() + ":reward")
        previous = miner
        for tx in transactions:
            inputs, outputs, _ = transaction_fields(tx)
            sources = [inputs] if isinstance(inputs, str) else inputs
            internal = any(k in owned for k in sources)
            txid = transaction_id(tx, genesis)
            if txid in included:
                raise ValueError("duplicate transaction")
            included[txid] = (block.hex(), height)
            for index, (address, atoms) in enumerate(outputs):
                if address in owners:
                    key = f"{txid}:{index}"
                    owned.add(key)
                    if not internal and owners[address] is not None:
                        deposits[key] = (owners[address], atoms, block.hex(), height)
    return deposits, included


class Exchange:
    """One private SQLite file per network and immutable custody registry."""
    def __init__(self, path, accounts, hot, *, depth, max_age, genesis=observer.GENESIS):
        if not accounts or hot in accounts or any(type(x) is not int or x < 1 for x in (depth,max_age)):
            raise ValueError("invalid policy")
        if type(genesis) is not bytes or len(genesis) != 32:
            raise ValueError("invalid genesis")
        self.path, self.hot, self.genesis = path, hot, genesis
        self.depth, self.max_age = depth, max_age
        self.owners = dict(accounts)
        self.owners[hot] = None
        for addr, account in self.owners.items():
            validate_owner(addr)
            if account is not None and (not isinstance(account,str) or not account.strip()):
                raise ValueError("invalid customer")
        self.policy = json.dumps([genesis.hex(),hot,self.owners,depth,max_age],sort_keys=True)
        self.owners = MappingProxyType(self.owners)
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY CHECK(id=1),
                policy TEXT, tip TEXT, work TEXT, stamp INTEGER, hold TEXT, revision TEXT);
            CREATE TABLE IF NOT EXISTS deposits(k TEXT PRIMARY KEY, customer TEXT,
                atoms INTEGER, block TEXT, height INTEGER, credited INTEGER);
            CREATE TABLE IF NOT EXISTS payouts(id TEXT PRIMARY KEY, customer TEXT,
                dest TEXT, atoms INTEGER, txid TEXT UNIQUE, body TEXT,
                stage TEXT, block TEXT);
            """)
            with db:
                db.execute("INSERT OR IGNORE INTO state VALUES(1,?,NULL,'0',0,'initial',NULL)",(self.policy,))
                self._state(db)

    def _state(self, db):
        policy,tip,work,stamp,hold = db.execute("SELECT policy,tip,work,stamp,hold FROM state").fetchone()
        current = json.dumps([self.genesis.hex(),self.hot,dict(self.owners),self.depth,self.max_age],sort_keys=True)
        if policy != self.policy or current != policy:
            raise ValueError("custody registry or policy changed")
        return tip,int(work),stamp,hold

    @contextmanager
    def _write(self, *, ready=True):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            tip,_,stamp,hold = self._state(db)
            if ready and (hold or not 0 <= time.time()-stamp <= self.max_age):
                raise ValueError("accounting hold or stale chain")
            yield db,tip

    def sync(self, primary, witness):
        """Caller supplies two independently synchronized, verified ResearchJournals."""
        revision = uuid4().hex
        with self._write(ready=False) as (db,_):
            hold = self._state(db)[-1]
            if hold.endswith("reorg"):
                raise ValueError("manual reconciliation required")
            db.execute("UPDATE state SET hold='sync incomplete',revision=?", (revision,))
        chain = primary.chain
        paths = [node.db.execute("PRAGMA database_list").fetchone()[2]
                 for node in (primary,witness)]
        if (primary is witness or chain is witness.chain or primary.db is witness.db
                or (all(paths) and Path(paths[0]).samefile(paths[1]))):
            raise ValueError("independent witness required")
        for source in (primary,witness):
            if source.chain.anchor_id != self.genesis:
                raise ValueError("wrong network")
        head = chain.entries[chain.tip]
        other = witness.chain.entries[witness.chain.tip]
        if (head.block_id,head.height,head.cumulative_work) != (other.block_id,other.height,other.cumulative_work):
            raise ValueError("node disagreement")
        keys = list(chain.active_path())
        if not keys or len(keys)!=head.height or keys[-1]!=head.block_id:
            raise ValueError("incomplete path")
        def blocks():
            previous = self.genesis
            for key in keys:
                row = primary.db.execute("SELECT raw,payload FROM lab_blocks WHERE block_id=?", (key,)).fetchone()
                if not row:
                    raise ValueError("missing payload")
                header = ResearchHeader.decode(row[0])
                if (header.block_id != key or header.parent != previous
                        or header.payload_hash != sha256(row[1]).digest()):
                    raise ValueError("journal commitment mismatch")
                previous = key
                yield key,row[1]
        incoming, seen = project(blocks(),self.owners,self.genesis)
        with self._write(ready=False) as (db,_):
            if db.execute("SELECT revision FROM state").fetchone()[0] != revision:
                raise ValueError("superseded sync")
            old,work,_,_ = self._state(db)
            tip = head.block_id.hex()
            if (chain.tip != head.block_id or witness.chain.tip != head.block_id
                    or not 0 <= time.time()-head.timestamp <= self.max_age
                    or head.cumulative_work < work or (head.cumulative_work == work and old != tip)):
                raise ValueError("stale or changed tip")
            credit_height = head.height-self.depth+1
            for key,customer,atoms,block,height in db.execute(
                    "SELECT k,customer,atoms,block,height FROM deposits WHERE credited=1"):
                if incoming.get(key)!=(customer,atoms,block,height) or height>credit_height:
                    db.execute("UPDATE state SET hold='deposit reorg'")
                    return "deposit reorg"
            db.execute("SAVEPOINT projection")
            db.execute("DELETE FROM deposits WHERE credited=0")
            for key,(customer,atoms,block,height) in incoming.items():
                db.execute("INSERT OR IGNORE INTO deposits VALUES(?,?,?,?,?,?)",
                           (key,customer,atoms,block,height,int(height<=credit_height)))
            for rid,txid,block,stage in db.execute(
                    "SELECT id,txid,block,stage FROM payouts WHERE txid IS NOT NULL").fetchall():
                location = seen.get(txid)
                if block and (not location or location[0]!=block or
                              (stage=='settled' and location[1]>credit_height)):
                    db.execute("ROLLBACK TO projection")
                    db.execute("UPDATE state SET hold='withdrawal reorg'")
                    return "withdrawal reorg"
                if location:
                    db.execute("UPDATE payouts SET stage=?,block=? WHERE id=?",
                               ('settled' if location[1]<=credit_height else 'included',location[0],rid))
            if self._coverage(db,head)["surplus"] < 0:
                raise ValueError("insufficient custody reserves")
            db.execute("UPDATE state SET tip=?,work=?,stamp=?,hold='' ",
                       (tip,str(head.cumulative_work),head.timestamp))
        return "synced"

    @staticmethod
    def _balance(db,customer):
        credits = db.execute("SELECT atoms FROM deposits WHERE customer=? AND credited=1",(customer,))
        debits = db.execute("SELECT atoms FROM payouts WHERE customer=?",(customer,))
        return sum(x[0] for x in credits)-sum(x[0] for x in debits)

    def _coverage(self,db,head):
        custody = sum(c.atoms for c in head.state.coins.values() if c.owner in self.owners)
        credits = sum(row[0] for row in db.execute("SELECT atoms FROM deposits WHERE credited=1"))
        paid = sum(row[0] for row in db.execute("SELECT atoms FROM payouts WHERE block IS NOT NULL"))
        return dict(custody=custody,liabilities=credits-paid,surplus=custody-credits+paid)

    def coverage(self,head):
        with self._write() as (db,tip):
            if head.block_id.hex()!=tip:
                raise ValueError("wrong tip")
            return self._coverage(db,head)

    def report(self,customer):
        with self._write(ready=False) as (db,tip):
            _,_,stamp,hold = self._state(db)
            if not hold and not 0 <= time.time()-stamp <= self.max_age:
                hold = 'stale'
            return dict(tip=tip,hold=hold,available=0 if hold else self._balance(db,customer),
                        deposits=db.execute("SELECT k,atoms,height,credited FROM deposits WHERE customer=? ORDER BY k",(customer,)).fetchall(),
                        payouts=db.execute("SELECT id,atoms,txid,stage FROM payouts WHERE customer=? ORDER BY id",(customer,)).fetchall())

    def reserve(self,rid,customer,dest,atoms):
        validate_owner(dest)
        if (not isinstance(rid,str) or not rid.strip() or dest in self.owners or
                type(atoms) is not int or atoms<=0):
            raise ValueError("invalid withdrawal")
        with self._write() as (db,_):
            old = db.execute("SELECT customer,dest,atoms FROM payouts WHERE id=?",(rid,)).fetchone()
            if old:
                if old!=(customer,dest,atoms):
                    raise ValueError("request conflict")
                return False
            if self._balance(db,customer)<atoms:
                raise ValueError("insufficient available funds")
            db.execute("INSERT INTO payouts VALUES(?,?,?,?,NULL,NULL,'reserved',NULL)",(rid,customer,dest,atoms))
            return True

    def approve(self,rid,parent,signed_tx):
        """Trusted operator passes a separately signed single transaction."""
        body = json.dumps(signed_tx,allow_nan=False,separators=(',',':'))
        package_bytes([signed_tx])
        tx = json.loads(body)
        with self._write() as (db,tip):
            row = db.execute("SELECT dest,atoms,stage FROM payouts WHERE id=?",(rid,)).fetchone()
            if not row or row[2]!='reserved' or parent.block_id.hex()!=tip:
                raise ValueError("wrong request or tip")
            if db.execute("SELECT 1 FROM payouts WHERE stage IN ('signed','sent','included')").fetchone():
                raise ValueError("wait for outstanding payment")
            inputs,outputs,_ = transaction_fields(tx)
            coins = dict(parent.state.coins)
            for source in ([inputs] if isinstance(inputs,str) else inputs):
                if coins[source].owner!=self.hot:
                    raise ValueError("unexpected signer")
            if [o for o in outputs if o[0]!=self.hot]!=[[row[0],row[1]]]:
                raise ValueError("unexpected destination, amount or change")
            apply_versioned_transaction(coins,tx,parent.height+1,self.genesis,ONLINE_WALLET_ACTIVATION_HEIGHT)
            txid = transaction_id(tx,self.genesis)
            db.execute("UPDATE payouts SET txid=?,body=?,stage='signed' WHERE id=?",(txid,body,rid))
            return txid

    def submit(self,rid,peer):
        """Explicit relay submission. A retry always sends the stored transaction."""
        with self._write() as (db,_):
            row = db.execute("SELECT body,txid FROM payouts WHERE id=? AND stage='signed'",(rid,)).fetchone()
            if not row:
                raise ValueError("no signed payment")
            if bytes.fromhex(peer.genesis) != self.genesis:
                raise ValueError("wrong relay network")
            payment = json.loads(row[0])
            if transaction_id(payment,self.genesis) != row[1]:
                raise ValueError("stored payment identity mismatch")
            if peer.publish_package([payment])<1:
                raise RuntimeError("no relay acknowledgement")
            db.execute("UPDATE payouts SET stage='sent' WHERE id=?",(rid,))
            return row[1]
