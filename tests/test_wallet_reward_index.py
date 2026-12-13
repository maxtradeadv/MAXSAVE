import importlib.util
import sqlite3
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from hashlib import sha256

MODULE=Path(__file__).resolve().parents[1]/"research/mobile-miner/wallet-reward-index.py"
spec=importlib.util.spec_from_file_location("wallet_reward_index_test",MODULE)
monitor=importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitor)
from pow_header_candidate import ResearchHeader, MAX_TARGET
from pow_chain_candidate import ConsensusChain, CALENDAR_ACTIVATION
from maxsave.ledger import encode_payload

class WalletRewardIndexTests(unittest.TestCase):
    def test_incremental_reorg_settlement_and_claim_conflicts(self):
        a,b="a"*64,"b"*64
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            journal=Path(directory)/"journal.sqlite3"
            source=sqlite3.connect(journal)
            stack.callback(source.close)
            source.execute("CREATE TABLE lab_identity(id INTEGER PRIMARY KEY,config TEXT)")
            source.execute("INSERT INTO lab_identity VALUES(1,?)",("maxsave-v2:"+monitor.GENESIS+":fixture",))
            source.execute("CREATE TABLE lab_blocks(seq INTEGER PRIMARY KEY,block_id BLOB UNIQUE,raw BLOB,payload BLOB)")
            chain=ConsensusChain(monitor.ONLINE_ANCHOR,monitor.GENESIS_TIME,MAX_TARGET,lambda key,raw:bytes(32))
            def add(parent,miner,stamp,nonce=0):
                payload=encode_payload(miner,0,[])
                target,_=chain.context(parent)
                header=ResearchHeader(parent,sha256(payload).digest(),target,stamp,nonce)
                entry=chain.accept(header.encode(),payload,local_time=stamp)
                with source:
                    source.execute("INSERT INTO lab_blocks(block_id,raw,payload) VALUES(?,?,?)",(entry.block_id,header.encode(),payload))
                return entry
            def status(entry):
                return {"genesis":monitor.GENESIS,"emission_version":4,"database_ok":True,"ledger_authority":False,
                    "local_tip":entry.block_id.hex(),"local_height":entry.height,"local_issued_atoms":str(entry.state.issued)}
            entries=[]
            parent=monitor.ONLINE_ANCHOR
            for i in range(14):
                entry=add(parent,a if i%2==0 else b,CALENDAR_ACTIVATION-300+i*60)
                entries.append(entry);parent=entry.block_id
            index=monitor.WalletRewardIndex(Path(directory)/"monitor.sqlite3")
            stack.callback(index.close)
            self.assertEqual(index.sync(journal,status(entries[-1])),14)
            self.assertEqual(index.sync(journal,status(entries[-1])),0)
            self.assertEqual(index.wallet(a)["blocks"],7)
            self.assertEqual(index.wallet(a)["pending"],0)
            self.assertEqual(index.wallet(b)["pending"],1)
            self.assertEqual(sum(int(index.wallet(w)["reward_atoms"]) for w in (a,b)),entries[-1].state.issued)
            first=entries[0].block_id.hex()
            key=monitor.claims.p.Ed25519PrivateKey.generate()
            claim=monitor.claims.sign_block_claim(key,first,a)
            self.assertTrue(index.import_claim(claim))
            self.assertFalse(index.import_claim(claim))
            self.assertFalse(index.import_claim(monitor.claims.sign_block_claim(key,first,b)))
            self.assertEqual(sum(g["blocks"] for g in index.wallet(a)["devices"] if g["identity"]==claim["report"]["identity"]),1)
            other=monitor.claims.p.Ed25519PrivateKey.generate()
            self.assertTrue(index.import_claim(monitor.claims.sign_block_claim(other,first,a)))
            self.assertEqual(index.wallet(a)["devices"][0]["identity"],"unknown")
            before=index.wallet(a)
            bad=dict(status(entries[-1]),local_issued_atoms=str(entries[-1].state.issued+1))
            with self.assertRaises(ValueError):index.sync(journal,bad)
            self.assertEqual(index.wallet(a),before)
            # A competing longer branch replaces the last two blocks.
            ancestor=entries[-3]
            fork=add(ancestor.block_id,a,ancestor.timestamp+61,1)
            fork=add(fork.block_id,a,fork.timestamp+60,1)
            fork=add(fork.block_id,a,fork.timestamp+60,1)
            self.assertEqual(chain.tip,fork.block_id)
            self.assertEqual(index.sync(journal,status(fork)),3)
            self.assertEqual(index.wallet(a)["blocks"],9)
            self.assertEqual(index.wallet(a)["pending"],1)
            self.assertEqual(index.wallet(b)["pending"],0)
            self.assertEqual(sum(int(index.wallet(w)["reward_atoms"]) for w in (a,b)),fork.state.issued)
            self.assertEqual(index.db.execute("SELECT COUNT(*) FROM active WHERE id=?",(entries[-1].block_id.hex(),)).fetchone()[0],0)
            self.assertEqual(index.db.execute("SELECT COUNT(*) FROM claims").fetchone()[0],2)
            self.assertEqual(index.sync(journal,status(fork)),0)
            self.assertEqual(source.execute("SELECT COUNT(*) FROM lab_blocks").fetchone()[0],17)
