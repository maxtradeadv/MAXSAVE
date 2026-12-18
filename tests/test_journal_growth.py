"""Exercise the legacy SQLite identity, branch index and authenticated restart."""
from pathlib import Path
import sys
import tempfile
import unittest
from dataclasses import replace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from online_node import GENESIS, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT
from pow_header_candidate import ResearchHeader
from pow_journal import ResearchJournal
from release_checkpoint import read_release
import base64


class JournalGrowth(unittest.TestCase):
    def test_legacy_disk_growth(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"old.sqlite3"
            calls=[]
            def proof(key,raw):
                calls.append(1)
                return bytes(32)
            def journal(**options):
                return ResearchJournal(path,GENESIS,GENESIS_TIME,INITIAL_TARGET,proof,
                                       pow_limit=POW_LIMIT,disk_index=True,**options)
            snapshot=read_release(GENESIS)
            frame=base64.b64decode(snapshot["frames"][0])
            header=ResearchHeader.decode(frame[:120])
            self.assertEqual(header.parent,GENESIS)
            # Populate legacy raw rows in one transaction. Reopening validates every frame.
            with journal(max_entries=10000) as old:
                identity=old.db.execute("SELECT config FROM lab_identity").fetchone()
                with old.db:
                    old.db.executemany("INSERT INTO lab_blocks(block_id,raw,payload) VALUES (?,?,?)",
                        ((h.block_id,h.encode(),frame[120:]) for h in
                         (replace(header,nonce=i) for i in range(9999))))
            auth=(bytes(32),bytes([1])*32)
            with journal(checkpoint=auth) as current:
                self.assertEqual(len(calls),9999)
                self.assertEqual(current.db.execute("SELECT config FROM lab_identity").fetchone(),identity)
                for i in (9999,10000):
                    last=current.accept(replace(header,nonce=i).encode(),frame[120:],
                                        local_time=header.timestamp,enqueue=True)
                tip=current.chain.tip
                current.save_checkpoint()
            with journal(checkpoint=auth) as restored:
                self.assertEqual(restored.restored_sequence,10001)
                self.assertEqual(len(calls),10001)
                self.assertEqual(restored.chain.tip,tip)
                self.assertEqual(restored.chain.entries[last.block_id],last)
                self.assertEqual(restored.db.execute("SELECT count(*) FROM peer_outbox").fetchone()[0],2)
            with self.assertRaisesRegex(ValueError,"identity mismatch"):
                with journal(max_entries=500):
                    self.fail("explicit incompatible limit accepted")

    def test_header_context_does_not_load_old_balances(self):
        from hashlib import sha256
        from maxsave.ledger import encode_payload
        from pow_chain_candidate import ConsensusChain
        with tempfile.TemporaryDirectory() as root:
            args=(GENESIS,GENESIS_TIME,INITIAL_TARGET,lambda *args:bytes(32))
            reference=ConsensusChain(*args,pow_limit=POW_LIMIT)
            payload=encode_payload("a"*64,0,[])
            with ResearchJournal(Path(root)/"headers.db",*args,pow_limit=POW_LIMIT,disk_index=True) as db:
                for i in range(1,81):
                    target,_=reference.context(reference.tip)
                    h=ResearchHeader(reference.tip,sha256(payload).digest(),target,GENESIS_TIME+i*60,i)
                    reference.accept(h.encode(),payload,local_time=h.timestamp)
                    db.accept(h.encode(),payload,local_time=h.timestamp)
                chain=db.chain
                statements=[]
                db.db.set_trace_callback(statements.append)
                self.assertEqual(chain.context(chain.tip),reference.context(reference.tip))
                self.assertEqual(chain.ancestor_header(chain.tip,2).block_id,
                                 reference.ancestor(reference.tip,2).block_id)
                self.assertFalse(any("verified_delta" in sql for sql in statements))
                db.db.set_trace_callback(None)
                self.assertEqual(chain.ancestor(chain.tip,2),reference.ancestor(reference.tip,2))
