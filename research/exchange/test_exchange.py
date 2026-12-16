import unittest
import sqlite3
from unittest.mock import patch
from types import SimpleNamespace
from contextlib import closing
from demo import exercise, DOMAIN, TemporaryDirectory, Path, Wallet, sha256, encode_payload
import exchange as kit
from pow_header_candidate import ResearchHeader


class Tests(unittest.TestCase):
    def test_signed_exercise(self):
        result = exercise()
        self.assertEqual(result['stages'], ['pending','review','missing_hold'])
        self.assertEqual(result['atoms'], '25000000')
        self.assertFalse(result['broadcast'])

    def setUp(self):
        self.addr = Wallet.generate().address
        self.empty = encode_payload(self.addr, 0, [])
        # Synthetic decoded outputs for testing projection only.
        tx = ['a'*64+':0', [[self.addr, 1],[self.addr, 2]], 'fixture']
        self.paid = encode_payload(self.addr, 0, [tx])

    def view(self, rows):
        return kit.observe(rows, [self.addr], 2, DOMAIN)

    def test_reinclusion(self):
        a = self.view([(b'a'*32,self.paid)])
        b = self.view([(b'b'*32,self.paid)])
        self.assertEqual(len(a['outputs']),2)
        self.assertEqual(set(kit.reconcile(a,b).values()), {'reincluded_hold'})
        self.assertEqual(kit.reconcile(a,a),{})
        with self.assertRaises(ValueError):
            kit.reconcile(a,dict(b,depth=1))

    def test_depth_drop(self):
        path = [(b'a'*32,self.paid)]
        self.assertEqual(set(kit.reconcile(self.view(path+[(b'b'*32,self.empty)]),
                                           self.view(path)).values()), {'depth_hold'})

    def test_duplicates(self):
        with self.assertRaises(ValueError):
            self.view([(b'a'*32,self.paid),(b'b'*32,self.paid)])

    def test_local_replay(self):
        with TemporaryDirectory() as d:
            path = Path(d)/'test.db'
            h = ResearchHeader(kit.GENESIS,sha256(self.empty).digest(),kit.INITIAL_TARGET,
                               kit.GENESIS_TIME+60,0)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('create table lab_blocks(seq,block_id,raw,payload)')
                db.execute('insert into lab_blocks values(1,?,?,?)',(h.block_id,h.encode(),self.empty))
            args = SimpleNamespace(journal=path, native=path, depth=2, min_height=1,
                                   address=[self.addr], previous=None)
            original = path.read_bytes()
            with patch.object(kit,'Verifier') as verifier, patch.object(kit.time,'time',return_value=h.timestamp+1):
                digest = verifier.return_value.__enter__.return_value
                digest.return_value = bytes(32)
                self.assertEqual(kit.scan(args)['tip'], h.block_id.hex())
                self.assertEqual(path.read_bytes(),original)
                digest.return_value = b'\xff'*32
                with self.assertRaises(ValueError):
                    kit.scan(args)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('update lab_blocks set seq=2')
            with self.assertRaises(ValueError):
                kit.snapshot(path,Path(d)/'copy.db')
