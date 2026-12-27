import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts.mesh_field import preflight, summarize


class FieldTrial(TestCase):
    def test_anonymous_summary(self):
        events = ['wallet private-line', '[mesh] {"first_alignment_s": 4, "url":"private-host"}',
                  'bg    verifikasi historis · 0/3240', '[mesh] {"first_batch_s": 8}',
                  '[mesh] {"state":"isolated"}', '[mesh] {"recovery_s":3}',
                  'bg    state cabang aktif cocok · blok 3240']
        result = summarize(events)
        self.assertNotIn("private", json.dumps(result))
        self.assertTrue(result["audit_before_batch"])
        self.assertEqual(result["audit_match_height"], 3240)
        self.assertEqual(result["max_recovery_s"], 3)
        self.assertEqual(result["isolation_events"], 1)
        self.assertTrue(summarize(events + ["historical audit mismatch"])["audit_failed"])
        for bad in (events + events, events[:2], events + ['[mesh] {"recovery_s":NaN}']):
            with self.assertRaises(ValueError):
                summarize(bad)

    def test_three_desktop_targets_without_running_engine(self):
        with TemporaryDirectory() as tmp:
            seeds = Path(tmp) / "seeds.json"
            seeds.write_text('["https://relay.example/api/v2/"]', encoding="utf-8")
            for system, arch, variant in (("Darwin", "x86_64", "macos-x64"),
                                          ("Windows", "AMD64", "windows-x64"),
                                          ("Darwin", "arm64", None)):
                with patch("platform.system", return_value=system), patch("platform.machine", return_value=arch), \
                        patch("maxsave.native_release.find_archive", return_value=b"fixture") as lookup:
                    result = preflight(seeds)
                    self.assertEqual(result["platform"], variant)
                    self.assertEqual(result["signed_zip"], bool(variant))
                    self.assertEqual(lookup.called, bool(variant))
                    self.assertFalse(result["network_tested"])
                    self.assertEqual(result["configured_https_hosts"], 1)

    def test_roadmap_register(self):
        def expand(numbers):
            ids = []
            for group in numbers.split(","):
                limits = list(map(int, group.split("–")))
                ids.extend(range(limits[0], limits[-1]+1))
            return ids

        doc = Path(__file__).resolve().parents[1] / "docs" / "NETWORK_ROADMAP.md"
        text = doc.read_text(encoding="utf-8")
        section = text.split("## Register 70 pekerjaan\n")[1].split("\n## ")[0]
        rows = [line.strip("|").split("|") for line in section.splitlines()
                if line.startswith("| ") and line[2].isdigit()]
        self.assertEqual([int(row[0]) for row in rows], list(range(1, 71)))
        for row in rows:
            self.assertEqual(len(row), 4)
            self.assertTrue(all(field.strip() for field in row))
            self.assertIn(row[2].strip(), {"Kode", "Tuntas", "Parsial", "Kajian", "Uji", "Terbuka"})
        summary = [line.strip("|").split("|") for line in section.splitlines()
                   if line.startswith("| ") and line.count("|") == 4 and line.split("|")[2].strip().isdigit()]
        self.assertEqual({item[0].strip() for item in summary}, {row[2].strip() for row in rows})
        for status, count, numbers in summary:
            ids = expand(numbers)
            self.assertEqual(len(ids), int(count))
            self.assertEqual(ids, [int(r[0]) for r in rows if r[2].strip() == status.strip()])
        remaining = text.split("### Pekerjaan tersisa\n")[1].split("\n\nPengukuran")[0]
        open_ids = [number for line in remaining.splitlines()
                    if line.startswith("| ") and line[2].isdigit()
                    for number in expand(line.split("|")[1])]
        self.assertEqual(sorted(open_ids),
                         [int(row[0]) for row in rows
                          if row[2].strip() in {"Parsial", "Kajian", "Terbuka"}])

    def test_release_metrics_keep_only_aggregate_counts(self):
        events = ['[mesh] {"first_alignment_s": 2}', '[mesh] {"first_batch_s": 7}']
        row = '[mesh] {"release_sources":2,"release_operator_labels":1,"labels":["west"]}'
        result = summarize([row] + events)
        self.assertEqual(result["release_sources"], 2)
        self.assertEqual(result["release_operator_labels"], 1)
        self.assertNotIn("west", json.dumps(result))
        for bad in ('{"release_sources":true}', '{"release_sources":1,"release_operator_labels":2}'):
            with self.assertRaises(ValueError):
                summarize(["[mesh] "+bad]+events)

    def trial(self, ident, complete=True):
        lines = ["[mesh] " + json.dumps(dict(trial_id=ident * 16, light=True, threads=1,
                                             journal_present=False, recover_release=True, url="private"))]
        if complete:
            lines += ['[mesh] {"first_alignment_s":3}', 'verifikasi historis · 1',
                      '[mesh] {"first_batch_s":60.0,"within_60s":false}']
        return summarize(lines, "imac")

    def test_counts_incomplete_and_uses_unrounded_deadline(self):
        from scripts.mesh_field import compare
        row = self.trial("a")
        self.assertNotIn("private", json.dumps(row))
        group, = compare([row, self.trial("b", False)])["groups"]
        self.assertEqual((group["sessions"], group["incomplete"], group["within_60s"]), (2, 1, 0))
        self.assertEqual(group["median_batch_s"], 60)
        self.assertEqual((group["audit_before_batch"], group["audit_matches"]), (1, 0))

    def test_separate_groups_and_audit_failure(self):
        from scripts.mesh_field import compare
        result = compare([dict(self.trial("a"), within_60s=True, audit_failed=True),
                          dict(self.trial("b"), journal_present=True),
                          dict(self.trial("c"), device="windows", private="private")])
        self.assertTrue(result["audit_failed"])
        self.assertEqual(len(result["groups"]), 3)
        self.assertFalse(any(g["within_60s"] for g in result["groups"]))
        self.assertNotIn("private", json.dumps(result))

    def test_duplicate_invalid_and_legacy_trials(self):
        from scripts.mesh_field import compare
        row = self.trial("a")
        with self.assertRaises(ValueError):
            compare([row, dict(row, device="macbook")])
        for change in (dict(threads=True), dict(device="hostname"), dict(first_batch_s=float("nan")),
                       dict(first_batch_s=45), dict(trial_id=None)):
            with self.assertRaises(ValueError):
                compare([dict(row, **change)])
        with self.assertRaises(ValueError):
            summarize([], "windows")

    def test_profile_stops_at_matching_release_without_exposing_peers(self):
        window = '[mesh] {"profile_s":60,"hash_s":50,"attempts":120,"peer":"private"}'
        lines = ["verifikasi historis · 0/3240", '[mesh] {"first_alignment_s":2}',
                 '[mesh] {"first_batch_s":3}', window]
        partial = summarize(lines)["audit_profile"]
        self.assertIsNone(partial["audit_match_height"])
        self.assertFalse(partial["at_least_90_percent"])
        lines.extend(["state cabang aktif cocok · blok 3240", window])
        row = summarize(lines)
        self.assertEqual(row["audit_profile"]["windows"], 1)
        self.assertEqual(row["audit_profile"]["audit_match_height"], 3240)
        self.assertNotIn("private", json.dumps(row))
        self.assertNotIn("audit_profile", summarize(lines + ["validasi gagal · mismatch"]))


class PostAuditTest(TestCase):
    def setup_comparison(self):
        from scripts.mesh_field import AuditProfile, PostAudit
        data = AuditProfile(10)
        data.receive('verifikasi historis · 0/10')
        data.receive(self.window(90))
        data.receive('state cabang aktif cocok · blok 10')
        return PostAudit(data)

    def window(self, attempts):
        return '[mesh] ' + json.dumps(dict(profile_s=60, hash_s=59, attempts=attempts))

    def test_skip_crossing_and_use_elapsed(self):
        sample = self.setup_comparison()
        self.assertIsNone(sample.receive('[mesh] {"peers": 2}'))
        self.assertIsNone(sample.receive(self.window(9000)))
        for _ in range(4):
            self.assertIsNone(sample.receive(self.window(100)))
        result = sample.receive(self.window(100))
        self.assertEqual(result['throughput_ratio'], .9)
        self.assertTrue(result['throughput_ge_90'])
        self.assertEqual(result['post_attempts'], 500)

    def test_reject_restart(self):
        with self.assertRaises(RuntimeError):
            self.setup_comparison().receive('bg    verifikasi historis · 10/20')
