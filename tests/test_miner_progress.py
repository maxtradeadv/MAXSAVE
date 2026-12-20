from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts.check_progress import inspect_progress, AuditStore, ROOT
from scripts.profile_miner import Timing
from scripts.upgrade_archive_agent import backup, reload_follower, stop_follower
from unittest.mock import patch
from scripts.archive_transition import previous_rules
from scripts.verify_dynamic_snapshot import trusted_base
from chainstate_store import runtime_checkpoint


class ProgressTests(unittest.TestCase):
    def test_failed_backup_does_not_start_migration(self):
        with patch("scripts.upgrade_archive_agent.stop_follower") as stop, patch(
                "scripts.upgrade_archive_agent.subprocess.run") as run, patch(
                "scripts.upgrade_archive_agent.backup", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                reload_follower("launchctl", "agent", "gui", None, None, None, None)
        stop.assert_called_once_with("launchctl", "agent", "gui")
        run.assert_not_called()

    def test_async_bootout_and_retry(self):
        def status(code):
            return SimpleNamespace(returncode=code, stderr="")
        with patch("scripts.upgrade_archive_agent.time.sleep") as sleep, patch(
                "scripts.upgrade_archive_agent.subprocess.run") as run:
            run.side_effect = map(status, [0, 36, 0, 113, 0])
            stop_follower("launchctl", "agent", "gui")
            sleep.assert_called_once_with(1)
            self.assertEqual([c.args[0][1] for c in run.call_args_list],
                             ["print", "bootout", "print", "print", "print"])
            run.reset_mock()
            run.side_effect = map(status, [113, 0])
            stop_follower("launchctl", "agent", "gui")
            self.assertEqual([c.args[0] for c in run.call_args_list],
                             [["launchctl", "print", "agent"], ["launchctl", "print", "gui"]])

    def test_unknown_status_and_stop_timeout_fail_closed(self):
        with patch("scripts.upgrade_archive_agent.time.sleep"), patch(
                "scripts.upgrade_archive_agent.backup") as save, patch(
                "scripts.upgrade_archive_agent.subprocess.run") as run:
            for code in (1, 0):
                run.return_value = SimpleNamespace(returncode=code, stderr="")
                with self.assertRaises(SystemExit):
                    reload_follower("launchctl", "agent", "gui", None, None, None, None)
            save.assert_not_called()

    def test_profile_excludes_startup_and_counts_gaps(self):
        clock = iter([0, 50, 51, 71, 71, 85, 91, 111])
        output = []
        t = Timing(lambda: next(clock), lambda line, **kwargs: output.append(line))
        work = t.measure("hash", lambda: SimpleNamespace(attempts=1200))
        sync = t.measure("sync", lambda: None)
        sync()
        work()
        sync()
        work()
        self.assertEqual(len(output), 1)
        for field in ("efektif 40.0", "aktif 60.0", "sync 14.0s", "lain 6.0s"):
            self.assertIn(field, output[0])

    def test_archive_rehearsal_and_miner_read_leave_source_unchanged(self):
        native = ROOT/"AGENTS.md"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            secret, current = runtime_checkpoint(root/"chainstate", native, True)
            chain = trusted_base(lambda *_: bytes(32))
            for archive in (True, False):
                folder = root/("archive-audit" if archive else "historical-audit")
                folder.mkdir()
                rules = previous_rules(native) if archive else current
                with closing(AuditStore(folder, secret, rules)) as store:
                    store.save(chain, candidate=True)
                    before = list(store.db.iterdump())
                    if archive:
                        with self.assertRaises(ValueError):
                            inspect_progress(root, native, True)
                        with TemporaryDirectory() as parent:
                            from shutil import copytree
                            copy = copytree(root, Path(parent)/"source")
                            saved = backup(copy)
                            self.assertEqual(inspect_progress(saved, native, True, rehearse=True)[2], chain.tip.hex())
                    self.assertEqual(inspect_progress(root, native, archive, rehearse=archive),
                                     (chain.head.height, chain.head.height, chain.tip.hex()))
                    self.assertEqual(before, list(store.db.iterdump()))
                    with store.db:
                        store.db.execute("UPDATE slots SET data=zeroblob(100) WHERE name='progress'")
                    with self.assertRaises(ValueError):
                        inspect_progress(root, native, archive, rehearse=archive)
