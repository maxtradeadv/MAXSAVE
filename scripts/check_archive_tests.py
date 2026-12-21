"""Run mandatory archive recovery tests from the repository root."""
import sys
import unittest


REQUIRED = (
    "test_archive_guard.GuardTests.test_mirror_two_segments_and_reject_unlinked_tip",
    "test_mesh_restore.RestoreTests.test_archive_ranges_switch_source_without_restart",
    "test_rolling_exchange.Exchange.test_archive_follower_recovery_and_retention",
    "test_rolling_exchange.Exchange.test_full_archive_resume",
)


def main():
    sys.path.insert(0, "tests")
    suite = unittest.defaultTestLoader.loadTestsFromNames(REQUIRED)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return (result.wasSuccessful() and result.testsRun == len(REQUIRED)
            and not result.skipped and not result.expectedFailures)


if __name__ == "__main__":
    if not main():
        sys.exit("Archive checks require all four tests to pass without skips.")
