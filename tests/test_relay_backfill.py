"""Offline. Real local PeerService and SQLite, simulated proof digest and Coin."""
import base64
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from threading import Thread, Event

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts'),str(ROOT/'engine-v2')]
import online_node as node
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from peer_service import PeerService
from maxsave.ledger import encode_payload
from relay_backfill import Backfill, HTTPFailure, GENESIS, request


class RelayTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'v2.sqlite3'
        self.db=ResearchJournal(self.path,node.GENESIS,node.GENESIS_TIME,node.INITIAL_TARGET,
            lambda key,raw:bytes(32),pow_limit=node.POW_LIMIT,disk_index=True,check_same_thread=False)
        self.addCleanup(self.db.close)
        self.cache=[]
        self.mode=''
        self.posts=0
        self.calls=0
        self.server=PeerService(('127.0.0.1',0),self.db,node.GENESIS)
        self.addCleanup(self.server.server_close)
        worker=Thread(target=self.server.serve_forever,args=(.01,),daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)
        self.port=self.server.server_port
        self.job=Backfill(self.path,self.port,True,self.call,lambda _:None)
        self.add(1,True)
        self.add(23)

    def add(self,n,include=False):
        for _ in range(n):
            parent=self.db.chain.entries[self.db.chain.tip]
            data=encode_payload('a'*64,0,[])
            h=ResearchHeader(parent.block_id,sha256(data).digest(),self.db.chain.context(parent.block_id)[0],
                             parent.timestamp+60,parent.height)
            self.db.accept(h.encode(),data,local_time=h.timestamp)
            if include:
                self.store(h.encode()+data)

    def store(self,raw):
        h=ResearchHeader.decode(raw[:120])
        row=dict(seq=len(self.cache)+1,parent=h.parent.hex(),id=h.block_id.hex(),
                 data=base64.b64encode(raw).decode())
        self.cache.append(row)
        return row['id']

    def call(self,port,route,body=None):
        if port:
            return request(port,route,body)
        self.calls+=1
        if self.mode=='throttle':
            raise HTTPFailure(429)
        if route=='status':
            return dict(database_ok=True,genesis=GENESIS if self.mode!='foreign' else 'x',
                        emission_version=4,cache_limit=4096,
                        cached_blocks=4096 if self.mode=='full' else len(self.cache))
        if route.startswith('blocks?after='):
            start=int(route.split('=')[1])
            return dict(blocks=self.cache[start:start+8])
        self.assertEqual(route,'blocks')
        self.posts+=1
        raw=base64.b64decode(body['data'])
        self.assertIn(raw[8:40].hex(),[GENESIS]+[r['id'] for r in self.cache])
        key=self.store(raw)
        if self.mode=='timeout':
            raise TimeoutError()
        if self.mode=='lost':
            self.cache.pop()
            raise HTTPFailure(503)
        if self.mode=='wrong':
            key='wrong'
        if self.mode=='no_readback' and self.posts==8:
            self.cache.pop()
        return dict(cached=True,id=key)

    def test_repair_and_idle(self):
        for size in (8,8,7):
            self.assertIn('readback '+str(size),self.job.tick()[0])
        self.assertEqual(self.cache[-1]['id'],self.db.chain.tip.hex())
        self.assertEqual(self.job.tick()[0],'tip present')
        calls=self.calls
        self.assertEqual(self.job.tick()[0],'idle')
        self.assertEqual(self.calls,calls)
        self.assertEqual(self.posts,23)
        self.add(1)
        self.assertIn('readback 1',self.job.tick()[0])

    def test_status_replaced(self):
        import json
        from relay_backfill import report
        report(self.path.parent,'tip present',120)
        report(self.path.parent,'cache full',3600)
        info=json.loads((self.path.parent/'backfill-status.json').read_text())
        self.assertEqual(info['result'],'cache full')
        self.assertEqual(info['retry_seconds'],3600)

    def test_competing_operator(self):
        self.job.sleep=lambda _:self.cache.append(dict(self.cache[0]))
        self.assertIn('cache moved',self.job.step()[0])
        self.assertEqual(self.posts,0)

    def test_preview(self):
        self.job.publish=False
        self.assertIn('preview',self.job.tick()[0])
        self.assertEqual(self.posts,0)

    def test_paused_cache(self):
        for mode,delay in [('full',3600),('throttle',900)]:
            self.mode=mode
            self.assertEqual(self.job.step()[1],delay)
            self.assertEqual(request(self.port,'status')['local_height'],24)
        self.assertEqual(self.posts,0)

    def test_timeout_resumes(self):
        self.mode='timeout'
        self.assertIn('HOLD',self.job.step()[0])
        self.mode=''
        self.assertIn('readback 8',self.job.tick()[0])
        self.assertEqual(len({r['id'] for r in self.cache}),10)

    def test_wrong_network(self):
        self.mode='foreign'
        self.assertIn('HOLD',self.job.step()[0])
        self.assertEqual(self.posts,0)

    def test_bad_response(self):
        self.mode='wrong'
        self.assertIn('bad acknowledgement',self.job.step()[0])
        self.assertEqual(self.posts,1)

    def test_readback(self):
        self.mode='no_readback'
        self.assertIn('readback incomplete',self.job.step()[0])

    def test_bounded_search(self):
        for i in range(17):
            self.store(ResearchHeader(bytes(32),sha256(b'').digest(),1,1,i).encode())
        self.assertIn('searching',self.job.tick()[0])
        self.assertEqual(self.calls,3)
        self.assertIn('readback 8',self.job.tick()[0])

    def test_changed_tip(self):
        self.job.sleep=lambda _:self.add(1)
        self.assertIn('local tip changed',self.job.step()[0])
        self.assertEqual(self.posts,0)

    def test_broken_cache(self):
        self.cache[0]['data']='AAAA'
        self.assertIn('HOLD',self.job.step()[0])
        self.assertEqual(self.posts,0)

    def test_coindown_does_not_lock_writer(self):
        started,release=Event(),Event()
        def wait(_):
            started.set()
            release.wait(5)
        self.job.sleep=wait
        self.mode='lost'
        worker=Thread(target=self.job.step,daemon=True)
        worker.start()
        try:
            self.assertTrue(started.wait(3))
            self.assertEqual(request(self.port,'status')['local_height'],24)
            with closing(sqlite3.connect(self.path,timeout=.2)) as db:
                db.execute("BEGIN EXCLUSIVE")
                db.rollback()
        finally:
            release.set()
            worker.join(5)
        self.assertFalse(worker.is_alive())


class InstallerTest(unittest.TestCase):
    def test_service_account_and_journal(self):
        import plistlib
        import imac_backfill as mac
        data='/Users/relaymsv/.msv-service-abc/relay'
        peer=dict(UserName='relaymsv',ProgramArguments=['--port','18444','--data-dir',data,'--discover-peers'])
        path=mac.locations(peer,Path('/Users/relaymsv'))
        source=(ROOT/'scripts/relay_backfill.py').read_text()
        args=mac.arguments(source,path)
        self.assertNotIn('--publish',args)
        conf=plistlib.loads(plistlib.dumps(mac.config(args)))
        self.assertEqual(conf['UserName'],'relaymsv')
        self.assertEqual(conf['ProgramArguments'][-2:],['--watch','--publish'])
        self.assertEqual(conf['ProgramArguments'][-4],str(Path(data)/'v2.sqlite3'))
        with self.assertRaises(SystemExit):
            mac.locations(dict(peer,UserName='root'),Path('/Users/relaymsv'))


if __name__=='__main__':
    unittest.main()
