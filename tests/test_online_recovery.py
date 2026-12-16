import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from online_node import Verifier

class VerifierRecoveryTests(unittest.TestCase):
    def test_timeout_retries_identical_proof_in_fresh_process(self):
        key,raw=bytes(32),bytes(120)
        first,second=Mock(),Mock()
        first.key=second.key=key
        first.side_effect=TimeoutError("native response timeout")
        second.return_value=bytes(32)
        with patch("online_node.NativeSession",side_effect=[first,second]) as factory, patch("online_node.time.sleep") as sleep:
            with Verifier("native") as verify:
                self.assertEqual(verify(key,raw),bytes(32))
                first.assert_called_once_with(key,raw)
                second.assert_called_once_with(key,raw)
                first.close.assert_called_once()
                sleep.assert_called_once_with(2)
                self.assertEqual(factory.call_count,2)
            second.close.assert_called_once()

    def test_startup_timeout_retries(self):
        key,raw=bytes(32),bytes(120)
        fresh=Mock(return_value=bytes(32))
        fresh.key=key
        with patch("online_node.NativeSession",side_effect=[TimeoutError("startup"),fresh]), patch("online_node.time.sleep"):
            with Verifier("native") as verify:
                self.assertEqual(verify(key,raw),bytes(32))

    def test_invalid_digest_protocol_is_not_silently_retried(self):
        key,raw=bytes(32),bytes(120)
        session=Mock(side_effect=RuntimeError("invalid native digest"))
        session.key=key
        with patch("online_node.NativeSession",return_value=session),patch("online_node.time.sleep") as sleep:
            with Verifier("native") as verify:
                with self.assertRaisesRegex(RuntimeError,"invalid native digest"):
                    verify(key,raw)
            sleep.assert_not_called()

    def test_slow_child_exit_blocks_replacement_until_cleanup(self):
        key,raw=bytes(32),bytes(120)
        timeout=subprocess.TimeoutExpired("native",10)
        old=Mock(side_effect=timeout)
        old.key=key
        old.close.side_effect=[timeout,None]
        fresh=Mock(return_value=bytes(32))
        def start(*args,**kwargs):
            if not old.called:
                return old
            self.assertEqual(old.close.call_count,2)
            return fresh
        with patch("online_node.NativeSession",side_effect=start),patch("online_node.time.sleep"):
            with Verifier("native") as verify:
                self.assertEqual(verify(key,raw),bytes(32))
        old.assert_called_once_with(key,raw)
        fresh.assert_called_once_with(key,raw)
