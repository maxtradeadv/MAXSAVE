import unittest
from types import SimpleNamespace
import json
from maxsave.global_relay import announcements, GENESIS, BATCH

class RelayAnnouncementTests(unittest.TestCase):
    def test_first_connect_and_tip_change(self):
        def block(i):
            return SimpleNamespace(header=SimpleNamespace(block_id=i.to_bytes(32,"big")),encode=lambda: b"fixture")
        blocks=[block(i) for i in range(1,11)]
        peer=SimpleNamespace(active_blocks=lambda:tuple(blocks))
        tip, frames=announcements(peer,None)
        self.assertEqual(len(frames),BATCH)
        self.assertEqual(json.loads(frames[0])["genesis"],GENESIS)
        self.assertEqual(announcements(peer,tip),(tip,[]))
        blocks.append(block(11))
        new, frames=announcements(peer,tip)
        self.assertNotEqual(new,tip)
        self.assertEqual(len(frames),1)
    def test_empty(self):
        peer=SimpleNamespace(active_blocks=lambda:())
        self.assertEqual(announcements(peer,None),(GENESIS,[]))
