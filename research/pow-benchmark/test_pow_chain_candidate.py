import unittest
from hashlib import sha256
from dataclasses import replace
from pow_header_candidate import ResearchHeader,MAX_TARGET
from pow_chain_candidate import ResearchChain,FutureBlock

class ChainTests(unittest.TestCase):
    def setUp(self):
        self.anchor=b"a"*32
        self.payload=b"lab"
        self.calls=[]
        self.digest=bytes(32)
        def backend(key,raw):
            self.calls.append((key,raw))
            return self.digest
        self.chain=ResearchChain(self.anchor,100,MAX_TARGET,backend)
    def header(self,parent,time,nonce=0):
        target,_=self.chain.context(parent)
        return ResearchHeader(parent,sha256(self.payload).digest(),target,time,nonce)
    def add(self,parent,time,nonce=0):
        return self.chain.accept(self.header(parent,time,nonce).encode(),self.payload,local_time=time)
    def test_reject_without_state_change(self):
        h=self.header(self.anchor,160)
        for bad,payload,now in [(replace(h,target=1),self.payload,160),
                (replace(h,parent=b"b"*32),self.payload,160),
                (h,b"bad",160),(replace(h,timestamp=100),self.payload,160),
                (h,self.payload,1)]:
            with self.assertRaises(ValueError):
                self.chain.accept(bad.encode(),payload,local_time=now)
        self.assertEqual(len(self.calls),0)
        self.assertEqual(self.chain.tip,self.anchor)
        self.assertEqual(len(self.chain.entries),1)
        e=self.add(self.anchor,160)
        self.assertEqual(self.chain.accept(h.encode(),self.payload,local_time=160),e)
        self.assertEqual(len(self.calls),1)
    def test_branch_work_and_reorg(self):
        a=b=self.anchor
        for i in range(1,61):
            a=self.add(a,100+i*60).block_id
            b=self.add(b,100+i*15,1).block_id
        self.assertEqual(self.chain.tip,a)
        ta,_=self.chain.context(a)
        tb,_=self.chain.context(b)
        self.assertEqual(ta,MAX_TARGET)
        self.assertEqual(tb,(1<<254)-1)
        for i in range(61,64):
            a=self.add(a,100+i*60).block_id
        b=self.add(b,100+61*15,1).block_id
        self.assertEqual(self.chain.tip,b)
        self.assertEqual(self.chain.entries[b].height,61)
        self.assertEqual(self.chain.entries[b].cumulative_work,64)
        self.assertEqual(self.chain.active_path()[-1],b)
    def test_failed_proof(self):
        p=self.anchor
        for i in range(1,61):
            p=self.add(p,100+i*15).block_id
        self.digest=b"\xff"*32
        h=self.header(p,1015)
        old=self.chain.tip
        with self.assertRaises(ValueError):
            self.chain.accept(h.encode(),self.payload,local_time=1015)
        self.assertEqual(self.chain.tip,old)
        self.assertNotIn(h.block_id,self.chain.entries)
    def test_future_retry(self):
        h=self.header(self.anchor,200)
        with self.assertRaises(FutureBlock):
            self.chain.accept(h.encode(),self.payload,local_time=100)
        self.chain.accept(h.encode(),self.payload,local_time=140)
    def test_limit_and_backend_failure(self):
        c=ResearchChain(self.anchor,100,MAX_TARGET,lambda k,r:b"bad",max_entries=2)
        h=self.header(self.anchor,160)
        with self.assertRaises(ValueError):
            c.accept(h.encode(),self.payload,local_time=160)
        self.assertEqual(len(c.entries),1)
        c=ResearchChain(self.anchor,100,MAX_TARGET,lambda k,r:bytes(32),max_entries=2)
        e=c.accept(h.encode(),self.payload,local_time=160)
        h2=replace(h,parent=e.block_id,timestamp=220)
        with self.assertRaises(RuntimeError):
            c.accept(h2.encode(),self.payload,local_time=220)
