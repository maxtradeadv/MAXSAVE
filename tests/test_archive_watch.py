from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine-v2"))
import archive_node as node


class WatchTests(unittest.TestCase):
    def test_initial_discovery_retries_then_retains_peer(self):
        args = SimpleNamespace(peer=None, pages=3)
        peer = object()
        chain = SimpleNamespace(head=SimpleNamespace(height=7), tip=bytes(32))
        with patch.object(node, "clients", side_effect=[ValueError("no public peers found"),
                          OSError(), peer, ValueError()]), patch.object(
                node, "follow_once", return_value=chain) as follow, patch.object(
                node.time, "sleep", side_effect=[None, None, None, KeyboardInterrupt]) as sleep:
            with self.assertRaises(KeyboardInterrupt):
                node.watch(args, None, None, None)
            self.assertEqual([call.args for call in sleep.call_args_list], [(60,)]*4)
            self.assertEqual([call.args for call in follow.call_args_list], [(peer,None,None,None,3)]*2)

    def test_loopback_is_explicit_and_exclusive(self):
        args = SimpleNamespace(peer=None, local_relay=True, pages=1)
        local = node.clients(args)
        self.assertFalse(local.public_only)
        self.assertEqual(local.urls, ("http://127.0.0.1:18444/api/v2/",))
        args.local_relay = False
        args.peer = list(local.urls)
        self.assertTrue(node.clients(args).public_only)
        for action, extra in [("recover",[]), ("restore-audit",[]), ("watch",["--discover"]),
                              ("watch",["--peer","https://example.org/api/v2/"])]:
            with patch.object(sys,"argv",["archive_node.py",action,"--local-relay",
                              "--root","unused","--native","unused"]+extra), self.assertRaises(SystemExit) as ex:
                node.main()
            self.assertEqual(ex.exception.code,2)
