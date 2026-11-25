import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from randomx_native_light import NativeLight, MAX_BATCH
from pow_header_candidate import FORMAT

class NativeBatchTests(unittest.TestCase):
    def test_order_and_one_process(self):
        native = NativeLight(sys.executable)
        raw = bytes(FORMAT.size)
        with patch("randomx_native_light.subprocess.run",
                   return_value=SimpleNamespace(stdout=b"00"*32+b"\n"+b"ff"*32+b"\n")) as call:
            self.assertEqual(native.batch(b"k"*32,[raw,raw]),(bytes(32),b"\xff"*32))
            self.assertEqual(call.call_count,1)

    def test_limits(self):
        native = NativeLight(sys.executable)
        with patch("randomx_native_light.subprocess.run") as call:
            for headers in ([], [bytes(FORMAT.size)]*(MAX_BATCH+1), [b"bad"]):
                with self.assertRaises(ValueError):
                    native.batch(b"k"*32,headers)
            call.assert_not_called()

    def test_incomplete_output(self):
        native = NativeLight(sys.executable)
        with patch("randomx_native_light.subprocess.run",
                   return_value=SimpleNamespace(stdout=b"00"*32+b"\n")):
            with self.assertRaises(ValueError):
                native.batch(b"k"*32,[bytes(FORMAT.size)]*2)
