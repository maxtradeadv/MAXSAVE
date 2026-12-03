import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from verified_proof_cache import VerifiedProofCache

class ProofCacheTests(unittest.TestCase):
    def test_reopen_tamper_and_binary_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            exe=root/"native"
            exe.write_bytes(b"engine-v1")
            key=b"k"*32
            raw=b"h"*120
            calls=[]
            def backend(k,r):
                calls.append((k,r))
                return b"d"*32
            cache=VerifiedProofCache(root/"cache",exe)
            self.assertEqual(cache.resolve(key,raw,backend),b"d"*32)
            cache.close()
            cache=VerifiedProofCache(root/"cache",exe)
            self.assertEqual(cache.resolve(key,raw,backend),b"d"*32)
            self.assertEqual(len(calls),1)
            with cache.db:
                cache.db.execute("UPDATE proofs SET digest=?",(b"x"*32,))
            self.assertEqual(cache.resolve(key,raw,backend),b"d"*32)
            self.assertEqual(len(calls),2)
            self.assertEqual(cache.resolve(b"z"*32,raw,backend),b"d"*32)
            cache.close()
            exe.write_bytes(b"engine-v2")
            cache=VerifiedProofCache(root/"cache",exe)
            self.assertEqual(cache.resolve(key,raw,backend),b"d"*32)
            self.assertEqual(len(calls),4)
            cache.close()
