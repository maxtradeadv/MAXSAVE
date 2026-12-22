from ipaddress import ip_network
from types import SimpleNamespace
from unittest import TestCase

from scripts.mesh_health import MeshMetrics
from scripts.profile_miner import Timing


class MetricsTests(TestCase):
    def setUp(self):
        self.events = []
        self.metrics = MeshMetrics(10, self.events.append)

    def test_groups_on_local_tip_only(self):
        peers = {"one": 7, "two": 7, "three": 7, "four": 7, "old": 5}
        groups = {"one": 12, "two": 12, "three": ip_network("192.0.2.0/24"), "old": 34}
        for now in (12, 18):
            self.metrics.observe(now, "diverse", 7, peers, groups)
        self.assertEqual(self.events, [dict(state="diverse", verified=5, matching=4,
                                           unknown=1, groups=2, asn_groups=1,
                                           elapsed_s=2, first_alignment_s=2)])

    def test_recovery_starts_after_initial_alignment(self):
        for now, state in [(11, "isolated"), (15, "limited"), (20, "stalled"),
                           (22, "fork"), (25, "isolated"), (30, "limited")]:
            peers = {} if state == "isolated" else {"a": 1}
            self.metrics.observe(now, state, 1, peers, {})
        self.assertEqual(self.events[1]["first_alignment_s"], 5)
        self.assertNotIn("recovery_s", self.events[1])
        self.assertEqual(self.events[-1]["recovery_s"], 10)

    def test_first_completed_nonempty_batch_only(self):
        ticks = iter([60, 61, 65, 70, 71, 72])
        timing = Timing(lambda: next(ticks), metrics=self.metrics)
        run = timing.measure("hash", lambda n: SimpleNamespace(attempts=n))
        for count in (0, 3, 4):
            self.assertEqual(run(count).attempts, count)
        self.assertEqual(self.events, [dict(first_batch_s=60, within_60s=True)])

    def test_late_batch(self):
        self.metrics.batch(71, 1)
        self.assertFalse(self.events[0]["within_60s"])

    def test_profile_window_preserves_counts(self):
        ticks = iter([0, 20, 26, 60])
        timing = Timing(lambda: next(ticks), emit=lambda *args, **kwargs: None, metrics=self.metrics)
        run = timing.measure("hash", lambda n: SimpleNamespace(attempts=n))
        run(100)
        run(170)
        self.assertEqual(self.events[-1], dict(profile_s=60, hash_s=54, attempts=270))
