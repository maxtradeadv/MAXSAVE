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

    def test_offline_ports_are_loopback_only(self):
        from scripts.mesh_loopback_test import check_target
        ports = (8000, 8001)
        for port in ports:
            check_target("socket.connect", (None, ("127.0.0.1", port)), ports)
        for endpoint in [("127.0.0.1", 8002), ("192.0.2.1", 8001)]:
            with self.assertRaises(PermissionError):
                check_target("socket.connect", (None, endpoint), ports)

    def test_fifo_counts_each_arrival_deadline(self):
        from scripts.startup_capacity import capacity
        # One simultaneous arrival batch, exactly one transfer per second.
        result = capacity(100, 125000, 1, 1)
        self.assertEqual(result["transfer_within_60s"], 60)
        self.assertEqual(result["transfer_p95_s_ceiling"], 95)
        self.assertEqual(result["total_bytes"], 12500000)
        spread = capacity(100, 125000, 1, 86400)
        self.assertEqual(spread["transfer_within_60s"], 100)
        self.assertLess(spread["transfer_p95_s_ceiling"], 95)
        for value in (0, 1000001):
            with self.assertRaises(ValueError):
                capacity(value, 125000, 1, 1)


class ProfileTests(unittest.TestCase):
    def test_full_audit_requires_fresh_start_and_exact_match(self):
        from scripts.mesh_field import AuditProfile
        profile = AuditProfile(3240)
        for line in ("verifikasi historis · 60/3240", "state cabang aktif cocok · blok 3240",
                     "verifikasi historis · 0/3240", "state cabang aktif cocok · blok 120",
                     '[mesh] {"profile_s":60,"hash_s":45,"attempts":90}',
                     '[mesh] {"profile_s":120,"hash_s":117,"attempts":234}'):
            self.assertIsNone(profile.receive(line))
        self.assertIsNone(profile.summary()["audit_match_height"])
        row = profile.receive("state cabang aktif cocok · blok 3240")
        self.assertEqual(row["effective_hs"], 1.8)
        self.assertEqual(row["active_hs"], 2)
        self.assertTrue(row["at_least_90_percent"])
        self.assertEqual(row["windows"], 2)
        self.assertEqual(row["audit_match_height"], 3240)

    def test_invalid_and_empty_profiles(self):
        from scripts.mesh_field import AuditProfile
        profile = AuditProfile()
        profile.receive("verifikasi historis · 0/120")
        for event in ('{"profile_s":60}', '{"profile_s":61,"hash_s":62,"attempts":88}',
                      '{"profile_s":60,"hash_s":60,"attempts":true}'):
            with self.assertRaises(ValueError):
                profile.receive("[mesh] " + event)
        self.assertIsNone(profile.summary()["at_least_90_percent"])
