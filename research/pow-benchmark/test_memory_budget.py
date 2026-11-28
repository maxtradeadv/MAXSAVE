import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from memory_budget import MemoryBudget,estimate_mib
from randomx_native_session import NativeSession

class BudgetTests(unittest.TestCase):
    def test_admission_and_idempotence(self):
        b=MemoryBudget(3072)
        a=b.reserve(True,4)
        self.assertEqual(b.used_mib,2624)
        c=b.reserve(False,1)
        with self.assertRaises(MemoryError):
            b.reserve(False,1)
        a.close()
        a.close()
        self.assertEqual(b.used_mib,336)
        c.close()
        self.assertEqual(b.used_mib,0)
    def test_atomic_admission(self):
        b=MemoryBudget(3072)
        def attempt(i):
            try:
                return b.reserve(True,1)
            except MemoryError:
                return None
        with ThreadPoolExecutor(max_workers=4) as pool:
            leases=list(pool.map(attempt,range(8)))
        accepted=[x for x in leases if x is not None]
        self.assertEqual(len(accepted),1)
        accepted[0].close()
        self.assertEqual(b.used_mib,0)
    def test_spawn_failure_releases(self):
        b=MemoryBudget(3072)
        with patch("randomx_native_session.subprocess.Popen",side_effect=OSError("spawn")) as spawn:
            with self.assertRaises(OSError):
                NativeSession(sys.executable,bytes(32),budget=b)
            spawn.assert_called_once()
        self.assertEqual(b.used_mib,0)
    def test_invalid(self):
        for n in (0,5,True):
            with self.assertRaises(ValueError):
                estimate_mib(True,n)
