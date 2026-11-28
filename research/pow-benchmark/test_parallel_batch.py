import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from randomx_native_light import NativeLight
from pow_header_candidate import FORMAT

class ParallelBatchTests(unittest.TestCase):
    def test_flags(self):
        native = NativeLight(sys.executable,fast=True,secure_jit=True,threads=4)
        with patch("randomx_native_light.subprocess.run",
                   return_value=SimpleNamespace(stdout=(b"00"*32+b"\n")*2)) as run:
            self.assertEqual(native.batch(bytes(32),[bytes(FORMAT.size)]*2),(bytes(32),)*2)
            self.assertEqual(run.call_args.args[0][1:5],["--fast","--secure-jit","--threads","4"])
    def test_invalid_threads(self):
        for n in (0,5,True,2.0):
            with self.assertRaises(ValueError):
                NativeLight(sys.executable,threads=n)
