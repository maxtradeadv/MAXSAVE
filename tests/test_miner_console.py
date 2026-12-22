import io
import os
import unittest
from unittest.mock import patch

from scripts.miner_console import metric, tagged


class Terminal(io.StringIO):
    def isatty(self):
        return True


class ConsoleTest(unittest.TestCase):
    @patch.dict(os.environ, NO_COLOR="1")
    def test_terminal_aligns_categories_and_deduplicates_profile(self):
        with patch("sys.stdout", Terminal()) as stream:
            tagged("[net] initial peer synchronization pending")
            metric(dict(state="limited", verified=1, matching=1, groups=1, first_alignment_s=12))
            metric(dict(first_batch_s=15.1, within_60s=True))
            metric(dict(profile_s=62, attempts=80, hash_s=57))
            tagged("[profil] 62s · 80 hash · efektif 1.3 H/s · hash 57s · sync 4s")
            tagged("[cpu] waiting")
            tagged("[2026-12-22 16:40:40.846] miner speed")
        rows = stream.getvalue().splitlines()
        self.assertEqual(len(rows), 7)
        for row in rows:
            self.assertRegex(row, r"^\[\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}\] (net   |miner |cpu   )\S")
        self.assertIn("sinkron awal 12.000s", rows[1])
        self.assertIn("batch pertama", rows[2])
        self.assertIn("profil", rows[3])
        self.assertIn("sync 4s", rows[4])

    def test_redirect_keeps_field_format(self):
        with patch("sys.stdout", io.StringIO()) as stream:
            metric({"profile_s": 62})
            tagged("[profil] 62s")
            tagged("[net] waiting")
        self.assertEqual(stream.getvalue(), '[mesh] {"profile_s": 62}\n[profil] 62s\n[net] waiting\n')
