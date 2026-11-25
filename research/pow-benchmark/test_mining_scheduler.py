import unittest
from dataclasses import replace
from pow_header_candidate import ResearchHeader, MAX_TARGET
from mining_scheduler import MiningScheduler, MAX_SLICE

class Fake:
    def __init__(self, key, log):
        self.key, self.log = key, log
        self.closed = False
        self.digest = b"\xff"*32
        self.hook = None
        log.append(("open", key))
    def __call__(self, key, raw):
        assert not self.closed and key == self.key
        self.log.append(("hash", ResearchHeader.decode(raw).nonce))
        if self.hook:
            self.hook()
        return self.digest
    def close(self):
        self.closed = True
        self.log.append(("close", self.key))

class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.key = b"k"*32
        self.template = ResearchHeader(b"p"*32,b"q"*32,1,123,7)
        self.m = MiningScheduler("unused",factory=lambda exe,key,fast:Fake(key,self.log))
        self.addCleanup(self.m.close)
    def test_reuse_and_rotation(self):
        self.m.set_job(self.template,self.key)
        first = self.m.session
        self.assertEqual(self.m.run_slice(2).next_nonce,9)
        self.m.set_job(self.template,self.key)
        self.assertEqual(self.m.run_slice(1).next_nonce,10)
        self.m.set_job(replace(self.template,timestamp=124),self.key)
        self.assertIs(self.m.session,first)
        self.assertEqual(self.m.run_slice(1).next_nonce,8)
        new = b"z"*32
        self.m.set_job(self.template,new)
        self.assertTrue(first.closed)
        self.assertEqual(self.log[-2:],[("close",self.key),("open",new)])
        self.assertEqual(self.m.run_slice(1).next_nonce,8)
    def test_cancel_and_solution(self):
        self.m.set_job(self.template,self.key)
        self.m.session.hook = self.m.request_stop
        self.m.session.digest = bytes(32)
        result = self.m.run_slice(4)
        self.assertTrue(result.cancelled)
        self.assertIsNone(result.header)
        self.assertEqual(result.attempts,1)
        self.m.set_job(self.template,self.key)
        self.m.session.hook = None
        result = self.m.run_slice(4)
        self.assertEqual(result.header.nonce,8)
        with self.assertRaises(RuntimeError):
            self.m.run_slice(1)
    def test_bound_and_failure(self):
        self.m.set_job(replace(self.template,nonce=(1<<64)-1),self.key)
        self.assertEqual(self.m.run_slice(4).attempts,1)
        self.assertEqual(self.m.run_slice(4).attempts,0)
        with self.assertRaises(ValueError):
            self.m.run_slice(MAX_SLICE+1)
        self.m.set_job(self.template,self.key)
        self.m.session.digest = b"bad"
        with self.assertRaises(RuntimeError):
            self.m.run_slice(1)
        self.assertIsNone(self.m.session)

class ParallelSchedulerTests(unittest.TestCase):
    def test_order_bounds_and_key_rotation(self):
        log = []
        class BatchFake(Fake):
            def batch(self,key,headers):
                return tuple(self(key,raw) for raw in headers)
        def factory(exe,key,fast,secure_jit,threads):
            self.assertEqual(threads,4)
            return BatchFake(key,log)
        header = ResearchHeader(b"p"*32,b"q"*32,1,123,7)
        with MiningScheduler("unused",threads=4,factory=factory) as miner:
            miner.set_job(header,b"k"*32)
            self.assertEqual(miner.run_slice(5).next_nonce,12)
            self.assertEqual([v for k,v in log if k=="hash"],list(range(7,12)))
            first = miner.session
            miner.set_job(header,b"z"*32)
            self.assertTrue(first.closed)
            self.assertEqual(miner.run_slice(1).next_nonce,8)
            miner.session.digest=bytes(32)
            result=miner.run_slice(4)
            self.assertEqual(result.header.nonce,8)
            self.assertEqual(result.attempts,4)
            self.assertEqual(result.next_nonce,12)
