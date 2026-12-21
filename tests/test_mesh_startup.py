import unittest

from scripts.verify_mesh_startup import Startup


class StartupTests(unittest.TestCase):
    alignment = '[mesh] {"first_alignment_s": 10}'
    audit = "bg    verifikasi historis · 0/3240\n"
    batch = '[mesh] {"first_batch_s": 61, "within_60s": false, "unexpected": "private"}'

    def test_only_aggregate_metrics(self):
        startup = Startup(3240)
        for line in ("ordinary log", self.alignment, self.audit):
            self.assertIsNone(startup.receive(line))
        self.assertEqual(startup.receive(self.batch), dict(
            first_batch_s=61, within_60s=False, first_alignment_s=10, audit_started=True))

    def test_wrong_audit_height(self):
        startup = Startup(123)
        startup.receive(self.alignment)
        startup.receive(self.audit)
        with self.assertRaisesRegex(RuntimeError, "audit"):
            startup.receive(self.batch)

    def test_no_alignment(self):
        startup = Startup(3240)
        startup.receive(self.audit)
        with self.assertRaisesRegex(RuntimeError, "alignment"):
            startup.receive(self.batch)
