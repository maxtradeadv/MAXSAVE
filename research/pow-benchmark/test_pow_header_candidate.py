import unittest
from pow_header_candidate import (ResearchHeader, FORMAT, key_anchor, epoch_key,
                                  verify_proof, MAX_TARGET)


class ResearchHeaderTests(unittest.TestCase):
    def setUp(self):
        self.header = ResearchHeader(b"a"*32, b"b"*32, (1 << 240)-1, 123456, 9)

    def test_encoding_and_version(self):
        raw = self.header.encode()
        self.assertEqual(len(raw), FORMAT.size)
        self.assertEqual(raw[:8], b"MSVPOW02")
        self.assertEqual(raw[-16:].hex(), "000000000001e2400000000000000009")
        self.assertEqual(ResearchHeader.decode(raw), self.header)
        with self.assertRaises(ValueError):
            ResearchHeader.decode(b"MSVLOCAL"+raw[8:])
        with self.assertRaises(ValueError):
            ResearchHeader.decode(raw+b"x")

    def test_epoch_branch_keys(self):
        genesis = b"g"*32
        self.assertEqual([key_anchor(h) for h in (1,2048,2049,4096,4097)],
                         [0,0,1984,1984,4032])
        def branch_a(h):
            return genesis if h == 0 else b"a"*32
        def branch_b(h):
            return genesis if h == 0 else b"b"*32
        self.assertEqual(epoch_key(genesis,1,branch_a),epoch_key(genesis,2048,branch_b))
        self.assertNotEqual(epoch_key(genesis,2049,branch_a),epoch_key(genesis,2049,branch_b))
        self.assertEqual(epoch_key(genesis,2049,branch_a),epoch_key(genesis,4096,branch_a))
        with self.assertRaises(ValueError):
            epoch_key(genesis,1,lambda h:b"x"*32)

    def test_fail_closed_proof_contract(self):
        key = b"k"*32
        target = self.header.target
        calls = []
        def boundary(k,raw):
            calls.append((k,raw))
            return target.to_bytes(32,"big")
        self.assertEqual(verify_proof(self.header,target,key,boundary),1<<16)
        self.assertEqual(calls,[(key,self.header.encode())])
        with self.assertRaises(ValueError):
            verify_proof(self.header,target-1,key,boundary)
        with self.assertRaises(ValueError):
            verify_proof(self.header,target,key,lambda k,b:(target+1).to_bytes(32,"big"))
        with self.assertRaises(ValueError):
            verify_proof(self.header,target,key,lambda k,b:b"bad")
        with self.assertRaises(RuntimeError):
            verify_proof(self.header,target,key,None)
        def failed(k,b):
            raise RuntimeError("native failure")
        with self.assertRaisesRegex(RuntimeError,"native failure"):
            verify_proof(self.header,target,key,failed)
